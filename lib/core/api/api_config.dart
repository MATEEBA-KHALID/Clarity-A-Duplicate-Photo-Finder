class ApiConfig {
  /// Always HTTPS in release builds. For the Android emulator talking to a local server use http://10.0.2.2:8000
  static const baseUrl = String.fromEnvironment('CLARITY_API', defaultValue: 'https://api.example.com');
  static const appVersion = '1.0.0';
}