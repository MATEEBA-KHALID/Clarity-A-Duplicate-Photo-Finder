import 'dart:async';
import 'dart:collection';
import 'package:flutter/foundation.dart';
import 'package:photo_manager/photo_manager.dart';
import '../api/api_errors.dart';
import '../api/clarity_api.dart';
import 'fingerprint_engine.dart';
import 'gallery_access.dart';

/// Orchestrates a scan. `state.progress` / `state.stage` / `state.message` come FROM THE BACKEND,
/// so the "Finding duplicates" animation is literally connected to the server's scan state.
class ScanController extends ChangeNotifier {
  ScanController(this.api);
  final ClarityApi api;

  ScanState? state;
  String? error;
  bool needsConsent = false; // server answered 403 consent_required (policies changed)
  bool sessionExpired = false; // server answered 401 after refresh failed
  bool _cancelled = false;
  bool _disposed = false;
  StreamSubscription<ScanState>? _sub;
  Timer? _poll;

  double get progress => state?.progress ?? 0;
  String get message => state?.message ?? 'Preparing scan';
  bool get done => state?.isDone ?? false;

  Future<void> start(List<FolderInfo> selected, {int threshold = 8, bool includeVideos = true}) async {
    _cancelled = false;
    error = null;
    needsConsent = false;
    sessionExpired = false;
    state = null;
    notifyListeners();
    try {
      final created = await api.createScan(
          folders: selected.map((f) => f.label).toList(), includeVideos: includeVideos, threshold: threshold);
      state = created;
      notifyListeners();
      _listen(created.id);

      // 1) enumerate (de-duplicate assets that appear in several albums)
      final queue = Queue<(AssetEntity, String)>();
      final seen = <String>{};
      for (final f in selected) {
        for (final p in f.paths) {
          final total = await p.assetCountAsync;
          for (var page = 0; page * 200 < total; page++) {
            for (final a in await p.getAssetListPaged(page: page, size: 200)) {
              if (!includeVideos && a.type == AssetType.video) continue;
              if (seen.add(a.id)) queue.add((a, f.label));
            }
          }
        }
      }
      await api.reportProgress(created.id, 'indexing', queue.length, null);

      // 2) fingerprint on-device, upload fingerprints only
      var uploaded = 0;
      final batch = <Map<String, dynamic>>[];
      Future<void> flush() async {
        if (batch.isEmpty) return;
        final items = List<Map<String, dynamic>>.of(batch);
        batch.clear();
        await api.uploadFingerprints(created.id, items);
        uploaded += items.length;
      }

      Future<void> worker() async {
        while (queue.isNotEmpty && !_cancelled) {
          final (asset, label) = queue.removeFirst();
          final fp = await FingerprintEngine.compute(asset, label);
          if (fp != null) {
            batch.add(fp);
            if (batch.length >= 50) await flush();
          }
        }
      }

      await Future.wait(List.generate(4, (_) => worker()));
      await flush();
      if (_cancelled) return;

      // 3) hand over to the server-side grouping stage (report the real count if some files were unreadable)
      await api.reportProgress(created.id, 'hashing', uploaded, null);
      await api.completeScan(created.id);
    } catch (e) {
      if (_cancelled) return;
      needsConsent = isConsentRequired(e);
      sessionExpired = isSessionExpired(e);
      error = friendlyError(e);
      _stop();
      notifyListeners();
    }
  }

  void _listen(String id) {
    _sub?.cancel();
    _sub = api.scanEvents(id).listen((s) {
      state = s;
      notifyListeners();
      if (s.isTerminal) _stop();
    }, onError: (_) => _startPolling(id)); // SSE unavailable (proxy etc.) -> poll the same endpoint data
  }

  void _startPolling(String id) {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(milliseconds: 800), (t) async {
      try {
        state = await api.getScan(id);
        notifyListeners();
        if (state!.isTerminal) t.cancel();
      } catch (_) {}
    });
  }

  void _stop() {
    _sub?.cancel();
    _poll?.cancel();
  }

  Future<void> cancel() async {
    _cancelled = true;
    final id = state?.id;
    if (id != null) await api.cancelScan(id);
    _stop();
  }

  @override
  void notifyListeners() {
    if (!_disposed) super.notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _stop();
    super.dispose();
  }
}