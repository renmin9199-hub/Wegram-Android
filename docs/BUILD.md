# Build Wegram Public Beta

Check out the intended Wegram release tag or unpack that tag’s source archive. The reviewed vendor trees are present as regular tracked paths. The upstream submodule revisions are in [UPSTREAM.md](../UPSTREAM.md). Keep the licenses and build scripts with this source.

## Toolchain

- JDK 21 for Gradle and Java 8 language compatibility for the app source.
- Gradle wrapper 8.13 and Android Gradle Plugin 8.13.2.
- Android SDK platform 36, Build-Tools 36.0.0, NDK 27.2.12479018 and CMake 3.22.1.
- Git, Python 3 and the native tools documented under `TMessagesProj/jni/prebuild/` for rebuilding shipped prebuilt dependencies.

On Windows use a short checkout directory to keep native build paths within toolchain limits. Set the SDK path through your local Android tooling or an ignored `local.properties`.

## Local inputs

Copy `wegram.local.properties.example` to `wegram.local.properties` and configure your own Telegram client application credentials and local signing key. The example contains placeholders. Maintainers building an upgrade must retain the existing app ID and distribution certificate. Independent builds have their own signing relationship. Optional Firebase and Maps configuration is supplied locally when enabled. Never commit a keystore, its password, session files, device backups or production configuration.

## Build the ARM64 candidate

```sh
./gradlew :TMessagesProj_App:assembleAfatRelease -PwegramPublicBeta=true -Pandroid.injected.build.abi=arm64-v8a -Pandroid.injected.testOnly=false
```

On Windows use `gradlew.bat` with those same arguments. This checkout builds `TMessagesProj_App/build/intermediates/apk/afat/release/app.apk`. AGP versions can also place the artifact under `TMessagesProj_App/build/outputs/apk/afat/release/`. The opt-in build retains application ID `app.wegram.android.beta` and the afat version code mapping. `gradle.properties` supplies the version. Build options, source snapshot, embedded client configuration and signer all need to match to reproduce the release artifact.

Use Android SDK `aapt2` or `apkanalyzer` to inspect the final Manifest, `apksigner verify --verbose --print-certs` to check the signer, and `zipalign -c -P 16 -v 4` to check the package. Confirm package, version, debug flags, split requirements and `arm64-v8a` contents before attempting a normal install and a same-signer upgrade.

The Public Beta build uses the Android client path without the optional GSA verification AAR from other variants. Keep the source manifest, local toolchain versions, build arguments and the actual package certificate when recording release provenance.
