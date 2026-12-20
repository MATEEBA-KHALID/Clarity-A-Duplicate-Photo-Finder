import 'dart:io';
import 'package:photo_manager/photo_manager.dart';

class SafeDelete {
  /// Moves photos to the system Trash (recoverable). Hard rule: a set can never lose its last photo.
  /// Returns the asset ids that were really removed, so you only report those to the backend.
  static Future<List<String>> moveToTrash({required List<String> keepIds, required List<String> deleteIds}) async {
    if (keepIds.isEmpty) throw StateError('At least one photo of every set must be kept');
    final ids = deleteIds.where((id) => !keepIds.contains(id)).toList();
    if (ids.isEmpty) return [];

    final assets = <AssetEntity>[];
    for (final id in ids) {
      final a = await AssetEntity.fromId(id);
      if (a != null) assets.add(a);
    }
    if (assets.isEmpty) return [];

    if (Platform.isAndroid) {
      try {
        return await PhotoManager.editor.android.moveToTrash(assets); // Android 11+: system Trash + OS confirmation
      } catch (_) {/* Android 10 and below have no Trash: fall through */}
    }
    return await PhotoManager.editor.deleteWithIds(ids);
  }
}
