
import 'dart:math';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Tokens and the install id live in secure storage.
class TokenStore {
  static const _s = FlutterSecureStorage();

  static const _kAccess = 'access';
  static const _kRefresh = 'refresh';
  static const _kUser = 'uid';
  static const _kInstall = 'install_id';

  Future<String> installId() async {
    var v = await _s.read(key: _kInstall);

    if (v == null) {
      final r = Random.secure();

      v = List.generate(
        48,
            (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0'),
      ).join();

      await _s.write(key: _kInstall, value: v);
    }

    return v;
  }

  Future<void> resetInstallId() {
    return _s.delete(key: _kInstall);
  }

  Future<String?> get access => _s.read(key: _kAccess);

  Future<String?> get refresh => _s.read(key: _kRefresh);

  Future<String?> get userId => _s.read(key: _kUser);

  Future<void> save({
    required String access,
    required String refresh,
    required String userId,
  }) async {
    await _s.write(key: _kAccess, value: access);
    await _s.write(key: _kRefresh, value: refresh);
    await _s.write(key: _kUser, value: userId);
  }

  Future<void> clearSession() async {
    await _s.delete(key: _kAccess);
    await _s.delete(key: _kRefresh);
    await _s.delete(key: _kUser);
  }
}
