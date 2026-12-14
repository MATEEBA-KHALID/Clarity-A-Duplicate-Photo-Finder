import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'app_theme.dart';
import 'cleanup_complete_screen.dart';
import 'common_widgets.dart';
import 'core/api/api_errors.dart';
import 'core/app_services.dart';
import 'core/format.dart';
import 'core/models/duplicate_models.dart';
import 'core/scan/safe_delete.dart';
import 'core/ui/asset_thumb.dart';

class ComparePhotosScreen extends StatefulWidget {
  final String scanId;

  /// Only sets that have at least one photo marked for removal.
  final List<DupSet> sets;

  const ComparePhotosScreen({super.key, required this.scanId, required this.sets});

  @override
  State<ComparePhotosScreen> createState() => _ComparePhotosScreenState();
}

class _ComparePhotosScreenState extends State<ComparePhotosScreen> {
  int _i = 0;
  bool _keepOriginal = true; // left card (best pick) is kept
  bool _busy = false;

  DupSet get _set => widget.sets[_i];
  DupMember get _left => _set.keep.first;
  DupMember get _right => _set.remove.first;
  bool get _isLast => _i >= widget.sets.length - 1;

  /// Writes the user's choice for the current set back into the model.
  void _commit() {
    if (!_keepOriginal) {
      final l = _left, r = _right;
      l.delete = true;
      r.delete = false;
    }
  }

  Future<void> _next() async {
    if (_busy) return;
    _commit();
    if (!_isLast) {
      setState(() {
        _i++;
        _keepOriginal = true;
      });
      return;
    }
    await _finish();
  }

  /// One Trash request for everything, then tell the backend what was really removed.
  Future<void> _finish() async {
    setState(() => _busy = true);
    try {
      final keepIds = <String>[];
      final deleteIds = <String>[];
      for (final s in widget.sets) {
        keepIds.addAll(s.keep.map((m) => m.assetId));
        deleteIds.addAll(s.remove.map((m) => m.assetId));
      }
      final removed =
      (await SafeDelete.moveToTrash(keepIds: keepIds, deleteIds: deleteIds)).toSet();

      var removedCount = 0, recovered = 0;
      for (final s in widget.sets) {
        final deleted = s.remove.where((m) => removed.contains(m.assetId)).toList();
        if (deleted.isEmpty) continue; // nothing removed -> leave the set open
        final r = await api.resolveGroup(
          widget.scanId,
          s.id,
          keep: s.keep.map((m) => m.assetId).toList(),
          deleted: deleted.map((m) => m.assetId).toList(),
        );
        removedCount += (r['deleted_count'] as num).toInt();
        recovered += (r['bytes_recovered'] as num).toInt();
      }
      if (!mounted) return;
      if (removedCount == 0) {
        setState(() => _busy = false);
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('No photos were moved to Trash.')));
        return;
      }
      // Remove every earlier screen except the first, so Back can't return into a finished cleanup.
      Navigator.pushAndRemoveUntil(
        context,
        MaterialPageRoute(
          builder: (_) => CleanupCompleteScreen(
              scanId: widget.scanId,
              removed: removedCount,
              recoveredBytes: recovered),
        ),
            (route) => route.isFirst,
      );
    } catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(friendlyError(e))));
    }
  }

  void _zoom(DupMember m) {
    showDialog(
      context: context,
      builder: (_) => Dialog(
        backgroundColor: Colors.transparent,
        insetPadding: const EdgeInsets.all(20),
        child: InteractiveViewer(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(20),
            child: SizedBox(
              height: 420,
              child: AssetThumb(m.assetId, size: 1200, fit: BoxFit.contain),
            ),
          ),
        ),
      ),
    );
  }

  String _insight() {
    final extra = _set.remove.length - 1;
    final more = extra > 0
        ? ' $extra more similar ${extra == 1 ? 'photo' : 'photos'} in this set will also be removed.'
        : '';
    if (!_keepOriginal) {
      return 'You are keeping the copy instead of the recommended photo.$more';
    }
    final a = _left, b = _right;
    String detail;
    if (a.pixels > b.pixels && b.pixels > 0) {
      detail = '${((a.pixels - b.pixels) * 100 / b.pixels).round()}% more resolution';
    } else if (a.sizeBytes > b.sizeBytes) {
      detail = 'a larger, higher-quality file';
    } else {
      detail = 'the best overall quality in this set';
    }
    return 'The recommended photo has $detail.$more';
  }

  @override
  Widget build(BuildContext context) {
    final left = _left, right = _right;
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 16),
              _header(context),
              const SizedBox(height: 22),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text('Choose the one to keep',
                      style: GoogleFonts.inter(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w500,
                          color: AppColors.textGrey)),
                  _zoomChip(),
                ],
              ),
              Expanded(
                child: Center(
                  child: SingleChildScrollView(
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: _photoCard(
                            label: 'BEST PICK',
                            m: left,
                            keep: _keepOriginal,
                            onTap: () => setState(() => _keepOriginal = true),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: _photoCard(
                            label: 'COPY',
                            m: right,
                            keep: !_keepOriginal,
                            onTap: () => setState(() => _keepOriginal = false),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              _insightStrip(),
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: SecondaryButton(
                      label: 'Swap',
                      icon: Icons.swap_horiz,
                      onTap: () => setState(() => _keepOriginal = !_keepOriginal),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Opacity(
                      opacity: _busy ? 0.6 : 1,
                      child: PrimaryButton(
                        label: _busy ? 'Moving…' : (_isLast ? 'Finish' : 'Next set'),
                        icon: Icons.arrow_forward,
                        onTap: _next,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 20),
            ],
          ),
        ),
      ),
    );
  }

  Widget _header(BuildContext context) {
    return Row(
      children: [
        CircleIconButton(
            icon: Icons.arrow_back,
            onTap: () {
              if (!_busy) Navigator.pop(context);
            }),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Compare photos',
                  style: GoogleFonts.inter(
                      fontSize: 19,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.3)),
              Text('Set ${_i + 1} of ${widget.sets.length} · ${_set.badge}',
                  style: GoogleFonts.inter(
                      fontSize: 12, color: AppColors.textGrey)),
            ],
          ),
        ),
        const CircleIconButton(icon: Icons.more_vert),
      ],
    );
  }

  Widget _zoomChip() {
    return GestureDetector(
      onTap: () => _zoom(_keepOriginal ? _left : _right),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: AppColors.card,
          borderRadius: BorderRadius.circular(20),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.open_in_full, size: 13, color: AppColors.primary),
            const SizedBox(width: 6),
            Text('Tap to zoom',
                style: GoogleFonts.inter(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w600,
                    color: AppColors.primary)),
          ],
        ),
      ),
    );
  }

  Widget _photoCard({
    required String label,
    required DupMember m,
    required bool keep,
    required VoidCallback onTap,
  }) {
    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 180),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: AppColors.card,
          borderRadius: BorderRadius.circular(22),
          border: Border.all(
            color: keep ? AppColors.primary : const Color(0xFFF1DCD6),
            width: keep ? 2 : 1.2,
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(label,
                      style: GoogleFonts.inter(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w700,
                          letterSpacing: 0.8,
                          color: AppColors.textGrey)),
                  _badge(keep),
                ],
              ),
            ),
            const SizedBox(height: 10),
            AspectRatio(
              aspectRatio: 0.74,
              child: PhotoTile(
                colors: const [Color(0xFF8A9B5A), Color(0xFFE9E3C8)],
                radius: 18,
                child: AssetThumb(m.assetId, size: 600),
              ),
            ),
            const SizedBox(height: 10),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(m.folder,
                      overflow: TextOverflow.ellipsis,
                      style: GoogleFonts.inter(
                          fontSize: 11.5, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 4),
                  _detailRow('SIZE', formatBytes(m.sizeBytes)),
                  _detailRow('RES', m.pixels > 0 ? '${m.width} × ${m.height}' : '—'),
                  _detailRow('DATE', formatDate(m.createdTs)),
                  const SizedBox(height: 2),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _badge(bool keep) {
    final fg = keep ? AppColors.primary : const Color(0xFFC0392B);
    final bg = keep ? AppColors.primaryLight : const Color(0xFFF6D9D6);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(keep ? Icons.check : Icons.delete_outline, size: 11, color: fg),
          const SizedBox(width: 3),
          Text(keep ? 'KEEP' : 'DELETE',
              style: GoogleFonts.inter(
                  fontSize: 9.5, fontWeight: FontWeight.w700, color: fg)),
        ],
      ),
    );
  }

  Widget _detailRow(String k, String v) {
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(k,
              style: GoogleFonts.inter(
                  fontSize: 9.5, letterSpacing: 0.6, color: AppColors.textMuted)),
          Text(v,
              style: GoogleFonts.inter(
                  fontSize: 10.5, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }

  Widget _insightStrip() {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 16),
      decoration: BoxDecoration(
        color: AppColors.primaryLight,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: [
          const Icon(Icons.verified_outlined, size: 18, color: AppColors.primary),
          const SizedBox(width: 12),
          Expanded(
            child: Text(_insight(),
                style: GoogleFonts.inter(fontSize: 11.5, color: AppColors.primary)),
          ),
        ],
      ),
    );
  }
}
