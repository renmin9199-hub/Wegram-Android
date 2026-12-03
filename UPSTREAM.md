# Upstream and corresponding source

Wegram is based on [Telegram Android 13.2.2 (7303)](https://github.com/TelegramMessenger/Telegram-Android/commit/21f7d109da6ab3506c9e9577f98c6a38771ab335) at revision `21f7d109da6ab3506c9e9577f98c6a38771ab335`. The current Git history starts with the vendored Wegram 13.2.2 (73209) source snapshot `25c3166ceeac37a7c817ac0835b98f906e63a9da`. The [source manifest](WEGRAM_SOURCE_MANIFEST.json) records the upstream provenance and vendor revisions.

The published Wegram 13.2.2 (73759) ARM64 Public Beta corresponds to [the 73759 tag](https://github.com/renmin9199-hub/Wegram-Android/tree/v13.2.2-beta.73759) at `d356cb04c7b5d9e2a63e0ea0682c6e8a1c3ceb10`. The local 73769 stability candidate uses the Public Beta variant and inherits that source baseline. Its build receipt records the exact candidate commit, tree, signing certificate and APK SHA-256.

On 2026-12-02, the official public Android `master` head was [13.4.0 (7371)](https://github.com/TelegramMessenger/Telegram-Android/commit/378037ad3c81fe838d8e16fbf3af0b4b58e9f0df) at `378037ad3c81fe838d8e16fbf3af0b4b58e9f0df`. The [upstream sync workflow](docs/WEGRAM_DEV_WORKFLOW.md#同步-telegram-官方源码) describes how to verify the release channel and incorporate a new baseline. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Bundled upstream revisions

| Path | Revision |
| --- | --- |
| TMessagesProj/jni/td | 022d60202e446ad1287b9fb68e687c8a0760788b |
| TMessagesProj/jni/tgcalls | 545f5ae599f8282e1ae3f38aaff166d179d75703 |
| TMessagesProj/jni/third_party/absl | 54fac219c4ef0bc379dfffb0b8098725d77ac81b |
| TMessagesProj/jni/third_party/boost-regex | 4cbcd3078e6ae10d05124379623a1bf03fcb9350 |
| TMessagesProj/jni/third_party/boringssl | 2b44a3701a4788e1ef866ddc7f143060a3d196c9 |
| TMessagesProj/jni/third_party/dav1d | 54706fc6bc0cdecab7e9593974a4039cc038fca7 |
| TMessagesProj/jni/third_party/ffmpeg | 8dca1586f468bfcbb78ae3ed618af1361d9f140a |
| TMessagesProj/jni/third_party/libprisma | 94640c63c20eacdf70e37e23198d9ab53c802ebd |
| TMessagesProj/jni/third_party/libvpx | 6df3ec34557879fff673706f4a1d9fbd0f3a6f0e |
| TMessagesProj/jni/third_party/libyuv | 28ce69c2744a6aafdb58564e7b884aec3f66be5f |
| TMessagesProj/jni/third_party/openh264 | 652bdb7719f30b52b08e506645a7322ff1b2cc6f |
| TMessagesProj/jni/third_party/wamr | 25bd7eb63e828e4bd242cc9b38d260b4b31c6605 |
| TMessagesProj/jni/third_party/xiph/ogg | be05b13e98b048f0b5a0f5fa8ce514d56db5f822 |
| TMessagesProj/jni/third_party/xiph/opus | 22244de5a79bd1d6d623c32e72bf1954b56235be |
| TMessagesProj/jni/third_party/xiph/opusfile | a55c164e9891a9326188b7d4d216ec9a88373739 |
| TMessagesProj/jni/tlottie | 31f1b542f88e7b4be9a01e749920d857535fc715 |
| TMessagesProj/jni/twidget/twidget | 4769d72c5c5a9bace3c7bd8b6308cb79bc150bab |
| TMessagesProj/jni/twidget/widget-sandbox | c498cefddefaba765282c9f3ab0b330f4bc990f6 |
| TMessagesProj/jni/twidget/widget-sandbox/packages/ios/Sources/CQuickJS/quickjs | ca3594dae5fd0dd6d667be74a322e8e935a2d217 |
| TMessagesProj/jni/wallet-engine | 5c65e47cb8d68727c20d89382d0bc51292486b9a |
| TMessagesProj/lib/jlatexmath | 919e50b2f6f64b04b712cdb13d558ff9ecf9c8ed |
| TMessagesProj_Modules/media | 09b6c97c0d691c50cd4541e1573995d4066d6f5c |

## Export scope

Production parameters and signing are configured locally. The export leaves out sample or private keys, service configuration, internal records and unrelated test-only credential fixtures. The corresponding source and build scripts are tracked here. Public Beta excludes the optional GSA AAR.

- TMessagesProj/jni/twidget/widget-sandbox/packages/ios/Sources/CQuickJS/quickjs/test262 at 5ef1e5723be95296f36afb0386676fed0205869c is an upstream iOS test suite outside this Android build.
