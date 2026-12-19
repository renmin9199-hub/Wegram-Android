# Build Wegram for the website and Google Play

Check out the intended Wegram release tag or unpack that tag’s source archive. The reviewed vendor trees are present as regular tracked paths. The upstream submodule revisions are in [UPSTREAM.md](../UPSTREAM.md). Keep the licenses and build scripts with this source.

| Edition | Gradle task | Application ID | Signing and channels |
| --- | --- | --- | --- |
| Website and GitHub | `:TMessagesProj_App:assembleAfatRelease -PwegramPublicBeta=true` | `app.wegram.android.beta` | Existing distribution signing key. Publish the same checked APK and SHA-256 on both channels. |
| Google Play | `:TMessagesProj_App:bundleAfatRelease -PwegramPlayRelease=true` | `app.wegram.android` | Dedicated upload key. Play App Signing supplies the distribution certificates. |

The website and GitHub APK retains the current Telegram client features and the existing upgrade path. The Play edition disables the native TON and Gram wallet, TON Connect, external revenue payouts, external checkout and purchase entry points that have no provisioned Play Billing catalog. Existing entitlements and supported balance flows remain available. The legacy card checkout and SafetyNet adapters are dependencies of direct distribution only. A local Play test without Firebase or Maps uses an isolated QA configuration and a separate signing key.

Maintain routine updates through the website and GitHub edition. In the days before a planned Play submission, use the latest reviewed website source as the baseline, rerun the Play build with its own channel settings and production inputs, and verify the actual signed bundle and Play-distributed splits.

## Toolchain

- JDK 21 for Gradle. The app compiles with Java 17 language compatibility.
- Gradle wrapper 9.9.2 and Android Gradle Plugin 9.5.2.
- Android SDK platform 36, Build-Tools 36.0.0, NDK 27.2.12479018 and CMake 3.22.1.
- Git, Python 3 and the native tools documented under `TMessagesProj/jni/prebuild/` for rebuilding shipped prebuilt dependencies.

On Windows use a short checkout directory to keep native build paths within toolchain limits. Set the SDK path through your local Android tooling or an ignored `local.properties`.

## Local inputs

### Direct push configuration

For website and GitHub release builds, provide the Android client JSON for `app.wegram.android.beta` at `TMessagesProj_App/src/websiteRelease/google-services.json` or set `ORG_GRADLE_PROJECT_WEGRAM_DIRECT_GOOGLE_SERVICES_FILE` to a private absolute path. Use the same project configured for the Telegram application. Keep all service account private keys outside the checkout and APK. The Google Services plugin supplies the client resources. Analytics stays disabled. The Direct release gate checks the signed package, the approved package/project/sender/app ID fingerprint, the client API key resource and the messaging components. If rotating the application identity, reverify the Telegram binding and update the approved fingerprint after acceptance.

The maintained Direct build commands enable FCM explicitly. Independent builds without a Firebase project can use `-PWEGRAM_FIREBASE_ENABLED=false` for native push. The app retains the native fallback for eligible accounts without Google services or without a current Telegram registration acknowledgement. The local development, offline Test DC and Play variants use their own configuration.

Copy `wegram.local.properties.example` to `wegram.local.properties` and configure your own Telegram client application credentials and local signing key. The example contains placeholders. Maintainers building an upgrade must retain the existing app ID and distribution certificate. Independent builds have their own signing relationship. Supply the Firebase Android client and any Maps settings locally. Never commit a keystore, its password, session files, device backups or production configuration.

## Build the ARM64 candidate

```sh
./gradlew :TMessagesProj_App:assembleAfatRelease -PwegramPublicBeta=true -PWEGRAM_FIREBASE_ENABLED=true -Pandroid.injected.build.abi=arm64-v8a -Pandroid.injected.testOnly=false
```

On Windows use `gradlew.bat` with those same arguments. This checkout builds `TMessagesProj_App/build/intermediates/apk/afat/release/app.apk`. AGP versions can also place the artifact under `TMessagesProj_App/build/outputs/apk/afat/release/`. The opt-in build retains application ID `app.wegram.android.beta` and the afat version code mapping. `gradle.properties` supplies the version. Build options, source snapshot, embedded client configuration and signer all need to match to reproduce the release artifact.

Use Android SDK `aapt2` or `apkanalyzer` to inspect the final Manifest, `apksigner verify --verbose --print-certs` to check the signer, and `zipalign -c -P 16 -v 4` to check the package. Confirm package, version, debug flags, split requirements and `arm64-v8a` contents before attempting a normal install and a same-signer upgrade.

The Public Beta build uses the Android client path without the optional GSA verification AAR from other variants. Keep the source manifest, local toolchain versions, build arguments and the actual package certificate when recording release provenance.

## Build the Google Play app bundle

The Google Play package is `app.wegram.android`. The website Public Beta uses `app.wegram.android.beta`. They install separately and keep their own Android app data. Sign in again on the Play installation. Set the first Play `versionCode` above the highest code already used under the Play package, if any.

In your ignored local configuration, supply the Wegram Telegram API settings, `WEGRAM_PLAY_UPLOAD_STORE_FILE`, `WEGRAM_PLAY_UPLOAD_STORE_PASSWORD`, `WEGRAM_PLAY_UPLOAD_KEY_ALIAS`, `WEGRAM_PLAY_UPLOAD_KEY_PASSWORD`, and `WEGRAM_PLAY_MAPS_KEY`. Enable `WEGRAM_FIREBASE_ENABLED` and supply a `TMessagesProj_App/google-services.json` with a Firebase Android client for `app.wegram.android`. The Direct client override only applies to website release variants. Keep Play credentials separate. Restrict the Maps key to the Play app ID and the production app signing certificate. Google Play uses the upload key for the AAB and the app signing key for Play-distributed APKs. [Android app signing](https://developer.android.com/studio/publish/app-signing)

```powershell
.\gradlew.bat :TMessagesProj_App:bundleAfatRelease -PwegramPlayRelease=true
```

Run `Tools/release/verify_aab.py` with `--expected-package app.wegram.android`, the real version, and the explicit AAB upload and local split signer SHA-256 fingerprints. Supply the AAB and the four locally generated APK sets. The verifier checks identities, signature, Manifest and 16 KiB alignment. Before production, validate the Play-distributed signing certificate from Play Console, run on a 16 KiB Android device or emulator with compatibility disabled, and verify sign-in, billing or unavailable-product handling, Maps, data deletion and background push. [Android 16 KiB page sizes](https://developer.android.com/guide/practices/page-sizes)
