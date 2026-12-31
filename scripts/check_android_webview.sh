#!/usr/bin/env bash
# Use a fresh hosted runner only. Never select an already connected Android device.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == Linux ]] || {
  echo "This check requires a disposable GitHub-hosted Linux runner." >&2; exit 2
}
src=apps/tvbox-lan-android/app/src/androidTest/standalone
production=apps/tvbox-lan-android/app/src/main
build=$(mktemp -d "$RUNNER_TEMP/webview-test.XXXXXXXX")
export ANDROID_AVD_HOME="$build/avd"
mkdir -p "$ANDROID_AVD_HOME" "$build/classes"
tools="$ANDROID_HOME/build-tools/35.0.0"
android="$ANDROID_HOME/platforms/android-35/android.jar"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image="system-images;android-30;google_apis;x86_64"
"$sdk/sdkmanager" --install "build-tools;35.0.0" "platforms;android-35" "emulator" "$image" > "$build/sdk.log" || { cat "$build/sdk.log"; exit 1; }

# Build only the standalone self-targeting instrumentation; no production APK or signing material.
mkdir -p "$build/assets/diagnostics"
cp "$production/assets/diagnostics/probe.html" "$build/assets/diagnostics/"
javac --release 8 -classpath "$android" -d "$build/classes" "$src/OfflineProbe.java" "$production/java/com/liwei9745/tvboxlan/OfflineMediaCheck.java" \
  "$production/java/com/liwei9745/tvboxlan/OfflineManifestProbe.java"
"$tools/aapt2" link -I "$android" --manifest "$src/AndroidManifest.xml" -A "$build/assets" -o "$build/raw.apk"
jar cf "$build/classes.jar" -C "$build/classes" .
"$tools/d8" --lib "$android" --min-api 24 --output "$build" "$build/classes.jar"
jar uf "$build/raw.apk" -C "$build" classes.dex
"$tools/zipalign" -f 4 "$build/raw.apk" "$build/aligned.apk"
keytool -genkeypair -alias fixture -keystore "$build/test.p12" -storepass android -keypass android -keyalg RSA -dname CN=Test -validity 2
"$tools/apksigner" sign --ks "$build/test.p12" --ks-pass pass:android --out "$build/test.apk" "$build/aligned.apk"
"$tools/apksigner" verify "$build/test.apk"
"$tools/aapt2" dump permissions "$build/test.apk" > "$build/permissions"
if grep -q "uses-permission" "$build/permissions"; then echo "Fixture must declare no permissions" >&2; exit 1; fi

adb="$ANDROID_HOME/platform-tools/adb"
serial=emulator-5554
if [[ -n $("$adb" devices | awk 'NR>1 && NF {print $1}') ]]; then
  echo "Refusing to use a runner with existing devices" >&2; exit 1
fi
echo no | "$sdk/avdmanager" create avd -n offline-fixture -k "$image" --device pixel_2
"$ANDROID_HOME/emulator/emulator" -avd offline-fixture -port 5554 -no-snapshot -no-window -no-audio -no-boot-anim -gpu swiftshader_indirect -accel on -no-metrics > "$build/emulator.log" 2>&1 &
emulator_pid=$!
cleanup() {
  kill "$emulator_pid" 2>/dev/null || true
  wait "$emulator_pid" 2>/dev/null || true
}
trap cleanup EXIT
device() { timeout 30 "$adb" -s "$serial" "$@"; }
for attempt in {1..120}; do
  kill -0 "$emulator_pid" 2>/dev/null || { tail -n 40 "$build/emulator.log"; exit 1; }
  if [[ $(device shell getprop sys.boot_completed 2>/dev/null | tr -d "\r") == 1 ]]; then break; fi
  sleep 2
done
[[ $(device shell getprop sys.boot_completed | tr -d "\r") == 1 ]]
[[ $(device shell getprop ro.kernel.qemu | tr -d "\r") == 1 ]]
[[ $(device shell getprop ro.build.version.sdk | tr -d "\r") == 30 ]]
device shell cmd connectivity airplane-mode enable
device shell svc wifi disable
device shell svc data disable
[[ $(device shell settings get global airplane_mode_on | tr -d "\r") == 1 ]]
device shell dumpsys webviewupdate | grep -F "Current WebView package"
device install -t "$build/test.apk"
report=$(device shell am instrument -w org.example.offlineprobe/.OfflineProbe | tr -d "\r")
printf "%s\n" "$report"
for line in "INSTRUMENTATION_RESULT: firstStatus=cancelled" "INSTRUMENTATION_RESULT: firstCallbacks=1" "INSTRUMENTATION_RESULT: page=true" "INSTRUMENTATION_RESULT: request=true" \
  "INSTRUMENTATION_RESULT: manifestSuite=1" "INSTRUMENTATION_RESULT: hls=true" "INSTRUMENTATION_RESULT: dash=true" \
  "INSTRUMENTATION_RESULT: rejectedFake=true" "INSTRUMENTATION_RESULT: denied=true" "INSTRUMENTATION_RESULT: playbackVerified=false" \
  "INSTRUMENTATION_RESULT: status=pass" "INSTRUMENTATION_CODE: -1"; do
  grep -Fqx -- "$line" <<< "$report" || exit 1
done
grep -Eq '^INSTRUMENTATION_RESULT: elapsedMs=[0-9]+$' <<< "$report" || exit 1
echo "PASS: isolated Android 11 WebView cancelled once, retried, checked WAV metadata, HLS, DASH, fake media and HTTP 403; no playback verdict"

# Opt-in only after all emulator identity and isolation checks have passed.
if [[ ${1:-} == --apps ]]; then
  kill -0 "$emulator_pid"
  python3 -B scripts/check_android_app.py
fi
