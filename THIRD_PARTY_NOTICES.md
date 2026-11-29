# Third-party notices

Wegram includes work from Telegram Android. The upstream revision is `21f7d109da6ab3506c9e9577f98c6a38771ab335`. The repository retains the original copyright notices and root [GNU GPL version 2 text](LICENSE). Individual components retain their own terms and notices.

| Component | License material in the source tree |
| --- | --- |
| Telegram Android and bundled JNI integration | `LICENSE` and file headers under `TMessagesProj/` |
| Media3, Abseil, OpenH264 and WebAssembly Micro Runtime | Individual upstream license files in `TMessagesProj_Modules/media/` and `TMessagesProj/jni/third_party/` |
| BoringSSL, libvpx, libyuv, libprisma, dav1d, Ogg, Opus and opusfile | License and copyright notices in their vendor directories |
| Telegram-related TD, tgcalls, tlottie, widget and wallet components | License notices in each pinned directory under `TMessagesProj/jni/` |
| FFmpeg | License files and configuration-dependent obligations in `TMessagesProj/jni/third_party/ffmpeg/`. Android build recipes are under `TMessagesProj/jni/prebuild/` |
| JLaTeXMath and font resources | Licenses under `TMessagesProj/lib/jlatexmath/` and applicable font notices |
| Android SDK components, Google Play services, Firebase and other declared Gradle dependencies | Applicable component terms and notices. See dependency versions in the Gradle files. |

Public Beta does not include the optional Google GSA verification AAR or the Google Assistant voice adapters that depend on it. The pinned tgcalls code is compiled from its bundled source in the Android VoIP CMake target and carries its [GNU LGPL version 3 notice](TMessagesProj/jni/tgcalls/LICENSE). The corresponding [GNU GPL version 3 text](TMessagesProj/jni/third_party/ffmpeg/COPYING.GPLv3) is retained with the vendor documents. Each file keeps its existing terms, including GPL version 2 or later where stated.

Developers can use the documented build to modify the client or replace and relink its bundled libraries, using local API and signing inputs. The release signing key is not required to build or independently install a modified client. Use a separate test device or application ID if your signing certificate differs from the installed release. The native sources, imported archives and recipes under [jni/prebuild](TMessagesProj/jni/prebuild) are retained with the fixed toolchain and revision information.
