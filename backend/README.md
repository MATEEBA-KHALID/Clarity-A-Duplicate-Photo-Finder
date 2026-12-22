# Clarity (Flutter app)

**Clarity** is an Android app that finds duplicate and visually similar photos and videos and helps you decide which copy to keep. Your photos stay on your phone: the app creates a small fingerprint of each photo on the device and sends only those fingerprints to the [Clarity backend](../backend/README.md).

<!-- Add screenshots from the running app, for example:
<p align="center">
  <img src="docs/screenshots/welcome.png" width="160">
  <img src="docs/screenshots/consent.png" width="160">
  <img src="docs/screenshots/choose_scan.png" width="160">
  <img src="docs/screenshots/scanning.png" width="160">
</p>
-->

---

## Contents
- [Features](#features)
- [How it works](#how-it-works)
- [Screens](#screens)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Privacy and safety](#privacy-and-safety)
- [Status and known limitations](#status-and-known-limitations)
- [Troubleshooting](#troubleshooting)
- [Team](#team)

---

## Features
- **Consent first.** Terms and Privacy are shown before anything else. Declining closes the app.
- **Gallery permission and real folders.** Folders are listed with item counts; messaging-app folders are shown as **WhatsApp**.
- **On-device fingerprinting.** SHA-256, a 64-bit perceptual hash, a blur score and basic metadata, computed in a background isolate so the UI stays smooth.
- **Exact and similar detection.** Duplicates are grouped by the server; the similarity threshold is adjustable (default 8 of 64 bits).
- **Live scan animation.** The progress ring follows real server progress (Server-Sent Events, with an 800 ms polling fallback).
- **Best-photo suggestion.** The sharpest, highest-resolution copy is pre-selected to keep. You can change it.
- **Safe deletion.** At least one photo in every set is always kept. On Android 11 and later, removed photos go to the system Trash so they can be restored.
- **Cleanup history.** The final screen shows space recovered and recent scans.

## How it works
1. **Consent and registration.** The app creates a random install ID, stores it in encrypted storage and registers an anonymous account with the backend.
2. **Choose what to scan.** After the user allows gallery access, folders are listed and selected.
3. **Scan.** For each photo the phone computes its fingerprint and uploads it in batches of 50. The server groups them in the background.
4. **Review.** Results show exact and similar sets. The Compare screen lets you pick what to keep.
5. **Clean up.** Chosen photos are moved to the Trash on the phone first. Only then does the app tell the server what was removed.

## Screens
| # | Screen | File |
|---|---|---|
| 1 | Welcome | `lib/welcome_screen.dart` |
| 2 | Consent (Terms and Privacy) | `lib/consent_screen.dart` |
| 3 | Choose Scan (permission and folders) | `lib/choose_scan_screen.dart` |
| 4 | Scanning (live progress ring) | `lib/scanning_screen.dart` |
| 5 | Results (All / Exact / Similar) | `lib/results_screen.dart` |
| 6 | Compare Photos | `lib/compare_photos_screen.dart` |
| 7 | Cleanup Complete | `lib/cleanup_complete_screen.dart` |

## Tech stack
| Purpose | Package / tool |
|---|---|
| UI | Flutter (Dart), Material 3, `google_fonts` (Inter) |
| Gallery access | `photo_manager` |
| Networking | `dio` (with automatic token refresh) |
| Secure storage | `flutter_secure_storage` (encrypted shared preferences) |
| Fingerprinting | `crypto`, `image`, `Isolate.run` |
| Android | `minSdk 23`, Java/Kotlin 17 |

## Project structure
```
app/
├── android/app/
│   ├── build.gradle.kts                  # minSdk 23, Java 17
│   └── src/debug/AndroidManifest.xml     # debug only: INTERNET + cleartext HTTP
└── lib/
    ├── main.dart
    ├── app_theme.dart                    # colours, typography
    ├── common_widgets.dart               # PrimaryButton, SecondaryButton, CircleIconButton, PhotoTile
    ├── legal_text.dart                   # Terms and Privacy text (placeholder)
    ├── *_screen.dart                     # the 7 screens
    └── core/
        ├── api/                          # ClarityApi, TokenStore, ApiConfig, error mapping
        ├── scan/                         # ScanController, FingerprintEngine, GalleryAccess,
        │                                 # SafeDelete, scan animation binding
        ├── models/                       # DupSet, DupMember
        ├── ui/                           # AssetThumb (real thumbnails)
        ├── format.dart
        └── app_services.dart             # shared ClarityApi instance
```
The hero image on the Welcome screen is `assets/images/img01.png` (declared in `pubspec.yaml`).

## Getting started

### Prerequisites
- Flutter SDK (stable) and Android Studio with the Android SDK
- **JDK 21** for the Android build. Newer JDKs, such as Java 25, can break the Gradle build. Set `JAVA_HOME` to JDK 21 and run `flutter config --jdk-dir "<path-to-jdk-21>"`.
- A running [Clarity backend](../backend/README.md)

### 1. Start the backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Keep it running. On Windows, allow Python through the firewall if asked.

### 2. Install app dependencies
```bash
cd app
flutter clean
flutter pub get
```

### 3. Run the app
The backend address is set at build time with `CLARITY_API`.

| Where you run | Command |
|---|---|
| Android emulator | `flutter run --dart-define=CLARITY_API=http://10.0.2.2:8000` |
| Real phone (same Wi-Fi as your PC) | `flutter run --dart-define=CLARITY_API=http://<YOUR_PC_IP>:8000` |

In Android Studio, put the `--dart-define=...` text in **Run → Edit Configurations → Additional run args**.

Plain `http://` works only in **debug** builds, because the debug manifest enables cleartext traffic. Release builds must use HTTPS.

### What you should see
Welcome → Get started → Terms & Privacy (Agree) → Allow gallery access → pick folders → Scan → live progress from the server → results → compare → Trash → Cleanup complete. The backend terminal logs register, progress, fingerprints, complete, groups and resolve calls.

## Configuration
| Setting | Where | Default |
|---|---|---|
| Backend URL | `--dart-define=CLARITY_API=...` (`lib/core/api/api_config.dart`) | `https://api.example.com` (placeholder, you must override it) |
| App version sent to the server | `ApiConfig.appVersion` | `1.0.0` |
| Terms and Privacy text | `lib/legal_text.dart` | Placeholder, replace before publishing |

## Privacy and safety
- **Uploaded:** SHA-256 digest, 64-bit perceptual hash, blur score, size, width, height, timestamp, folder label and an opaque gallery ID.
- **Never uploaded:** photo pixels, thumbnails, file names or file paths.
- Access and refresh tokens and the install ID are kept in encrypted storage on the device.
- Deleting is always the user's decision, and the app refuses to remove the last photo of a set.
- The server enforces consent: without a current consent record, scan requests are rejected.

## Status and known limitations
| Area | Status |
|---|---|
| 7 screens, consent, permission, folders, scan, results, compare, cleanup | Implemented |
| On-device fingerprinting and live progress | Implemented |
| Lifetime statistics, weekly report, gallery insights, account deletion | Backend ready, **not yet shown in the app** |
| AI embedding similarity | Backend supports it, **the app does not send embeddings yet** |
| Rotated or mirrored copies, large crops | Not reliably detected by the perceptual hash |
| Release build over HTTPS, Play Store listing | Not done |

Other notes:
- Terms and Privacy text is placeholder text.
- The Welcome screen text "Nothing leaves your phone" is not exact, because fingerprints do leave the phone. Suggested wording: "Your photos never leave your phone."
- Videos use a quick hash (first and last 1 MB plus size) and a thumbnail hash.
- On Android 10 and lower, deletion is permanent because the system Trash is not available.
- Automated tests currently cover the backend only. App testing on devices should be recorded by the team.

## Troubleshooting
| Problem | Fix |
|---|---|
| Gradle or Java error such as "Unsupported class file major version" | Use JDK 21, set `JAVA_HOME`, run `flutter config --jdk-dir`, then `./gradlew --stop`, `flutter clean`, `flutter run`. |
| App cannot reach the server | Emulator: use `10.0.2.2`. Phone: same Wi-Fi, correct PC IP, firewall allows port 8000. Make sure the backend was started with `--host 0.0.0.0`. |
| "Cleartext HTTP not permitted" | Run a debug build, or use HTTPS. |
| Backend errors after an update | Delete the old `clarity.db` and restart the backend. |
| No folders listed | Grant photo/video access when asked. If you denied it twice, enable it in system Settings. |

