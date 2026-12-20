import '../format.dart';

class DupMember {
  final String assetId, folder, mediaType;
  final int sizeBytes, width, height, createdTs;
  final double similarity;
  final bool recommended;
  bool delete; // true = marked for removal

  DupMember.fromJson(Map<String, dynamic> j)
      : assetId = j['asset_id'] as String,
        folder = j['folder'] as String,
        mediaType = j['media_type'] as String,
        sizeBytes = (j['size_bytes'] as num).toInt(),
        width = (j['width'] as num).toInt(),
        height = (j['height'] as num).toInt(),
        createdTs = (j['created_ts'] as num).toInt(),
        similarity = (j['similarity'] as num).toDouble(),
        recommended = j['is_recommended'] == true,
        delete = j['is_recommended'] != true; // best photo is kept by default

  int get pixels => width * height;
}

class DupSet {
  final String id, kind;
  final int index;
  final List<DupMember> members; // best first (server ranking)

  DupSet.fromJson(Map<String, dynamic> j, this.index)
      : id = j['id'] as String,
        kind = j['kind'] as String,
        members = (j['members'] as List)
            .map((m) => DupMember.fromJson(Map<String, dynamic>.from(m as Map)))
            .toList();

  bool get exact => kind == 'exact';
  List<DupMember> get keep => members.where((m) => !m.delete).toList();
  List<DupMember> get remove => members.where((m) => m.delete).toList();
  int get totalBytes => members.fold(0, (s, m) => s + m.sizeBytes);
  String get title => 'Set ${(index + 1).toString().padLeft(2, '0')}';
  String get subtitle =>
      '${members.length} ${kind == 'video' ? 'videos' : 'photos'} · ${formatBytes(totalBytes)}';

  String get badge {
    switch (kind) {
      case 'exact':
        return 'Exact';
      case 'burst':
        return 'Burst';
      case 'video':
        return 'Video';
      default:
        final others = members.where((m) => !m.recommended);
        if (others.isEmpty) return 'Similar';
        final minSim = others.map((m) => m.similarity).reduce((a, b) => a < b ? a : b);
        return '${(minSim * 100).floor()}% similar';
    }
  }
}
