import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'app_theme.dart';
import 'common_widgets.dart';
import 'consent_screen.dart';
import 'core/app_services.dart';
import 'core/format.dart';
import 'core/scan/gallery_access.dart';
import 'core/scan/scan_animation_binding.dart';
import 'core/scan/scan_controller.dart';
import 'results_screen.dart';

/// The ring, percentage and step tiles are driven by the BACKEND's scan state
/// (stage + progress streamed from /scans/{id}/events), not by a timer.
class ScanningScreen extends StatefulWidget {
  final List<FolderInfo> folders;
  final int totalPhotos;
  const ScanningScreen({super.key, required this.folders, required this.totalPhotos});

  @override
  State<ScanningScreen> createState() => _ScanningScreenState();
}

class _ScanningScreenState extends State<ScanningScreen> {
  late final ScanController _scan = ScanController(api);
  bool _leaving = false;

  @override
  void initState() {
    super.initState();
    _scan.start(widget.folders);
  }

  @override
  void dispose() {
    final terminal = _scan.state?.isTerminal ?? false;
    if (!terminal && !_leaving) _scan.cancel(); // leaving mid-scan cancels it on the server
    _scan.dispose();
    super.dispose();
  }

  void _openResults() {
    Future.delayed(const Duration(milliseconds: 600), () {
      if (!mounted || _leaving) return;
      final s = _scan.state;
      if (s == null) return;
      _leaving = true;
      Navigator.pushReplacement(
        context,
        MaterialPageRoute(builder: (_) => ResultsScreen(scan: s)),
      );
    });
  }

  Future<void> _retry() async {
    if (_scan.needsConsent || _scan.sessionExpired) {
      final ok = await Navigator.push<bool>(
        context,
        MaterialPageRoute(
          builder: (_) => ConsentScreen(
              reconsent: _scan.needsConsent, popOnSuccess: true),
        ),
      );
      if (ok != true || !mounted) return;
    }
    _scan.start(widget.folders);
  }

  Future<void> _cancel() async {
    _leaving = true;
    await _scan.cancel();
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: ListenableBuilder(
            listenable: _scan,
            builder: (context, _) {
              final st = _scan.state;
              final stage = st?.stage ?? 'created';
              final failed = _scan.error != null || st?.status == 'failed';
              final total = (st != null && st.total > 0) ? st.total : widget.totalPhotos;
              final hashDone = const ['grouping', 'ranking', 'completed'].contains(stage);
              final done = hashDone ? total : (st?.processed ?? 0);
              final similarityDone = stage == 'completed';
              final similarityRunning = stage == 'grouping' || stage == 'ranking';

              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const SizedBox(height: 16),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Finding duplicates',
                                style: GoogleFonts.inter(
                                    fontSize: 19,
                                    fontWeight: FontWeight.w600,
                                    letterSpacing: -0.3)),
                            Text('Photos never leave your phone',
                                style: GoogleFonts.inter(
                                    fontSize: 12, color: AppColors.textGrey)),
                          ],
                        ),
                      ),
                      const CircleIconButton(icon: Icons.more_vert),
                    ],
                  ),
                  const SizedBox(height: 28),
                  Center(
                    child: SizedBox(
                      width: 220,
                      height: 220,
                      child: ScanAnimationBinding(
                        controller: _scan,
                        onDone: _openResults,
                        builder: (context, p, message, stage) => CustomPaint(
                          painter: _RingPainter(p),
                          child: Center(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text('${(p * 100).round()}%',
                                    style: GoogleFonts.inter(
                                        fontSize: 42,
                                        fontWeight: FontWeight.w600,
                                        letterSpacing: -1.5)),
                                Text('${fmtInt(done)} of ${fmtInt(total)} items',
                                    style: GoogleFonts.inter(
                                        fontSize: 12, color: AppColors.textGrey)),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 22),
                  Center(
                    child: Text(
                      failed ? (_scan.error ?? 'The scan failed. Please try again.') : _scan.message,
                      textAlign: TextAlign.center,
                      style: GoogleFonts.inter(
                          fontSize: 14, height: 1.5, color: AppColors.textGrey),
                    ),
                  ),
                  const SizedBox(height: 28),
                  _stepTile(
                    icon: hashDone ? Icons.check : Icons.fingerprint,
                    filled: hashDone,
                    title: 'File-hash matching',
                    subtitle: hashDone
                        ? 'All files fingerprinted on your device'
                        : '${fmtInt(done)} of ${fmtInt(total)} fingerprinted',
                    status: hashDone ? 'DONE' : (st == null ? 'WAITING' : 'ANALYZING'),
                    statusColor: hashDone ? AppColors.primary : AppColors.amber,
                  ),
                  const SizedBox(height: 12),
                  _stepTile(
                    icon: similarityDone ? Icons.check : Icons.center_focus_strong_outlined,
                    filled: similarityDone,
                    title: 'Visual similarity',
                    subtitle: similarityDone
                        ? '${fmtInt(st?.groupsFound ?? 0)} duplicate sets found'
                        : (similarityRunning
                        ? _scan.message
                        : 'Looking for edited and resized copies'),
                    status: similarityDone
                        ? 'DONE'
                        : (similarityRunning ? 'ANALYZING' : 'WAITING'),
                    statusColor: similarityDone
                        ? AppColors.primary
                        : (similarityRunning ? AppColors.amber : AppColors.textMuted),
                  ),
                  const SizedBox(height: 12),
                  _currentFolder(st?.currentFolder ?? '', done),
                  const Spacer(),
                  if (failed)
                    PrimaryButton(
                      label: _scan.needsConsent
                          ? 'Review terms'
                          : (_scan.sessionExpired ? 'Sign in again' : 'Try again'),
                      icon: Icons.refresh,
                      onTap: _retry,
                    )
                  else
                    GestureDetector(
                      onTap: _cancel,
                      child: Container(
                        height: 56,
                        width: double.infinity,
                        decoration: BoxDecoration(
                          color: AppColors.card,
                          borderRadius: BorderRadius.circular(40),
                          border: Border.all(color: AppColors.border, width: 1),
                        ),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            const Icon(Icons.close,
                                color: AppColors.primary, size: 20),
                            const SizedBox(width: 10),
                            Text('Cancel scan',
                                style: GoogleFonts.inter(
                                    color: AppColors.primary,
                                    fontSize: 15,
                                    fontWeight: FontWeight.w600)),
                          ],
                        ),
                      ),
                    ),
                  const SizedBox(height: 24),
                ],
              );
            },
          ),
        ),
      ),
    );
  }

  Widget _stepTile({
    required IconData icon,
    required bool filled,
    required String title,
    required String subtitle,
    required String status,
    required Color statusColor,
  }) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(18),
      ),
      child: Row(
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: filled ? AppColors.primary : AppColors.primaryLight,
              shape: BoxShape.circle,
            ),
            child: Icon(icon,
                size: 20, color: filled ? Colors.white : AppColors.primary),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title,
                    style: GoogleFonts.inter(
                        fontSize: 14.5, fontWeight: FontWeight.w600)),
                const SizedBox(height: 2),
                Text(subtitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: GoogleFonts.inter(
                        fontSize: 11.5, color: AppColors.textGrey)),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Text(status,
              style: GoogleFonts.inter(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.5,
                  color: statusColor)),
        ],
      ),
    );
  }

  Widget _currentFolder(String folder, int done) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: AppColors.card,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppColors.border.withValues(alpha: 0.6)),
      ),
      child: Row(
        children: [
          Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(
              color: AppColors.beigeTile,
              borderRadius: BorderRadius.circular(8),
            ),
            child: const Icon(Icons.folder_outlined,
                size: 20, color: AppColors.primary),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(folder.isEmpty ? 'Preparing your folders' : 'Scanning $folder',
                    style: GoogleFonts.inter(
                        fontSize: 13, fontWeight: FontWeight.w500)),
                Text('${fmtInt(done)} items processed',
                    style: GoogleFonts.inter(
                        fontSize: 11, color: AppColors.textGrey)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  final double progress;
  _RingPainter(this.progress);

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    const stroke = 12.0;
    final radius = (size.width - stroke) / 2;

    // faint leaf-circle decoration behind the ring
    final deco = Paint()
      ..color = AppColors.border.withValues(alpha: 0.5)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    canvas.drawCircle(center.translate(70, 20), 70, deco);

    final track = Paint()
      ..color = AppColors.primaryLight
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke;
    canvas.drawCircle(center, radius, track);

    final arc = Paint()
      ..color = AppColors.primary
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = stroke;
    canvas.drawArc(
      Rect.fromCircle(center: center, radius: radius),
      -math.pi / 2,
      2 * math.pi * progress,
      false,
      arc,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.progress != progress;
}
