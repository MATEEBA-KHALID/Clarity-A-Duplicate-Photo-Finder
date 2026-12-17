import 'package:photo_manager/photo_manager.dart';

class FolderInfo {
  final String label; // what the UI shows ("WhatsApp" replaces "Messaging")
  final List<AssetPathEntity> paths;
  int count;
  FolderInfo(this.label, this.paths, this.count);
}

class GalleryAccess {
  /// Call from the folder-selection screen, AFTER the consent gate.
  static Future<bool> requestPermission() async {
    final ps = await PhotoManager.requestPermissionExtend();
    return ps.hasAccess; // authorized or limited
  }

  static String _label(String raw) {
    final n = raw.toLowerCase();
    if (n.contains('whatsapp')) return 'WhatsApp'; // "WhatsApp Images" + "WhatsApp Video" => one folder
    final cleaned = raw.replaceAll(RegExp(r'[^\w \-.()]'), '').trim(); // matches server's folder-label rule
    return cleaned.isEmpty ? 'Other' : (cleaned.length > 64 ? cleaned.substring(0, 64) : cleaned);
  }

  /// Real device folders, merged by label.
  static Future<List<FolderInfo>> listFolders() async {
    final paths = await PhotoManager.getAssetPathList(type: RequestType.common);
    final byLabel = <String, FolderInfo>{};
    for (final p in paths) {
      if (p.isAll) continue;
      final c = await p.assetCountAsync;
      if (c == 0) continue;
      final label = _label(p.name);
      final f = byLabel.putIfAbsent(label, () => FolderInfo(label, [], 0));
      f.paths.add(p);
      f.count += c;
    }
    final list = byLabel.values.toList()..sort((a, b) => b.count.compareTo(a.count));
    return list;
  }
}
