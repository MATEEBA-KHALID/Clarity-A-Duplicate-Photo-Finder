import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:photo_manager/photo_manager.dart';
import 'app_theme.dart';
import 'common_widgets.dart';
import 'core/format.dart';
import 'core/scan/gallery_access.dart';
import 'scanning_screen.dart';

enum _Access { checking, denied, allowed }

class ChooseScanScreen extends StatefulWidget {
  const ChooseScanScreen({super.key});

  @override
  State<ChooseScanScreen> createState() => _ChooseScanScreenState();
}

class _ChooseScanScreenState extends State<ChooseScanScreen> {
  _Access _access = _Access.checking;
  bool _deniedBefore = false;
  List<FolderInfo> _folders = [];
  final Set<String> _selected = {};
  String? _error;

  List<FolderInfo> get _selectedFolders =>
      _folders.where((f) => _selected.contains(f.label)).toList();
  int get _totalItems => _selectedFolders.fold(0, (s, f) => s + f.count);

  @override
  void initState() {
    super.initState();
    _requestAccess();
  }

  /// Gallery permission is requested here, on the folder screen, after the consent gate.
  Future<void> _requestAccess() async {
    setState(() {
      _access = _Access.checking;
      _error = null;
    });
    try {
      final ok = await GalleryAccess.requestPermission();
      if (!mounted) return;
      if (!ok) {
        final firstDenial = !_deniedBefore;
        setState(() {
          _access = _Access.denied;
          _deniedBefore = true;
        });
        if (!firstDenial) await PhotoManager.openSetting(); // permanently denied -> system settings
        return;
      }
      final list = await GalleryAccess.listFolders(); // real folders; WhatsApp replaces Messaging
      if (!mounted) return;
      const defaults = {'camera', 'screenshots', 'screenshot', 'download', 'downloads'};
      final pick = list.where((f) => defaults.contains(f.label.toLowerCase())).map((f) => f.label);
      setState(() {
        _folders = list;
        _selected
          ..clear()
          ..addAll(pick.isNotEmpty ? pick : (list.isEmpty ? [] : [list.first.label]));
        _access = _Access.allowed;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not read your gallery. Please try again.';
        _access = _Access.denied;
      });
    }
  }

  IconData _iconFor(String label) {
    final n = label.toLowerCase();
    if (n.contains('camera') || n == 'dcim') return Icons.photo_camera_outlined;
    if (n.contains('screenshot')) return Icons.smartphone_outlined;
    if (n.contains('download')) return Icons.file_download_outlined;
    if (n.contains('whatsapp')) return Icons.chat_bubble_outline;
    return Icons.folder_outlined;
  }

  @override
  Widget build(BuildContext context) {
    final canScan = _access == _Access.allowed && _totalItems > 0;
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
              _accessCard(),
              const SizedBox(height: 22),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text('FOLDERS TO INCLUDE',
                      style: GoogleFonts.inter(
                          fontSize: 11,
                          letterSpacing: 0.8,
                          fontWeight: FontWeight.w600,
                          color: AppColors.textMuted)),
                  Text('${_selected.length} selected',
                      style: GoogleFonts.inter(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: AppColors.primary)),
                ],
              ),
              const SizedBox(height: 12),
              Expanded(child: _list()),
              const SizedBox(height: 12),
              Opacity(
                opacity: canScan ? 1 : 0.5,
                child: PrimaryButton(
                  label: 'Scan ${fmtInt(_totalItems)} items',
                  icon: Icons.center_focus_strong_outlined,
                  onTap: () {
                    if (!canScan) return;
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => ScanningScreen(
                            folders: _selectedFolders, totalPhotos: _totalItems),
                      ),
                    );
                  },
                ),
              ),
              const SizedBox(height: 16),
            ],
          ),
        ),
      ),
    );
  }

  Widget _list() {
    if (_access == _Access.checking) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_access == _Access.denied) {
      return Center(
        child: Text(
          _error ??
              'Clarity needs access to your photos and videos to find duplicates.\nTap "Allow" above to continue.',
          textAlign: TextAlign.center,
          style: GoogleFonts.inter(fontSize: 13, height: 1.5, color: AppColors.textGrey),
        ),
      );
    }
    if (_folders.isEmpty) {
      return Center(
        child: Text('No photos or videos found on this device.',
            style: GoogleFonts.inter(fontSize: 13, color: AppColors.textGrey)),
      );
    }
    return ListView(
      padding: EdgeInsets.zero,
      children: [
        for (final f in _folders) _folderTile(f),
        const SizedBox(height: 4),
        _infoStrip(),
      ],
    );
  }

  Widget _header(BuildContext context) {
    return Row(
      children: [
        CircleIconButton(
            icon: Icons.arrow_back, onTap: () => Navigator.pop(context)),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Choose what to scan',
                  style: GoogleFonts.inter(
                      fontSize: 19,
                      fontWeight: FontWeight.w600,
                      letterSpacing: -0.3)),
              Text('Step 1 of 2',
                  style: GoogleFonts.inter(
                      fontSize: 12, color: AppColors.textGrey)),
            ],
          ),
        ),
        const CircleIconButton(icon: Icons.shield_outlined),
      ],
    );
  }

  Widget _accessCard() {
    final allowed = _access == _Access.allowed;
    final checking = _access == _Access.checking;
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
            child: const Icon(Icons.photo_library_outlined,
                color: Colors.white, size: 22),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Photos & videos access',
                    style: GoogleFonts.inter(
                        color: Colors.white,
                        fontSize: 14,
                        fontWeight: FontWeight.w600)),
                const SizedBox(height: 3),
                Text('Only used to compare files on this\ndevice.',
                    style: GoogleFonts.inter(
                        color: Colors.white70, fontSize: 11, height: 1.35)),
              ],
            ),
          ),
          GestureDetector(
            onTap: (allowed || checking) ? null : _requestAccess,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(
                  color: Colors.white, borderRadius: BorderRadius.circular(20)),
              child: Text(allowed ? 'Allowed' : (checking ? '…' : 'Allow'),
                  style: GoogleFonts.inter(
                      color: AppColors.primary,
                      fontSize: 11,
                      fontWeight: FontWeight.w700)),
            ),
          ),
        ],
      ),
    );
  }

  Widget _folderTile(FolderInfo f) {
    final selected = _selected.contains(f.label);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: GestureDetector(
        onTap: () => setState(() {
          selected ? _selected.remove(f.label) : _selected.add(f.label);
        }),
        child: Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: AppColors.card,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(
              color: selected ? AppColors.border : const Color(0xFFE6E0D3),
              width: 1.2,
            ),
          ),
          child: Row(
            children: [
              Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(
                  color: selected ? AppColors.primaryLight : AppColors.beigeTile,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(_iconFor(f.label), size: 20, color: AppColors.primary),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(f.label,
                        style: GoogleFonts.inter(
                            fontSize: 15, fontWeight: FontWeight.w500)),
                    const SizedBox(height: 2),
                    Text('${fmtInt(f.count)} items',
                        style: GoogleFonts.inter(
                            fontSize: 11.5, color: AppColors.textGrey)),
                  ],
                ),
              ),
              AnimatedContainer(
                duration: const Duration(milliseconds: 150),
                width: 26,
                height: 26,
                decoration: BoxDecoration(
                  color: selected ? AppColors.primary : Colors.transparent,
                  shape: BoxShape.circle,
                  border: Border.all(
                    color: selected ? AppColors.primary : const Color(0xFFD9D3C6),
                    width: 1.2,
                  ),
                ),
                child: selected
                    ? const Icon(Icons.check, size: 15, color: Colors.white)
                    : null,
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _infoStrip() {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 16),
      decoration: BoxDecoration(
        color: AppColors.primaryLight,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: [
          const Icon(Icons.auto_awesome_outlined,
              size: 18, color: AppColors.primary),
          const SizedBox(width: 12),
          Text('Exact matches + visual similarity enabled',
              style: GoogleFonts.inter(
                  fontSize: 11.5, color: AppColors.primary)),
        ],
      ),
    );
  }
}
