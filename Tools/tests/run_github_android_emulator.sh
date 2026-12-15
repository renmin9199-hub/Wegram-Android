#!/usr/bin/env bash
# Test DC is confined to GitHub-hosted runners. Signed candidates use a new disposable AVD.
set -euo pipefail
umask 077

hosted=false
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
    [[ "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || exit 2
    hosted=true
    export JAVA_HOME="$JAVA_HOME_21_X64"
fi

if [[ "$#" == 5 && "$1" == --candidate ]]; then
    lane=candidate
    apk="$2"; output="$3"; abi="$4"; digest="$5"
    [[ "$abi" == x86_64 || "$abi" == arm64-v8a ]] || exit 2
    page_size=16384
    api=36
    image="system-images;android-36;google_apis_ps16k;$abi"
    package=app.wegram.android.beta
    extra=(--expected-sha256 "$digest" --require-no-16kb-compat)
elif [[ "$#" == 3 && "$hosted" == true ]]; then
    lane=testdc
    apk="$1"; output="$2"; page_size="$3"
    abi=x86_64
    api=35
    package=app.wegram.android.testdc.beta
    extra=(--allow-test-only)
    case "$page_size" in
        4096) image='system-images;android-35;google_apis;x86_64' ;;
        16384) image='system-images;android-35;google_apis_ps16k;x86_64'
               extra+=(--require-no-16kb-compat) ;;
        *) echo 'Expected page size 4096 or 16384.' >&2; exit 2 ;;
    esac
else
    echo 'Use --candidate APK NEW_OUTPUT arm64-v8a|x86_64 APK_SHA256, or a GitHub-hosted Test DC run.' >&2
    exit 2
fi

test -f "$apk"
sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Set ANDROID_SDK_ROOT}}"
export ANDROID_HOME="$sdk" ANDROID_SDK_ROOT="$sdk"
export PATH="$JAVA_HOME/bin:$PATH"
emulator="$sdk/emulator/emulator"
adb_program="$sdk/platform-tools/adb"
serial='emulator-5554'
adb=("$adb_program" -H 127.0.0.1 -P 5037 -s "$serial")
avd="wegram-$lane-api$api-$$"
mkdir "$output"
smoke=(python3 -B Tools/tests/android_emulator_smoke.py
       --adb "$adb_program" --serial "$serial" --apk "$apk" --package "$package"
       --build-tools "$sdk/build-tools/36.0.0" --java "$JAVA_HOME/bin/java"
       --lane "$lane" --image "$image" --expected-avd "$avd"
       --require-native-abi "$abi" --require-page-size "$page_size" "${extra[@]}")

# Retain the APK identity and UNVERIFIED checks even if SDK setup or boot cannot complete.
scratch=
emulator_pid=
shutdown() {
    if [[ -n "$emulator_pid" ]] && kill -0 "$emulator_pid" 2>/dev/null; then
        kill "$emulator_pid" 2>/dev/null || true
        wait "$emulator_pid" 2>/dev/null || true
    fi
    if [[ ! -f "$output/runtime/report.json" && -f "$output/preflight/report.json" ]]; then
        mkdir -p "$output/runtime"
        cp "$output/preflight/"*.json "$output/runtime/"
    fi
    if [[ -n "$scratch" && "$scratch" == */wegram-avd.???????? ]]; then
        rm -rf -- "$scratch"
    fi
}
trap shutdown EXIT
"${smoke[@]}" --inspect-only --output "$output/preflight"

case "$(uname -s)/$(uname -m)/$abi" in
    Linux/x86_64/x86_64)
        [[ -c /dev/kvm && -r /dev/kvm && -w /dev/kvm ]] || { echo 'KVM unavailable.' >&2; exit 2; } ;;
    Darwin/arm64/arm64-v8a) ;;
    *) echo 'Use native Linux x86_64 with KVM, or an Apple Silicon Mac for arm64-v8a.' >&2; exit 2 ;;
esac
# macOS has no GNU timeout. Only ADB commands are wrapped.
if ! command -v timeout >/dev/null; then
    timeout() {
        python3 -c 'import subprocess, sys
try:
    sys.exit(subprocess.run(sys.argv[2:], timeout=int(sys.argv[1].rstrip("s"))).returncode)
except subprocess.TimeoutExpired:
    sys.exit(124)' "$@"
    }
fi
scratch="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/wegram-avd.XXXXXXXX")"
export ANDROID_SDK_HOME="$scratch"
export ANDROID_USER_HOME="$ANDROID_SDK_HOME/.android"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
unset ADB_SERVER_SOCKET ADB_SERVER_HOST ADB_SERVER_PORT ANDROID_ADB_SERVER_PORT \
    ANDROID_ADB_SERVER_ADDRESS ANDROID_SERIAL

sdkmanager --sdk_root="$sdk" --install 'emulator' "$image" </dev/null
"$emulator" -accel-check | tee "$output/kvm-check.txt"
# Start the daemon locally. ADB treats an explicit -H as a remote server and will not start it.
"$adb_program" -P 5037 start-server
# Never act on a pre-existing emulator at the reserved console port.
if "$adb_program" -P 5037 devices | grep -Eq "^$serial[[:space:]]"; then
    echo "Port 5554 is already in use. Leave the existing AVD untouched." >&2
    exit 2
fi
printf 'no\n' | avdmanager create avd -n "$avd" -k "$image" -p "$ANDROID_AVD_HOME/$avd.avd"
test -f "$ANDROID_AVD_HOME/$avd.ini"
test -f "$ANDROID_AVD_HOME/$avd.avd/config.ini"
"$emulator" -list-avds | tee "$output/avd-list.txt"
if ! grep -Fxq "$avd" "$output/avd-list.txt"; then
    printf 'Emulator did not find the created AVD %s.\n' "$avd" >&2
    exit 2
fi

"$emulator" -avd "$avd" -port 5554 -accel on -no-window -no-snapshot -no-audio \
    -no-boot-anim -gpu swiftshader -memory 3072 -cores 2 > "$output/emulator.log" 2>&1 &
emulator_pid="$!"

timeout 100s "${adb[@]}" wait-for-device
deadline=$((SECONDS + 120))
while [[ "$(timeout 5s "${adb[@]}" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" != 1 ]]; do
    if (( SECONDS >= deadline )) || ! kill -0 "$emulator_pid" 2>/dev/null; then
        printf '%s\n' 'Android emulator did not finish booting.' >&2
        exit 2
    fi
    sleep 2
done
[[ "$("${adb[@]}" emu avd name | tr -d '\r' | sed -n '1p')" == "$avd" ]]

if [[ "$page_size" == 16384 ]]; then
    # Check the guest kernel before touching compatibility settings on this fresh AVD.
    if [[ "$("${adb[@]}" shell getconf PAGE_SIZE | tr -d '\r')" != 16384 ||
          "$("${adb[@]}" shell getprop ro.product.cpu.abi | tr -d '\r')" != "$abi" ]]; then
        "${smoke[@]}" --dry-run --output "$output/runtime"
        exit 2
    fi
    timeout 20s "${adb[@]}" root
    deadline=$((SECONDS + 25))
    while [[ "$(timeout 5s "${adb[@]}" shell id -u 2>/dev/null | tr -d '\r' || true)" != 0 ]]; do
        if (( SECONDS >= deadline )); then
            printf '%s\n' 'ADB root is unavailable on the 16 KiB test image.' >&2
            exit 2
        fi
        sleep 1
    done
    "${adb[@]}" shell setprop bionic.linker.16kb.app_compat.enabled false
    "${adb[@]}" shell setprop pm.16kb.app_compat.disabled true
fi
"${adb[@]}" shell cmd connectivity airplane-mode enable
"${adb[@]}" shell svc data disable
"${adb[@]}" shell svc wifi disable
"${adb[@]}" shell input keyevent KEYCODE_WAKEUP
"${adb[@]}" shell wm dismiss-keyguard

locale="$("${adb[@]}" shell getprop persist.sys.locale | tr -d '\r')"
if [[ -z "$locale" ]]; then
    locale="$("${adb[@]}" shell getprop ro.product.locale | tr -d '\r')"
fi
if [[ "$locale" != en-US ]]; then
    printf 'Expected English (US) on the fresh AVD; got %s.\n' "$locale" >&2
    exit 2
fi

"${smoke[@]}" --output "$output/runtime"

