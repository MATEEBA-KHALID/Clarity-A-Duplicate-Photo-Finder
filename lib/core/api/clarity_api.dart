import 'dart:async';
import 'dart:convert';
import 'package:dio/dio.dart';
import 'api_config.dart';
import 'token_store.dart';


class ScanState {
  final String id, status, stage, message, currentFolder;
  final double progress; // 0..1 — bind your animation to this
  final int processed, total, groupsFound, duplicateAssets, reclaimableBytes, blurry, screenshots, large;
  final int removed, recovered; // what the user actually deleted in this scan
  final DateTime createdAt;
  final DateTime? completedAt;
  ScanState.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        status = j['status'],
        stage = j['stage'],
        message = j['message'] ?? '',
        currentFolder = j['current_folder'] ?? '',
        progress = (j['progress'] as num).toDouble(),
        processed = j['processed_assets'],
        total = j['total_assets'],
        groupsFound = j['groups_found'],
        duplicateAssets = j['duplicate_assets'],
        reclaimableBytes = j['reclaimable_bytes'],
        blurry = j['blurry_assets'],
        screenshots = j['screenshot_assets'],
        large = j['large_assets'],
        removed = (j['removed_assets'] ?? 0) as int,
        recovered = ((j['recovered_bytes'] ?? 0) as num).toInt(),
        createdAt = DateTime.parse(j['created_at'] as String).toLocal(),
        completedAt = j['completed_at'] == null ? null : DateTime.parse(j['completed_at'] as String).toLocal();
  bool get isDone => status == 'completed';
  bool get isTerminal => const ['completed', 'failed', 'cancelled'].contains(status);
}

class ClarityApi {
  ClarityApi({TokenStore? store}) : _store = store ?? TokenStore() {
    _dio = Dio(BaseOptions(
      baseUrl: '${ApiConfig.baseUrl}/api/v1',
      connectTimeout: const Duration(seconds: 15),
      receiveTimeout: const Duration(seconds: 30),
      headers: {'Content-Type': 'application/json'},
    ));
    _dio.interceptors.add(InterceptorsWrapper(
      onRequest: (o, h) async {
        if (o.extra['noAuth'] != true) {
          final t = await _store.access;
          if (t != null) o.headers['Authorization'] = 'Bearer $t';
        }
        h.next(o);
      },
      onError: (e, h) async {
        final req = e.requestOptions;
        if (e.response?.statusCode == 401 && req.extra['noAuth'] != true && req.extra['retried'] != true) {
          if (await _refreshOnce()) {
            req.extra['retried'] = true;
            final t = await _store.access;
            req.headers['Authorization'] = 'Bearer $t';
            try {
              return h.resolve(await _dio.fetch(req));
            } on DioException catch (e2) {
              return h.next(e2);
            }
          }
        }
        h.next(e);
      },
    ));
  }

  final TokenStore _store;
  late final Dio _dio;
  Future<bool>? _refreshing; // single-flight: refresh tokens are one-time-use

  Future<bool> _refreshOnce() => _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  Future<bool> _doRefresh() async {
    final rt = await _store.refresh;
    if (rt == null) return false;
    try {
      final r = await _dio.post('/auth/refresh', data: {'refresh_token': rt}, options: Options(extra: {'noAuth': true}));
      await _store.save(access: r.data['access_token'], refresh: r.data['refresh_token'], userId: r.data['user_id']);
      return true;
    } on DioException {
      await _store.clearSession(); // reuse detected or expired -> user must re-register / re-consent
      return false;
    }
  }

  Future<bool> get hasSession async => (await _store.refresh) != null;

  // ---- legal + registration (call only after the user taps "I agree") ----
  Future<Map<String, dynamic>> legal() async =>
      (await _dio.get('/legal/current', options: Options(extra: {'noAuth': true}))).data;

  Future<void> registerWithConsent({bool retry = true}) async {
    final l = await legal();
    try {
      final r = await _dio.post('/auth/register',
          data: {
            'install_id': await _store.installId(),
            'platform': 'android',
            'app_version': ApiConfig.appVersion,
            'consent': {'accepted': true, 'terms_version': l['terms_version'], 'privacy_version': l['privacy_version']},
          },
          options: Options(extra: {'noAuth': true}));
      await _store.save(access: r.data['access_token'], refresh: r.data['refresh_token'], userId: r.data['user_id']);
    } on DioException catch (e) {
      final d = e.response?.data;
      if (e.response?.statusCode == 409 && d is Map && d['detail'] is Map && d['detail']['code'] == 'already_registered') {
        if ((await _store.refresh) != null) return; // this phone already has a session
        if (retry) {
          // session was wiped (e.g. token theft protection) but the server still knows this install id
          await _store.resetInstallId();
          return registerWithConsent(retry: false);
        }
      }
      rethrow;
    }
  }

  /// Call when the API answers 403 consent_required (policies changed).
  Future<void> reconsent() async {
    final l = await legal();
    await _dio.post('/me/consent',
        data: {'accepted': true, 'terms_version': l['terms_version'], 'privacy_version': l['privacy_version']});
  }

  // ---- scans ----
  Future<ScanState> createScan({required List<String> folders, bool includeVideos = true, int threshold = 8}) async =>
      ScanState.fromJson((await _dio.post('/scans',
          data: {'folders': folders, 'include_videos': includeVideos, 'similarity_threshold': threshold}))
          .data);

  Future<void> reportProgress(String scanId, String stage, int total, String? folder) => _dio.post(
      '/scans/$scanId/progress',
      data: {'stage': stage, 'total_assets': total, if (folder != null) 'current_folder': folder});

  Future<void> uploadFingerprints(String scanId, List<Map<String, dynamic>> items) =>
      _dio.post('/scans/$scanId/fingerprints', data: {'items': items});

  Future<void> completeScan(String scanId) => _dio.post('/scans/$scanId/complete');
  Future<void> cancelScan(String scanId) => _dio.post('/scans/$scanId/cancel');

  Future<List<ScanState>> scanHistory({int limit = 10}) async =>
      ((await _dio.get('/scans', queryParameters: {'limit': limit})).data as List)
          .map((e) => ScanState.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList();

  Future<ScanState> getScan(String scanId) async => ScanState.fromJson((await _dio.get('/scans/$scanId')).data);

  /// Live server state. The scan animation listens to this stream, so it can never run ahead of reality.
  Stream<ScanState> scanEvents(String scanId) async* {
    final r = await _dio.get<ResponseBody>('/scans/$scanId/events',
        options: Options(responseType: ResponseType.stream, receiveTimeout: Duration.zero,
            headers: {'Accept': 'text/event-stream'}));
    String event = '';
    await for (final line in r.data!.stream.cast<List<int>>().transform(utf8.decoder).transform(const LineSplitter())) {
      if (line.startsWith('event:')) {
        event = line.substring(6).trim();
      } else if (line.startsWith('data:') && event == 'progress') {
        yield ScanState.fromJson(jsonDecode(line.substring(5).trim()));
      } else if (line.isEmpty) {
        event = '';
      }
    }
  }

  Future<List<dynamic>> groups(String scanId, {String? kind, int limit = 50, int offset = 0}) async =>
      (await _dio.get('/scans/$scanId/groups', queryParameters: {'limit': limit, 'offset': offset, if (kind != null) 'kind': kind}))
          .data['items'];

  Future<Map<String, dynamic>> resolveGroup(String scanId, String groupId,
      {required List<String> keep, required List<String> deleted}) async =>
      (await _dio.post('/scans/$scanId/groups/$groupId/resolve', data: {'keep_asset_ids': keep, 'deleted_asset_ids': deleted}))
          .data;

  Future<Map<String, dynamic>> stats() async => (await _dio.get('/me/stats')).data;
  Future<Map<String, dynamic>> weeklyReport() async => (await _dio.get('/me/report/weekly')).data;

  Future<void> deleteAccount() async {
    await _dio.delete('/me');
    await _store.clearSession();
  }
}