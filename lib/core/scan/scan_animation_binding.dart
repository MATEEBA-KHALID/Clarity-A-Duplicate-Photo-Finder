import 'package:flutter/material.dart';
import 'scan_controller.dart';

/// Drop-in pattern for your existing "Finding duplicates" screen: keep your animation widgets,
/// but drive them from the backend's progress instead of a free-running loop.
class ScanAnimationBinding extends StatefulWidget {
  const ScanAnimationBinding({super.key, required this.controller, required this.builder, this.onDone});
  final ScanController controller;
  final Widget Function(BuildContext context, double progress, String message, String stage) builder;
  final VoidCallback? onDone;

  @override
  State<ScanAnimationBinding> createState() => _ScanAnimationBindingState();
}

class _ScanAnimationBindingState extends State<ScanAnimationBinding> with SingleTickerProviderStateMixin {
  late final AnimationController _anim = AnimationController(vsync: this, value: 0);
  bool _fired = false;

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_sync);
  }

  void _sync() {
    // glide to the server-reported progress; the animation can never be ahead of the real scan
    _anim.animateTo(widget.controller.progress.clamp(0.0, 1.0),
        duration: const Duration(milliseconds: 450), curve: Curves.easeOutCubic);
    if (widget.controller.done && !_fired) {
      _fired = true;
      widget.onDone?.call();
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_sync);
    _anim.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _anim,
    builder: (c, _) =>
        widget.builder(c, _anim.value, widget.controller.message, widget.controller.state?.stage ?? 'created'),
  );
}