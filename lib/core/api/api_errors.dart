import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'api_config.dart';

bool isConsentRequired(Object e) {
  if (e is! DioException || e.response?.statusCode != 403) return false;
  final d = e.response?.data;
  return d is Map && d['detail'] is Map && d['detail']['code'] == 'consent_required';
}

bool isSessionExpired(Object e) => e is DioException && e.response?.statusCode == 401;

String friendlyError(Object e) {
  if (e is DioException) {
    switch (e.type) {
      case DioExceptionType.connectionError:
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
        final hint = kDebugMode ? '\n(${ApiConfig.baseUrl})' : '';
        return 'Cannot reach the Clarity server. Check your connection.$hint';
      default:
        break;
    }
    final code = e.response?.statusCode;
    if (code == 401) return 'Your session expired. Please accept the terms again.';
    if (code == 429) return 'Too many requests. Please wait a moment.';
    if (code != null && code >= 500) return 'The server had a problem. Please try again.';
  }
  return 'Something went wrong. Please try again.';
}