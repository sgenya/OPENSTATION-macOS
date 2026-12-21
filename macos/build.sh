#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
output_dir="${1:-${script_dir}/build}"
app_dir="${output_dir}/OpenStationMacOS.app"

mkdir -p "${app_dir}/Contents/MacOS"
mkdir -p "${app_dir}/Contents/Resources/engine"
mkdir -p "${output_dir}/module-cache"

# Some CLT installations pair a newer Swift compiler with an older default SDK.
# Use the compatible 15.4 SDK on those installations when it is present.
sdk_args=()
older_sdk="/Library/Developer/CommandLineTools/SDKs/MacOSX15.4.sdk"
if [[ -d "${older_sdk}" ]]; then
  sdk_args=(-sdk "${older_sdk}")
fi

xcrun swiftc -O -parse-as-library -module-cache-path "${output_dir}/module-cache" "${sdk_args[@]}" \
  -framework Foundation -framework IOKit -framework SwiftUI \
  "${script_dir}/OpenStationMacOS/main.swift" \
  -o "${app_dir}/Contents/MacOS/OpenStationMacOS"

cp "${script_dir}/engine/bridge.py" "${app_dir}/Contents/Resources/engine/bridge.py"
cp "${script_dir}/../service_flash/flash_service.py" "${app_dir}/Contents/Resources/engine/flash_service.py"

cat > "${app_dir}/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleDevelopmentRegion</key><string>ru</string>
  <key>CFBundleExecutable</key><string>OpenStationMacOS</string>
  <key>CFBundleIdentifier</key><string>dev.openstation.macos</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>OpenStation macOS</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2.0</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

echo "Built ${app_dir}"
