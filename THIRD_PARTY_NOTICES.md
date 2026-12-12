# Third-party notices

Wegram includes work from Telegram Android. The upstream baseline for Wegram 13.4.6 (74299) is [Telegram Android commit 4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7](https://github.com/TelegramMessenger/Telegram-Android/tree/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7). Earlier baselines and the exact release source are recorded in [UPSTREAM.md](UPSTREAM.md). The repository retains the upstream copyright notices and the [GNU GPL version 2 text](LICENSE). Existing file-level and component terms apply, including GPL version 2 or later where stated.

| Component | License material in the source tree |
| --- | --- |
| Telegram Android and bundled JNI integration | `LICENSE` and file headers under `TMessagesProj/` |
| AndroidX Media3, Abseil and OpenH264 | [Media3 license](TMessagesProj_Modules/media/LICENSE), [Abseil license](TMessagesProj/jni/third_party/absl/LICENSE), [OpenH264 license](TMessagesProj/jni/third_party/openh264/LICENSE) and related notices in those directories |
| BoringSSL, libvpx, libyuv, libprisma, dav1d, Ogg, Opus and opusfile | License and copyright notices in their vendor directories |
| Native Telegram dependencies | Notices and license files in the pinned source for TD, tgcalls, tlottie, MTProto, widgets and their dependencies, Wallet, WebRTC, and other components. The [source manifest](WEGRAM_SOURCE_MANIFEST.json) lists the paths and revisions. |
| FFmpeg | License files and configuration-dependent obligations in `TMessagesProj/jni/third_party/ffmpeg/`. Android build recipes are under `TMessagesProj/jni/prebuild/` |
| JLaTeXMath and font resources | [JLaTeXMath license](TMessagesProj_Modules/jlatexmath/LICENSE) and applicable notices in its module and font directories |
| RE2/J 1.8 | [RE2/J license and copyright notice](https://github.com/google/re2j/blob/re2j-1.8/LICENSE), for bounded private-chat regular-expression matching |
| Android SDK components, Google Play services, Firebase and other declared Gradle dependencies | Applicable component terms and notices. See dependency versions in the Gradle files. |

Public Beta does not include the optional Google GSA verification AAR or the Google Assistant voice adapters that depend on it. The pinned tgcalls code is compiled from its bundled source in the Android VoIP CMake target and carries its [GNU LGPL version 3 notice](TMessagesProj/jni/tgcalls/LICENSE). The [GNU GPL version 3 text](TMessagesProj/jni/third_party/ffmpeg/COPYING.GPLv3) is retained with the vendor documents. The FFmpeg license for a particular build depends on the compiled components and flags. Refer to [FFmpeg's own license summary](TMessagesProj/jni/third_party/ffmpeg/LICENSE.md) and the actual build configuration for the distributed artifact.

The [build documentation](docs/BUILD.md) describes locally supplied API and signing inputs. Independent builds use their own signing keys. The native sources, imported archives and recipes under [jni/prebuild](TMessagesProj/jni/prebuild) record the pinned inputs. For a library that requires a replacement or relinking path, verify that path for the specific distributed artifact.

## Distribution

Preserve the applicable copyright, attribution and license notices and supply the applicable license texts with covered releases. Record modified files and dates as required by the GPL. For a distributed executable, supply complete corresponding source using a method allowed by its GPL version. This includes the source for the covered modules, relevant interface definitions and the scripts used to control compilation and installation. Under GPL v2 section 3, offering equivalent source access from the same place as the binaries is one option for download distribution. The applicable version and distribution method govern the exact obligations. [GNU GPL version 2, sections 1–3 and 6](LICENSE)

Apply component-specific requirements for the artifacts actually shipped, including applicable LGPL notice, replacement and relinking conditions. Retain licensing material and build flags for each delivered channel. Use the fixed release source rather than a changing branch when publishing the Wegram source link. See [the release gate](docs/WEGRAM_RELEASE_GATE.md) and [the brand statement](TRADEMARKS.md).
