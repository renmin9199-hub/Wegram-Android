#!/usr/bin/env bash
# Run only in the disposable GitHub-hosted runner allocated for the smoke workflow.
set -euo pipefail

if [[ "$#" != 3 || "${GITHUB_ACTIONS:-}" != true || "${RUNNER_ENVIRONMENT:-}" != github-hosted ]]; then
    printf '%s\n' 'This launcher requires an isolated GitHub-hosted runner and APK, evidence directory, page size arguments.' >&2
    exit 2
fi
apk="$1"
output="$2"
page_size="$3"

case "$page_size" in
    4096) image='system-images;android-35;google_apis;x86_64' ;;
    16384) image='system-images;android-35;google_apis_ps16k;x86_64' ;;
    *) printf '%s\n' 'Expected page size 4096 or 16384.' >&2; exit 2 ;;
esac

test -c /dev/kvm
test -r /dev/kvm
test -w /dev/kvm
test -f "$apk"
mkdir "$output"
export JAVA_HOME="$JAVA_HOME_21_X64"
export PATH="$JAVA_HOME/bin:$PATH"
# Keep older SDK tools and the current emulator on the same disposable Android home.
export ANDROID_SDK_HOME="$RUNNER_TEMP/wegram-android-home"
export ANDROID_USER_HOME="$ANDROID_SDK_HOME/.android"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
unset ADB_SERVER_SOCKET ADB_SERVER_HOST ADB_SERVER_PORT ANDROID_ADB_SERVER_PORT \
    ANDROID_ADB_SERVER_ADDRESS ANDROID_SERIAL

sdk="$ANDROID_SDK_ROOT"
emulator="$sdk/emulator/emulator"
adb_program="$sdk/platform-tools/adb"
serial='emulator-5554'
adb=("$adb_program" -H 127.0.0.1 -P 5037 -s "$serial")
avd='wegram-testdc-api35'

sdkmanager --sdk_root="$sdk" --install 'emulator' "$image" </dev/null
"$emulator" -accel-check | tee "$output/kvm-check.txt"
# Start the daemon locally. ADB treats an explicit -H as a remote server and will not start it.
"$adb_program" -P 5037 start-server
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
shutdown() {
    if kill -0 "$emulator_pid" 2>/dev/null; then
        timeout 10s "${adb[@]}" emu kill >/dev/null 2>&1 || kill "$emulator_pid" 2>/dev/null || true
    fi
}
trap shutdown EXIT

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

compat_args=()
if [[ "$page_size" == 16384 ]]; then
    # Force no backcompat only inside the newly created Google APIs test AVD.
    [[ "$("${adb[@]}" shell getconf PAGE_SIZE | tr -d '\r')" == 16384 ]]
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
    compat_args+=(--require-no-16kb-compat)
fi
"${adb[@]}" shell cmd connectivity airplane-mode enable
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

cat > "$output/onboarding-steps.json" <<'JSON'
[
  {"op": "wait", "seconds": 2},
  {"op": "assert", "by": "content-desc", "value": "Page 1 of 6"},
  {"op": "assert", "by": "text", "value": "Sign in with up to 30 accounts"},
  {"op": "screenshot"},
  {"op": "tap", "by": "text", "value": "Next"},
  {"op": "wait", "seconds": 1},
  {"op": "assert", "by": "content-desc", "value": "Page 2 of 6"},
  {"op": "assert", "by": "text", "value": "Replies & menus"}
]
JSON

python3 -B Tools/tests/android_emulator_smoke.py \
    --adb "$adb_program" --serial "$serial" --apk "$apk" --package app.wegram.android.testdc.beta \
    --build-tools "$sdk/build-tools/36.0.0" --java "$JAVA_HOME/bin/java" \
    --require-native-abi x86_64 --require-page-size "$page_size" --allow-test-only \
    "${compat_args[@]}" --steps "$output/onboarding-steps.json" --output "$output/runtime"


pid="$("${adb[@]}" shell pidof app.wegram.android.testdc.beta | tr -d '\r' | awk '{print $1}' || true)"
: > "$output/testdc-runtime-marker.txt"
if [[ "$pid" =~ ^[0-9]+$ ]]; then
    "${adb[@]}" logcat -d --pid="$pid" -s 'WegramTestDC:I' > "$output/testdc-runtime-marker.txt" || true
fi
python3 - "$output/runtime/report.json" "$output/testdc-runtime-marker.txt" <<'PY'
import json
from pathlib import Path
import sys

report, log = map(Path, sys.argv[1:])
result = json.loads(report.read_text(encoding="utf-8"))
forced = "WEGRAM_TEST_DC_ONLY_V1" in log.read_text(encoding="utf-8")
result["nativeTestDcStartupMarker"] = forced
if not forced:
    result.update(status="FAIL", reason="Test DC startup marker was absent from the app process log.")
report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
sys.exit(0 if forced else 1)
PY

