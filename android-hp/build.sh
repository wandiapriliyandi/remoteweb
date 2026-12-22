#!/usr/bin/env bash
# Bangun APK RemoteWebMonitor HP manual (pola aplikasi Wandi lain, tanpa Gradle).
set -euo pipefail
export JAVA_HOME=/home/hatch/tools/jdk-17.0.21.1+2
export PATH="$JAVA_HOME/bin:$PATH"
SDK=/home/hatch/android-sdk
BT=$SDK/build-tools/34.0.0
ANDROID_JAR=$SDK/platforms/android-34/android.jar
APP=/home/hatch/workspace/remoteweb/android-hp
WORK=/home/hatch/mbuild/remotewebhp1224
VERSION_NAME=1.2.24
VERSION_CODE=29
mkdir -p "$WORK/res" "$WORK/gen" "$WORK/classes" "$WORK/dex"

"$BT/aapt2" compile --dir "$APP/res" -o "$WORK/res/app.zip"
"$BT/aapt2" link -o "$WORK/unsigned.apk" \
  --manifest "$APP/AndroidManifest.xml" \
  --java "$WORK/gen" \
  -I "$ANDROID_JAR" \
  --min-sdk-version 24 --target-sdk-version 34 \
  --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" \
  -R "$WORK/res/app.zip"

find "$APP/src" -name '*.java' > "$WORK/sources.txt"
find "$WORK/gen" -name 'R.java' >> "$WORK/sources.txt"
"$JAVA_HOME/bin/javac" -nowarn -encoding UTF-8 -source 17 -target 17 \
  -cp "$ANDROID_JAR" -d "$WORK/classes" @"$WORK/sources.txt"

(cd "$WORK/classes" && "$JAVA_HOME/bin/jar" cf "$WORK/app-classes.jar" .)
rm -f "$WORK/dex/classes.dex"
"$BT/d8" --release --min-api 24 --output "$WORK/dex" "$WORK/app-classes.jar"

cp "$WORK/unsigned.apk" "$WORK/work.apk"
python3 - "$WORK/work.apk" "$WORK/dex/classes.dex" << 'EOF'
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1], 'a', zipfile.ZIP_DEFLATED)
z.write(sys.argv[2], 'classes.dex', compress_type=zipfile.ZIP_DEFLATED)
z.close()
EOF
"$BT/zipalign" -f -p 4 "$WORK/work.apk" "$WORK/aligned.apk"
"$BT/apksigner" sign --ks /home/hatch/mbuild/debug.keystore \
  --ks-pass pass:android --key-pass pass:android \
  --out "$APP/RemoteWebMonitorHP-v$VERSION_NAME.apk" "$WORK/aligned.apk"
"$BT/apksigner" verify --print-certs "$APP/RemoteWebMonitorHP-v$VERSION_NAME.apk"
"$BT/aapt2" dump badging "$APP/RemoteWebMonitorHP-v$VERSION_NAME.apk" | sed -n "1,5p"
ls -la "$APP/RemoteWebMonitorHP-v$VERSION_NAME.apk"
