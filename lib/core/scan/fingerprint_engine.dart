import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:math' as math;
import 'dart:typed_data';
import 'package:crypto/crypto.dart';
import 'package:image/image.dart' as img;
import 'package:photo_manager/photo_manager.dart';

/// On-device analysis. Pixels and file paths NEVER leave the phone — only the fingerprint map below is uploaded.
class FingerprintEngine {
  static Future<Map<String, dynamic>?> compute(AssetEntity a, String folderLabel) async {
    final file = await a.originFile;
    if (file == null) return null;
    final isVideo = a.type == AssetType.video;
    final thumb = await a.thumbnailDataWithSize(const ThumbnailSize(256, 256), quality: 80);
    final path = file.path;
    final size = await file.length();
    final r = await Isolate.run(() => _work(path, thumb, size, isVideo)); // heavy work off the UI isolate
    return {
      'asset_id': a.id,
      'media_type': isVideo ? 'video' : 'image',
      'folder': folderLabel,
      'sha256': r['sha256'],
      if (r['phash'] != null) 'phash': r['phash'],
      'size_bytes': size,
      'width': a.width,
      'height': a.height,
      'duration_ms': isVideo ? a.videoDuration.inMilliseconds : 0,
      'created_ts': a.createDateTime.millisecondsSinceEpoch,
      if (r['blur'] != null) 'blur_score': r['blur'],
      'is_screenshot': folderLabel.toLowerCase().contains('screenshot'),
    };
  }
}

Future<Map<String, dynamic>> _work(String path, Uint8List? thumb, int size, bool isVideo) async {
  final sha = isVideo ? await _quickHash(path, size) : (await sha256.bind(File(path).openRead()).first).toString();
  String? phash;
  double? blur;
  if (thumb != null) {
    final decoded = img.decodeImage(thumb);
    if (decoded != null) {
      final gray = img.grayscale(decoded);
      phash = _phash(gray);
      if (!isVideo) blur = _laplacianVariance(gray);
    }
  }
  return {'sha256': sha, 'phash': phash, 'blur': blur};
}

/// Videos can be GBs: hash first 1 MB + last 1 MB + exact size. Visual match uses the thumbnail pHash.
Future<String> _quickHash(String path, int size) async {
  const chunk = 1 << 20;
  final raf = await File(path).open();
  final b = BytesBuilder();
  b.add(await raf.read(math.min(size, chunk)));
  if (size > 2 * chunk) {
    await raf.setPosition(size - chunk);
    b.add(await raf.read(chunk));
  }
  await raf.close();
  b.add(utf8.encode(':$size'));
  return sha256.convert(b.toBytes()).toString();
}

/// 64-bit DCT perceptual hash, returned as 16 hex chars.
String _phash(img.Image gray) {
  const n = 32;
  final small = img.copyResize(gray, width: n, height: n, interpolation: img.Interpolation.average);
  final px = List.generate(n, (y) => List.generate(n, (x) => small.getPixel(x, y).r.toDouble()));
  final cosT = List.generate(8, (u) => List.generate(n, (x) => math.cos((2 * x + 1) * u * math.pi / (2 * n))));
  final coef = <double>[];
  for (var v = 0; v < 8; v++) {
    for (var u = 0; u < 8; u++) {
      var s = 0.0;
      for (var y = 0; y < n; y++) {
        final cy = cosT[v][y];
        for (var x = 0; x < n; x++) {
          s += px[y][x] * cosT[u][x] * cy;
        }
      }
      coef.add(s);
    }
  }
  final sorted = [...coef.skip(1)]..sort(); // median excludes the DC term
  final median = sorted[sorted.length ~/ 2];
  final sb = StringBuffer();
  for (var i = 0; i < 64; i += 4) {
    var nib = 0;
    for (var k = 0; k < 4; k++) {
      nib = (nib << 1) | (coef[i + k] > median ? 1 : 0);
    }
    sb.write(nib.toRadixString(16));
  }
  return sb.toString();
}

/// Variance of the Laplacian: low value = blurry.
double _laplacianVariance(img.Image gray) {
  final w = gray.width, h = gray.height;
  if (w < 3 || h < 3) return 0;
  final vals = <double>[];
  for (var y = 1; y < h - 1; y++) {
    for (var x = 1; x < w - 1; x++) {
      final c = gray.getPixel(x, y).r.toDouble();
      vals.add((gray.getPixel(x - 1, y).r + gray.getPixel(x + 1, y).r + gray.getPixel(x, y - 1).r +
          gray.getPixel(x, y + 1).r - 4 * c)
          .toDouble());
    }
  }
  final mean = vals.reduce((a, b) => a + b) / vals.length;
  return vals.fold<double>(0, (s, v) => s + (v - mean) * (v - mean)) / vals.length;
}