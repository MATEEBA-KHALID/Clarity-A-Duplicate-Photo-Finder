import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:photo_manager/photo_manager.dart';
import '../../app_theme.dart';

/// Shows a real gallery photo by its asset id (thumbnail loaded on the device, nothing is downloaded).
class AssetThumb extends StatefulWidget {
  final String assetId;
  final int size;
  final BoxFit fit;
  const AssetThumb(this.assetId, {super.key, this.size = 300, this.fit = BoxFit.cover});

  @override
  State<AssetThumb> createState() => _AssetThumbState();
}

class _AssetThumbState extends State<AssetThumb> {
  late Future<Uint8List?> _future = _load();

  Future<Uint8List?> _load() async {
    final a = await AssetEntity.fromId(widget.assetId);
    if (a == null) return null;
    return a.thumbnailDataWithSize(ThumbnailSize(widget.size, widget.size));
  }

  @override
  void didUpdateWidget(covariant AssetThumb old) {
    super.didUpdateWidget(old);
    if (old.assetId != widget.assetId || old.size != widget.size) _future = _load();
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Uint8List?>(
      future: _future,
      builder: (context, snap) {
        final data = snap.data;
        if (data == null) return const ColoredBox(color: AppColors.beigeTile);
        return Image.memory(data, fit: widget.fit, gaplessPlayback: true);
      },
    );
  }
}
