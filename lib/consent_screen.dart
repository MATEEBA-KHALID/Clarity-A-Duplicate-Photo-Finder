import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';
import 'app_theme.dart';
import 'choose_scan_screen.dart';
import 'common_widgets.dart';
import 'core/api/api_errors.dart';
import 'core/app_services.dart';
import 'legal_text.dart';

/// Terms & privacy gate. The anonymous user is created on the server ONLY after the user taps Agree.
class ConsentScreen extends StatefulWidget {
  /// true  -> the policies changed: send re-consent, then return `true` to the previous screen.
  final bool reconsent;

  /// true -> pop(true) when done instead of opening the folder screen (used mid-scan).
  final bool popOnSuccess;

  const ConsentScreen({super.key, this.reconsent = false, this.popOnSuccess = false});

  @override
  State<ConsentScreen> createState() => _ConsentScreenState();
}

class _ConsentScreenState extends State<ConsentScreen> {
  Map<String, dynamic>? _legal;
  String? _loadError;
  bool _agreed = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loadError = null);
    try {
      final l = await api.legal();
      if (!mounted) return;
      setState(() => _legal = l);
    } catch (e) {
      if (!mounted) return;
      setState(() => _loadError = friendlyError(e));
    }
  }

  Future<void> _agree() async {
    if (!_agreed || _busy || _legal == null) return;
    setState(() => _busy = true);
    try {
      if (widget.reconsent) {
        await api.reconsent();
      } else {
        await api.registerWithConsent();
      }
      if (!mounted) return;
      if (widget.popOnSuccess) {
        Navigator.pop(context, true);
      } else {
        Navigator.pushReplacement(
            context, MaterialPageRoute(builder: (_) => const ChooseScanScreen()));
      }
    } catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(friendlyError(e))));
    }
  }

  void _decline() {
    if (widget.popOnSuccess) {
      Navigator.pop(context, false);
    } else {
      SystemNavigator.pop(); // no consent -> the app does not continue
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 16),
              Row(children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: const BoxDecoration(
                      color: AppColors.primaryLight, shape: BoxShape.circle),
                  child: const Icon(Icons.shield_outlined,
                      color: AppColors.primary, size: 22),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Before we start',
                          style: GoogleFonts.inter(
                              fontSize: 19,
                              fontWeight: FontWeight.w600,
                              letterSpacing: -0.3)),
                      Text('Please review how Clarity handles your data',
                          style: GoogleFonts.inter(
                              fontSize: 12, color: AppColors.textGrey)),
                    ],
                  ),
                ),
              ]),
              const SizedBox(height: 18),
              Expanded(child: _body()),
              const SizedBox(height: 12),
              _agreeRow(),
              const SizedBox(height: 14),
              Opacity(
                opacity: (_agreed && !_busy && _legal != null) ? 1 : 0.5,
                child: PrimaryButton(
                  label: _busy ? 'Setting up…' : 'Agree & continue',
                  icon: Icons.check,
                  onTap: _agree,
                ),
              ),
              const SizedBox(height: 10),
              SecondaryButton(
                  label: 'Decline', icon: Icons.close, onTap: _decline),
              const SizedBox(height: 20),
            ],
          ),
        ),
      ),
    );
  }

  Widget _body() {
    if (_loadError != null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(_loadError!,
              textAlign: TextAlign.center,
              style: GoogleFonts.inter(fontSize: 13, color: AppColors.textGrey)),
          const SizedBox(height: 14),
          SizedBox(
              width: 180,
              child: SecondaryButton(label: 'Retry', icon: Icons.refresh, onTap: _load)),
        ]),
      );
    }
    final l = _legal;
    if (l == null) {
      return const Center(child: CircularProgressIndicator());
    }
    return ListView(
      padding: EdgeInsets.zero,
      children: [
        _listCard('WHAT CLARITY COLLECTS', Icons.check_circle_outline,
            List<String>.from(l['data_we_collect'] as List)),
        const SizedBox(height: 12),
        _listCard('WHAT CLARITY NEVER COLLECTS', Icons.block_outlined,
            List<String>.from(l['data_we_never_collect'] as List)),
        const SizedBox(height: 12),
        _docTile('Terms of Service', 'Version ${l['terms_version']}', termsText),
        const SizedBox(height: 10),
        _docTile('Privacy Policy', 'Version ${l['privacy_version']}', privacyText),
        const SizedBox(height: 8),
      ],
    );
  }

  Widget _listCard(String title, IconData icon, List<String> items) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
          color: AppColors.card, borderRadius: BorderRadius.circular(18)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title,
              style: GoogleFonts.inter(
                  fontSize: 11,
                  letterSpacing: 0.8,
                  fontWeight: FontWeight.w600,
                  color: AppColors.textMuted)),
          const SizedBox(height: 8),
          for (final t in items)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(icon, size: 16, color: AppColors.primary),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(t,
                        style: GoogleFonts.inter(
                            fontSize: 12.5, height: 1.4, color: AppColors.textDark)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _docTile(String title, String version, String body) {
    return Container(
      decoration: BoxDecoration(
          color: AppColors.card, borderRadius: BorderRadius.circular(18)),
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 14),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
          title: Text(title,
              style: GoogleFonts.inter(fontSize: 14, fontWeight: FontWeight.w600)),
          subtitle: Text(version,
              style: GoogleFonts.inter(fontSize: 11, color: AppColors.textGrey)),
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: Text(body.trim(),
                  style: GoogleFonts.inter(
                      fontSize: 12, height: 1.5, color: AppColors.textGrey)),
            ),
          ],
        ),
      ),
    );
  }

  Widget _agreeRow() {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () => setState(() => _agreed = !_agreed),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            width: 24,
            height: 24,
            margin: const EdgeInsets.only(top: 1),
            decoration: BoxDecoration(
              color: _agreed ? AppColors.primary : Colors.transparent,
              borderRadius: BorderRadius.circular(7),
              border: Border.all(
                  color: _agreed ? AppColors.primary : const Color(0xFFB9B3A6),
                  width: 1.4),
            ),
            child: _agreed
                ? const Icon(Icons.check, size: 15, color: Colors.white)
                : null,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
                'I have read and agree to the Terms of Service and the Privacy Policy.',
                style: GoogleFonts.inter(
                    fontSize: 12.5, height: 1.4, color: AppColors.textDark)),
          ),
        ],
      ),
    );
  }
}
