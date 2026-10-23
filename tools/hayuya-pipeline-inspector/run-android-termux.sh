#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

PORT="${HAYUYA_CDP_PORT:-9222}"
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

echo
echo "HAYUYA PIPELINE INSPECTOR — ANDROID / TERMUX"
echo "============================================"
echo
echo "This launcher uses Android Wireless debugging + ADB to expose"
echo "the Chrome DevTools socket locally to the inspector."
echo

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing: $1"
    return 1
  fi
}

if ! need node || ! need npm || ! need adb; then
  echo
  echo "Install prerequisites in Termux:"
  echo "  pkg update"
  echo "  pkg install nodejs android-tools"
  echo
  exit 1
fi

NODE_MAJOR="$(node -p 'Number(process.versions.node.split(".")[0])')"
if [ "$NODE_MAJOR" -lt 20 ]; then
  echo "Node.js 20+ is required. Current: $(node -v)"
  exit 1
fi

if [ ! -d node_modules ]; then
  echo "Installing inspector dependencies..."
  npm install
fi

echo
echo "Checking ADB connection..."
CONNECTED="$(adb devices | awk 'NR>1 && $2=="device" {print $1; exit}')"

if [ -z "${CONNECTED:-}" ]; then
  echo
  echo "No active ADB transport yet."
  echo "For phone-to-itself debugging, prefer loopback:"
  echo "  adb connect 127.0.0.1:DEBUG_PORT"
  echo
  echo "To discover the current TLS connect port, try:"
  echo "  adb mdns services"
  echo
  echo "No authorized Android debug connection is active."
  echo
  echo "On this phone:"
  echo "  Settings -> Developer options -> Wireless debugging -> ON"
  echo
  echo "If this is the first time, choose 'Pair device with pairing code'."
  echo "In Termux run:"
  echo "  adb pair PHONE_IP:PAIRING_PORT"
  echo "and enter the pairing code shown by Android."
  echo
  echo "Then connect with the IP:PORT shown on the main Wireless debugging screen:"
  echo "  adb connect PHONE_IP:DEBUG_PORT"
  echo
  echo "Run this launcher again after 'adb devices' shows the phone as 'device'."
  exit 2
fi

echo "ADB device: $CONNECTED"

echo
echo "Discovering Chrome DevTools socket..."
SOCKET_LINE="$(adb shell 'cat /proc/net/unix 2>/dev/null | grep -E "@.*(chrome|webview).*devtools_remote" | head -n 1' | tr -d '\r' || true)"

if [ -z "${SOCKET_LINE:-}" ]; then
  echo
  echo "No Chrome DevTools socket found."
  echo "Open Chrome and load https://studio.tripo3d.ai/es first,"
  echo "then return to Termux and run this launcher again."
  exit 3
fi

SOCKET="$(printf '%s\n' "$SOCKET_LINE" | sed -n 's/.*@\([^[:space:]]*devtools_remote[^[:space:]]*\).*/\1/p')"

if [ -z "${SOCKET:-}" ]; then
  echo "Could not parse DevTools socket from:"
  echo "$SOCKET_LINE"
  exit 4
fi

echo "DevTools socket: $SOCKET"

adb forward --remove "tcp:$PORT" >/dev/null 2>&1 || true
adb forward "tcp:$PORT" "localabstract:$SOCKET" >/dev/null

echo
echo "Checking CDP endpoint on 127.0.0.1:$PORT ..."
if command -v curl >/dev/null 2>&1; then
  if ! curl -fsS --max-time 3 "http://127.0.0.1:$PORT/json/version" >/dev/null; then
    echo "CDP endpoint did not answer."
    exit 5
  fi
fi

echo
echo "READY."
echo "1) Keep Tripo open in Chrome."
echo "2) Return to Chrome and prepare the model."
echo "3) Come back here and press ENTER to arm the recorder."
echo "4) Return to Chrome and press Generate."
echo "5) After the 3D preview finishes, return here and type: stop"
echo
read -r -p "Press ENTER when Tripo is ready: " _

npm start -- --host 127.0.0.1 --port "$PORT"

echo
echo "Capture finished."
echo "Generate the report with:"
echo "  npm run report -- captures/tripo-<timestamp>.jsonl"
echo
