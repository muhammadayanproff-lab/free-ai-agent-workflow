# Free AI Agent Android app

This is the native Android shell for the mobile dashboard. The GitHub Actions build copies the current `mobile-app/` web assets into the Android app's local assets and builds a debug APK.

## Build
The workflow `.github/workflows/build-android-apk.yml` builds on pushes affecting `android-app/**` or `mobile-app/**` and uploads `app-debug.apk` as a downloadable workflow artifact.

The dashboard currently runs locally inside the Android app. AI-agent start/stop controls and live run status still require the separately planned secure backend; this APK does not claim those functions are connected.
