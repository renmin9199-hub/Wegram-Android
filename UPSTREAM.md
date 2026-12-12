# Upstream and corresponding source

## Current public release and source

Wegram Android 13.4.6 (74299) ARM64 Public Beta (`app.wegram.android.beta`) uses Telegram Android 13.4.6 (upstream base build 7421). The Wegram release tag resolves to commit `2bfab26371b77beb75e625c8b984eec7088dba08`, tree `22be8fc3cfa850b7647866f9400553c6dc4d8ffb`. [Public Release](https://github.com/renmin9199-hub/Wegram-Android/releases/tag/v13.4.6-beta.74299) · [Fixed corresponding source](https://github.com/renmin9199-hub/Wegram-Android/tree/2bfab26371b77beb75e625c8b984eec7088dba08) · [Pinned source archive](https://github.com/renmin9199-hub/Wegram-Android/archive/2bfab26371b77beb75e625c8b984eec7088dba08.tar.gz)

The [source manifest at this commit](https://github.com/renmin9199-hub/Wegram-Android/blob/2bfab26371b77beb75e625c8b984eec7088dba08/WEGRAM_SOURCE_MANIFEST.json) records the current vendor revisions and source file digests. Earlier sync notes below are retained for historical attribution. The public release record and APK fingerprints are indexed in [COPYRIGHT.md](COPYRIGHT.md). Working-tree changes and later development builds have their own source records.

## Telegram Android 13.4.6 sync history

The local branch `sync/telegram-13.4.6-7421` applies the upstream changes from `7606ec2c479e52973bb7f6bee76ce30dfa925370` to `4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7` (tree `76c351fe530ae4394af4dbc2446322e2d4afe268`) on Wegram 74179, commit `89ab4a9819aeaaa19fd8749f88c8fe499157988f`. The local backup branch is `backup/wegram-13.4.4-74179-pre1346`. The official properties specify 13.4.6 and base version 7421. The standalone arm64 distribution suffix yields candidate version 74219. [Official source](https://github.com/TelegramMessenger/Telegram-Android/commit/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7)

The chat list inherits the upstream removal of the old `SizeNotifierFrameLayout` blur capture and the newer native `DialogsActivity`, `ActionBar`, `DialogCell`, and `SpoilerEffect` drawing paths. The historical Wegram theme migration is retained. The phase-one candidate does not change the list's existing animation policy.

The updated flattened dependencies are `tinyasr` at `70dc7786290e6481693242ab9f296b6e446576e1`, `twidget` and `widget-sandbox` at their new official pins, and `nova-safe` at the unchanged `a0d05eaabffd719627c9e7304604d60af04acb32` under its new path. The nested QuickJS pin remains `fbc91d85432b967d5ad112308e6c752f7b5a9417`. The source manifest carries all full pins and the two omitted official `update=none` test262 suites. The root import also incorporates the official Rust library, header and CMake changes. The upstream network-engine enablement and fallback behavior remain in effect.

On Windows hosts, WebRTC uses generated forwarding headers that include the same pinned dependency headers by their original paths. This preserves header identity for dual include paths while keeping Gradle cleanup within the build tree. Other hosts use the upstream directory symlinks.

## Telegram Android 13.4.4 sync

The `sync/telegram-13.4.4-7407` branch integrates changes from Telegram Android 13.2.2 (7303), commit `21f7d109da6ab3506c9e9577f98c6a38771ab335`, tree `1a174d80c7205537a3b0f03c2d6267958c4e651c`, to Telegram Android 13.4.4 (7407), commit `7606ec2c479e52973bb7f6bee76ce30dfa925370`, tree `3fa91cdec8d36a25d711cb7ee19bead455731026`. The official Gradle properties declare version `13.4.4` and build `7407`. [Previous Telegram source](https://github.com/TelegramMessenger/Telegram-Android/commit/21f7d109da6ab3506c9e9577f98c6a38771ab335) · [Target Telegram source](https://github.com/TelegramMessenger/Telegram-Android/commit/7606ec2c479e52973bb7f6bee76ce30dfa925370) · [Official version properties](https://raw.githubusercontent.com/TelegramMessenger/Telegram-Android/7606ec2c479e52973bb7f6bee76ce30dfa925370/gradle.properties)

The target is a verified public source snapshot. The expected `release-13.4.4_7407` tag lookup returned HTTP 404. Its correspondence to a signed Telegram APK and a specific release channel remains unverified. [Official tag lookup](https://api.github.com/repos/TelegramMessenger/Telegram-Android/git/ref/tags/release-13.4.4_7407) · [Telegram reproducible builds](https://core.telegram.org/reproducible-builds)

The Wegram 13.4.4 (74079) source record is for a local candidate. The build receipt identifies the integration commit and tree and records the actual artifact version, signing certificate and SHA-256 after verification. The existing application ID is `app.wegram.android.beta`. [Upstream sync workflow](docs/WEGRAM_DEV_WORKFLOW.md#同步-telegram-官方源码) · [Source manifest](WEGRAM_SOURCE_MANIFEST.json)

The official News screen, For You and Added feeds, media prefetch, and protocol use the pinned upstream implementation. The News bottom tab follows the selected account's server `news_feed` policy and Premium status. The upstream chat translation path is retained. News-card automatic language translation and the live Premium and non-Premium account matrix are tracked separately in the candidate verification report. [NewsActivity at the pinned commit](https://github.com/TelegramMessenger/Telegram-Android/blob/7606ec2c479e52973bb7f6bee76ce30dfa925370/TMessagesProj/src/main/java/org/telegram/ui/NewsActivity.java)

## Published source history

Wegram Git history starts with the vendored 13.2.2 (73209) source snapshot `25c3166ceeac37a7c817ac0835b98f906e63a9da`.

Wegram 13.4.4 (74129) ARM64 Public Beta corresponds to commit `5bcd914fb5fc304a25f9b6eb4d3b4f19f7700c35`. The release lists the APK and its checksum. [74129 release](https://github.com/renmin9199-hub/Wegram-Android/releases/tag/v13.4.4-beta.74129)

The published Wegram 13.2.2 (73759) ARM64 Public Beta corresponds to [the 73759 tag](https://github.com/renmin9199-hub/Wegram-Android/tree/v13.2.2-beta.73759) at `d356cb04c7b5d9e2a63e0ea0682c6e8a1c3ceb10`. The local 73769 stability candidate uses the Public Beta variant and inherits that source baseline. Its build receipt records the exact candidate commit, tree, signing certificate and APK SHA-256.

## Bundled upstream revisions at the 13.4.4 sync

The rows cover the 28 direct gitlinks in the historical 13.4.4 target tree and its nested QuickJS source. WAMR at `TMessagesProj/jni/third_party/wamr` and the old `TMessagesProj/lib/jlatexmath` gitlink are retired. jlatexmath is pinned under `TMessagesProj_Modules/jlatexmath`. [Official 13.4.4 submodule declarations](https://raw.githubusercontent.com/TelegramMessenger/Telegram-Android/7606ec2c479e52973bb7f6bee76ce30dfa925370/.gitmodules)

| Path | Revision | Sync change |
| --- | --- | --- |
| `TMessagesProj/jni/mtproto-engine` | `0ba93d87ea300178ad8d2c0f6acdf636163d0000` | added |
| `TMessagesProj/jni/td` | `022d60202e446ad1287b9fb68e687c8a0760788b` | unchanged |
| `TMessagesProj/jni/tgcalls` | `acbf59f0b6108af3afff0d64c7125ac25a27884a` | updated |
| `TMessagesProj/jni/third_party/absl` | `d9b93ccc244c39cb02fc9a3413dbeeed0ac95e70` | updated |
| `TMessagesProj/jni/third_party/boost-regex` | `4cbcd3078e6ae10d05124379623a1bf03fcb9350` | unchanged |
| `TMessagesProj/jni/third_party/boringssl` | `3dc4b63808921e914a3fb1fa61869abc3938781b` | updated |
| `TMessagesProj/jni/third_party/dav1d` | `6c7bee685677fd997a431302be4fea8ea4017606` | updated |
| `TMessagesProj/jni/third_party/ffmpeg` | `74e4393595cf2b5857f0da925c4e0dd74ea306e5` | updated |
| `TMessagesProj/jni/third_party/libprisma` | `94640c63c20eacdf70e37e23198d9ab53c802ebd` | unchanged |
| `TMessagesProj/jni/third_party/libsrtp` | `cd5d177bf1fde755ddb4c7f0d9ff7693f8b49e5e` | added |
| `TMessagesProj/jni/third_party/libvpx` | `6df3ec34557879fff673706f4a1d9fbd0f3a6f0e` | unchanged |
| `TMessagesProj/jni/third_party/libyuv` | `1e2e3a35993609da1d89ac170b907719d555f4b3` | updated |
| `TMessagesProj/jni/third_party/openh264` | `1bca62311e447fd9c39fc93de2c4b96cd5ce971c` | updated |
| `TMessagesProj/jni/third_party/sframe` | `6a37f061f4eda0c6594c91ecf99b5ff498c8c124` | added |
| `TMessagesProj/jni/third_party/sqlite` | `57520227c95396ce39ba6ecaac8d475b78dd3964` | added |
| `TMessagesProj/jni/third_party/xiph/ogg` | `be05b13e98b048f0b5a0f5fa8ce514d56db5f822` | unchanged |
| `TMessagesProj/jni/third_party/xiph/opus` | `22244de5a79bd1d6d623c32e72bf1954b56235be` | unchanged |
| `TMessagesProj/jni/third_party/xiph/opusfile` | `a55c164e9891a9326188b7d4d216ec9a88373739` | unchanged |
| `TMessagesProj/jni/tinyasr` | `5144cc9dc6251fc6f451d59f3431e1664ab07fc3` | added |
| `TMessagesProj/jni/tinylid` | `5fea3f090665ecec763589a5b1c5af43595e3e6d` | added |
| `TMessagesProj/jni/tlottie` | `59164037c284f877c75b9b791d2cdd098b4352a9` | updated |
| `TMessagesProj/jni/twidget/nova` | `a0d05eaabffd719627c9e7304604d60af04acb32` | added |
| `TMessagesProj/jni/twidget/twidget` | `21f54c13d1764ffacfdb7c528603c73d16cf43af` | updated |
| `TMessagesProj/jni/twidget/widget-sandbox` | `8cc07581e844581059269dac79a04144f729117c` | updated |
| `TMessagesProj/jni/twidget/widget-sandbox/packages/ios/Sources/CQuickJS/quickjs` | `fbc91d85432b967d5ad112308e6c752f7b5a9417` | updated |
| `TMessagesProj/jni/voip/webrtc` | `f52456fd658c01de0551d23a44ebfffe0f35c128` | added |
| `TMessagesProj/jni/wallet-engine` | `5c65e47cb8d68727c20d89382d0bc51292486b9a` | unchanged |
| `TMessagesProj_Modules/jlatexmath` | `7f5bf74af829081093b01155dbdd85acd2ee7c90` | added |
| `TMessagesProj_Modules/media` | `393837e1b6f2591d0fa943c176fefeb5952955ad` | updated |

## Export scope

Production parameters and signing are configured locally. The source export excludes sample or private keys, service configuration, internal records and unrelated test-only credential fixtures. The source manifest records the fixture omissions. Public Beta excludes the optional GSA AAR. [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

The test-fixture catalog covers retained exclusions from unchanged dependencies and new exclusions checked against the pinned archives. Archive metadata, IDE files and sample local configuration are excluded by the existing source export rules. The official MTProto engine sources and production dependencies are part of the source scope.

The official submodule configuration declares `update = none` for these test262 suites:

- `TMessagesProj/jni/twidget/nova/tests/test262` at `d53ebc8b1931d9f1541e43d59650776e4b766248`.
- `TMessagesProj/jni/twidget/widget-sandbox/packages/ios/Sources/CQuickJS/quickjs/test262` at `5ef1e5723be95296f36afb0386676fed0205869c`.
