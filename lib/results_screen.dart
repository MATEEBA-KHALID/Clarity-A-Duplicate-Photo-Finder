import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'app_theme.dart';
import 'choose_scan_screen.dart';
import 'common_widgets.dart';
import 'compare_photos_screen.dart';
import 'core/api/api_errors.dart';
import 'core/api/clarity_api.dart';
import 'core/app_services.dart';
import 'core/format.dart';
import 'core/models/duplicate_models.dart';
import 'core/ui/asset_thumb.dart';

class ResultsScreen extends StatefulWidget {
  final ScanState scan;
  const ResultsScreen({super.key, required this.scan});

  @override
  State<ResultsScreen> createState() => _ResultsScreenState();
}

class _ResultsScreenState extends State<ResultsScreen> {
  int _filter = 0; // 0 all, 1 exact, 2 similar
  List<DupSet>? _sets;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _error = null;
      _sets = null;
    });
    try {
      final all = <DupSet>[];
      var offset = 0;
      while (all.length < 1000) {
        final page = await api.groups(widget.scan.id, limit: 200, offset: offset);
        for (final g in page) {
          all.add(DupSet.fromJson(Map<String, dynamic>.from(g as Map), all.length));
        }
        if (page.length < 200) break;
        offset += 200;
      }
      if (!mounted) return;
      setState(() => _sets = all);
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = friendlyError(e));
    }
  }

  int get _selectedCount =>
      (_sets ?? []).fold(0, (s, set) => s + set.members.where((m) => m.delete).length);

  List<DupSet> get _visible {
    final sets = _sets ?? [];
    if (_filter == 1) return sets.where((s) => s.exact).toList();
    if (_filter == 2) return sets.where((s) => !s.exact).toList();
    return sets;
  }

  void _toggle(DupSet s, DupMember m) {
    if (!m.delete && s.keep.length <= 1) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text('Clarity always keeps at least one photo in every set.')));
      return;
    }
    setState(() => m.delete = !m.delete);
  }

  void _review() {
    final withDeletes = (_sets ?? []).where((s) => s.remove.isNotEmpty).toList();
    if (withDeletes.isEmpty) return;
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => ComparePhotosScreen(scanId: widget.scan.id, sets: withDeletes),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final sets = _sets;
    final ready = sets != null && sets.isNotEmpty;
    return Scaffold(
      body: SafeArea(
        child: Stack(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: ListView(
                padding: EdgeInsets.only(bottom: ready ? 110 : 24),
                children: [
                  const SizedBox(height: 16),
                  _header(sets?.length ?? widget.scan.groupsFound),
                  const SizedBox(height: 20),
                  _summaryCard(),
                  const SizedBox(height: 16),
                  if (_error != null)
                    _message(_error!, retry: true)
                  else if (sets == null)
                    const Padding(
                      padding: EdgeInsets.only(top: 60),
                      child: Center(child: CircularProgressIndicator()),
                    )
                  else if (sets.isEmpty)
                      _message('No duplicates found. Your gallery is already tidy.')
                    else ...[
                        _filters(sets),
                        const SizedBox(height: 16),
                        for (final s in _visible) _setCard(s),
                      ],
                ],
              ),
            ),
            if (ready)
              Positioned(
                left: 20,
                right: 20,
                bottom: 16,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Opacity(
                      opacity: _selectedCount == 0 ? 0.5 : 1,
                      child: PrimaryButton(
                        label: 'Review ${fmtInt(_selectedCount)} selected',
                        icon: Icons.arrow_forward,
                        onTap: _review,
                      ),
                    ),
                    const SizedBox(height: 10),
                    Text('Best-quality photo kept in every set',
                        style: GoogleFonts.inter(
                            fontSize: 11, color: AppColors.textMuted)),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _message(String text, {bool retry = false}) {
    return Padding(
      padding: const EdgeInsets.only(top: 40),
      child: Column(children: [
        Text(text,
            textAlign: TextAlign.center,
            style: GoogleFonts.inter(
                fontSize: 13.5, height: 1.5, color: AppColors.textGrey)),
        const SizedBox(height: 16),
        if (retry)
          SecondaryButton(label: 'Retry', icon: Icons.refresh, onTap: _load)
        else
          PrimaryButton(
            label: 'Scan again',
            icon: Icons.refresh,
            onTap: () => Navigator.pushAndRemoveUntil(
              context,
              MaterialPageRoute(builder: (_) => const ChooseScanScreen()),
                  (route) => route.isFirst,
            ),
          ),
      ]),
    );
  }

  Widget _header(int setCount) {
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Your results',
                  style: GoogleFonts.inter(
                      fontSize: 19,
                      fontWeight: FontWeight.w600,
                      letterSpacing: -0.3)),
              Text('$setCount duplicate sets',
                  style: GoogleFonts.inter(
                      fontSize: 12, color: AppColors.textGrey)),
            ],
          ),
        ),
        const CircleIconButton(icon: Icons.more_vert),
      ],
    );
  }

  Widget _summaryCard() {
    final s = widget.scan;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.primary,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        children: [
          Container(
            width: 48,
            height: 48,
            decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.12),
                shape: BoxShape.circle),
            child: const Icon(Icons.auto_awesome_outlined,
                color: Colors.white, size: 22),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${formatBytes(s.reclaimableBytes)} recoverable',
                    style: GoogleFonts.inter(
                        color: Colors.white,
                        fontSize: 17,
                        fontWeight: FontWeight.w600)),
                const SizedBox(height: 2),
                Text(
                    '${fmtInt(s.duplicateAssets)} duplicates across ${fmtInt(s.groupsFound)} sets',
                    style: GoogleFonts.inter(
                        color: Colors.white70, fontSize: 11.5)),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _filters(List<DupSet> sets) {
    final exact = sets.where((s) => s.exact).length;
    final labels = [
      'All sets · ${sets.length}',
      'Exact · $exact',
      'Similar · ${sets.length - exact}',
    ];
    return Row(
      children: [
        for (int i = 0; i < labels.length; i++)
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: GestureDetector(
              onTap: () => setState(() => _filter = i),
              child: Container(
                padding:
                const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                decoration: BoxDecoration(
                  color: _filter == i ? AppColors.primaryLight : AppColors.card,
                  borderRadius: BorderRadius.circular(20),
                  border: Border.all(
                    color: _filter == i
                        ? AppColors.primary.withValues(alpha: 0.4)
                        : AppColors.border,
                  ),
                ),
                child: Text(labels[i],
                    style: GoogleFonts.inter(
                        fontSize: 12,
                        fontWeight:
                        _filter == i ? FontWeight.w700 : FontWeight.w500,
                        color: _filter == i
                            ? AppColors.primary
                            : AppColors.textGrey)),
              ),
            ),
          ),
      ],
    );
  }

  Widget _setCard(DupSet s) {
    return Container(
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(20),
        boxShadow: [
          BoxShadow(
              color: Colors.black.withValues(alpha: 0.04),
              blurRadius: 12,
              offset: const Offset(0, 4)),
        ],
      ),
      child: Column(
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(s.title,
                        style: GoogleFonts.inter(
                            fontSize: 14, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 2),
                    Text(s.subtitle,
                        style: GoogleFonts.inter(
                            fontSize: 11.5, color: AppColors.textGrey)),
                  ],
                ),
              ),
              Container(
                padding:
                const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                decoration: BoxDecoration(
                  color: AppColors.primaryLight,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Text(s.badge,
                    style: GoogleFonts.inter(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        color: AppColors.primary)),
              ),
            ],
          ),
          const SizedBox(height: 12),
          LayoutBuilder(builder: (context, c) {
            final w = (c.maxWidth - 16) / 3; // three tiles visible, more scroll sideways
            return SizedBox(
              height: w + 24,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: s.members.length,
                separatorBuilder: (_, __) => const SizedBox(width: 8),
                itemBuilder: (_, i) =>
                    SizedBox(width: w, child: _thumb(s, s.members[i])),
              ),
            );
          }),
        ],
      ),
    );
  }

  Widget _thumb(DupSet s, DupMember m) {
    final selected = m.delete;
    return GestureDetector(
      onTap: () => _toggle(s, m),
      child: Column(
        children: [
          AspectRatio(
            aspectRatio: 1,
            child: PhotoTile(
              colors: const [Color(0xFF5E7A86), Color(0xFFC9B79A)],
              radius: 12,
              child: Stack(
                fit: StackFit.expand,
                children: [
                  AssetThumb(m.assetId),
                  Align(
                    alignment: Alignment.topRight,
                    child: Padding(
                      padding: const EdgeInsets.all(6),
                      child: Container(
                        width: 24,
                        height: 24,
                        decoration: BoxDecoration(
                          color: selected
                              ? AppColors.primary
                              : Colors.white.withValues(alpha: 0.6),
                          shape: BoxShape.circle,
                        ),
                        child: selected
                            ? const Icon(Icons.check,
                            size: 14, color: Colors.white)
                            : null,
                      ),
                    ),
                  ),
                  if (m.recommended)
                    Positioned(
                      left: 6,
                      bottom: 6,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 6, vertical: 2),
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.9),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text('BEST',
                            style: GoogleFonts.inter(
                                fontSize: 8.5,
                                fontWeight: FontWeight.w700,
                                color: AppColors.primary)),
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 6),
          Text(formatBytes(m.sizeBytes),
              style: GoogleFonts.inter(fontSize: 11, color: AppColors.textGrey)),
        ],
      ),
    );
  }
}
