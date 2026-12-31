#!/usr/bin/env bash
# Manual, hosted-only, disposable AVD experiment. Never selects a user device.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == Linux ]] || {
  echo "This check requires a disposable GitHub-hosted Linux runner." >&2; exit 2
}
spike=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$spike/../../.." && pwd)
apk="$spike/app/build/outputs/apk/debug/app-debug.apk"
evidence="$spike/evidence"
mkdir -p "$evidence"
export ANDROID_HOME="${ANDROID_HOME:-/usr/local/lib/android/sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
tools="$ANDROID_HOME/build-tools/35.0.0"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image="system-images;android-30;google_apis;x86_64"
adb="$ANDROID_HOME/platform-tools/adb"
serial=emulator-5556
[[ -f "$apk" ]] || { echo "Build the spike debug APK first" >&2; exit 1; }
"$tools/aapt2" dump badging "$apk" > "$evidence/badging.txt"
grep -Fq "package: name='org.example.geckoprobe'" "$evidence/badging.txt"
! grep -Fq "package: name='com.liwei9745.tvboxlan" "$evidence/badging.txt"
if [[ -n $("$adb" devices | awk 'NR>1 && NF {print $1}') ]]; then
  echo "Refusing a runner with existing Android devices" >&2; exit 1
fi
run_dir=$(mktemp -d "$RUNNER_TEMP/gecko-spike.XXXXXXXX")
export ANDROID_AVD_HOME="$run_dir/avd"
mkdir -p "$ANDROID_AVD_HOME"
echo no | "$sdk/avdmanager" create avd -n gecko-spike-fixture -k "$image" --device pixel_2 --force > "$run_dir/avd.log"
"$ANDROID_HOME/emulator/emulator" -avd gecko-spike-fixture -port 5556 -no-snapshot -no-window -no-audio -no-boot-anim -gpu swiftshader_indirect -accel on -no-metrics -memory 3072 > "$run_dir/emulator.log" 2>&1 &
emulator_pid=$!
cleanup() {
  kill "$emulator_pid" 2>/dev/null || true
  wait "$emulator_pid" 2>/dev/null || true
}
trap cleanup EXIT
device() { timeout 180 "$adb" -s "$serial" "$@"; }
for attempt in {1..150}; do
  kill -0 "$emulator_pid" 2>/dev/null || { tail -n 40 "$run_dir/emulator.log"; exit 1; }
  if [[ $(device shell getprop sys.boot_completed 2>/dev/null | tr -d "\r") == 1 ]]; then break; fi
  sleep 2
done
[[ $(device shell getprop sys.boot_completed | tr -d "\r") == 1 ]]
[[ $(device shell getprop ro.kernel.qemu | tr -d "\r") == 1 ]]
[[ $(device shell getprop ro.build.version.sdk | tr -d "\r") == 30 ]]
[[ $(device shell getprop ro.product.cpu.abi | tr -d "\r") == x86_64 ]]
device shell cmd connectivity airplane-mode enable
device shell svc wifi disable
device shell svc data disable
[[ $(device shell settings get global airplane_mode_on | tr -d "\r") == 1 ]]
device shell wm dismiss-keyguard
{
  echo "installedAar=geckoview-x86_64:128.0.20240725162350"
  echo "deviceApi=$(device shell getprop ro.build.version.sdk | tr -d "\r")"
  echo "abi=$(device shell getprop ro.product.cpu.abi | tr -d "\r")"
  echo "airplane=$(device shell settings get global airplane_mode_on | tr -d "\r")"
  echo "apkBytes=$(stat -c%s "$apk")"
  echo "observedAt=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  device shell dumpsys webviewupdate | grep -F "Current WebView package"
} > "$evidence/environment.txt"
device install -r "$apk" | tee "$evidence/install.txt"
grep -Fq "Success" "$evidence/install.txt"
device shell pm path org.example.geckoprobe
device shell am start -W -n org.example.geckoprobe/.MainActivity | tee "$evidence/launch.txt"
result="$evidence/result.txt"
found=0
for attempt in $(seq 1 100); do
  if device shell run-as org.example.geckoprobe cat files/result.txt 2>/dev/null | tr -d "\r" > "$run_dir/result.current"; then
    if grep -Fq "status=" "$run_dir/result.current"; then cp "$run_dir/result.current" "$result"; found=1; break; fi
  fi
  sleep 1
done
[[ $found == 1 ]] || { echo "No GeckoView result after 100 seconds" >&2; exit 1; }
sleep 3
device exec-out screencap -p > "$evidence/gecko.png"
file "$evidence/gecko.png" | tee "$evidence/screenshot-format.txt"
device shell uiautomator dump /sdcard/gecko-window.xml > "$evidence/uiautomator.txt" 2>&1
device exec-out cat /sdcard/gecko-window.xml > "$evidence/window.xml"
[ -s "$evidence/window.xml" ]
device logcat -d -s GeckoProbe:I | tr -d "\r" > "$evidence/logcat.txt"
device shell dumpsys meminfo org.example.geckoprobe > "$evidence/meminfo.txt" || true
device shell dumpsys meminfo > "$evidence/meminfo-all.txt" || true
device shell dumpsys meminfo -s > "$evidence/meminfo-summary.txt" || true
device shell ps -A | grep -F org.example.geckoprobe > "$evidence/processes.txt" || true
for line in "engine=geckoview" "version=128.0.3" "status=pass" "manifest=pass" "requestsOk=true" "policyReady=true" "policyBlocked=true" "policyBlockedPaths=3" "unexpected=0" "requested=denied.m3u8,fake.m3u8,index.m3u8,manifest.mpd,probe.html,redirect.m3u8"; do
  grep -Fqx -- "$line" "$result" || { echo "Unexpected result: $line" >&2; cat "$result"; exit 1; }
done
grep -Eq "^elapsedMs=[0-9]+$" "$result"
grep -Eq "^userAgent=.*rv:128[.]0[)] Gecko/128[.]0 Firefox/128[.]0$" "$result"
! grep -Eq "^userAgent=.*(Chrome|AppleWebKit)/" "$result"
grep -Eq "1080 x 1920" "$evidence/screenshot-format.txt"
grep -Fq "policy=blocked-unlisted" "$evidence/window.xml"
grep -Fq "policy blocked path=/blocked.m3u8 via webRequest" "$evidence/logcat.txt"
grep -Fq "policy blocked path=/blocked-redirect.m3u8 via webRequest" "$evidence/logcat.txt"
grep -Fq "policy blocked path=/blocked.ws via webRequest" "$evidence/logcat.txt"
echo "PASS: bundled GeckoView 128.0.3 blocked direct, redirect and WebSocket targets not in its WebExtension allowlist"
