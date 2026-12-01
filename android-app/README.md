# Free AI Agent Android app

Native Android application with a local dashboard, mandatory device authentication (strong biometric or the phone's device credential), and encrypted backend credentials stored using Android Keystore AES-GCM.

## Connected features

- Home: recent workflow activity and current running-task count.
- Agents: run supported Product Discovery and Campaign Assets workflows, view agent state, and send bounded task instructions. Event-driven and owner-approval workflows remain protected from manual triggering.
- Schedules: view existing automation, add/edit/delete custom schedules stored by the Cloudflare Durable Object, using Asia/Karachi time.
- Library: list and download actual GitHub Actions artifacts.
- Setup: save/test/disconnect the backend URL and app token; credentials are encrypted on-device.

Backend endpoint: `https://free-ai-agent-backend.muhammadayan-proff.workers.dev`.

The app token is intentionally not embedded in the APK or repository. Enter it once in Setup on the device; Android Keystore encrypts the saved configuration.

## Build
GitHub Actions workflow `.github/workflows/build-android-apk.yml` copies the current `mobile-app/` assets into the native Android project and builds `app-debug.apk`. The artifact is uploaded as `free-ai-agent-android-apk`.
