#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
output_dir="${1:-${script_dir}/build}"
app_dir="${output_dir}/OpenStationMacOS.app"
python="${PYINSTALLER_PYTHON:-${script_dir}/.venv/bin/python}"

if [[ ! -x "${python}" ]] || ! "${python}" -c 'import PyInstaller' >/dev/null 2>&1; then
  echo "Установите зависимости сборки: python3 -m venv macos/.venv && macos/.venv/bin/pip install -r macos/requirements-build.txt" >&2
  exit 1
fi

rm -rf "${app_dir}"
mkdir -p "${app_dir}/Contents/MacOS"
mkdir -p "${app_dir}/Contents/Resources"
mkdir -p "${app_dir}/Contents/Frameworks"
mkdir -p "${output_dir}/module-cache"

PYINSTALLER_CONFIG_DIR="${output_dir}/python-cache" "${python}" -m PyInstaller \
  --noconfirm --clean --onedir --console --target-arch arm64 \
  --name OpenStationEngine \
  --distpath "${output_dir}/python-dist" \
  --workpath "${output_dir}/python-work" \
  --specpath "${output_dir}/python-spec" \
  --paths "${script_dir}/../service_flash" \
  --hidden-import flash_service \
  "${script_dir}/engine/bridge.py" >/dev/null
cp -R "${output_dir}/python-dist/OpenStationEngine" "${app_dir}/Contents/Resources/Engine"

# This CLT installation pairs Swift 6.3.3 with the macOS 26 SDK. The 26.5
# and 15.4 SDKs fail module compatibility checks with this compiler.
sdk_args=()
compatible_sdk="${MACOS_SDK:-/Library/Developer/CommandLineTools/SDKs/MacOSX26.sdk}"
if [[ -d "${compatible_sdk}" ]]; then
  sdk_args=(-sdk "${compatible_sdk}")
fi

xcrun swiftc -O -parse-as-library -module-cache-path "${output_dir}/module-cache" "${sdk_args[@]}" \
  -framework Foundation -framework CoreBluetooth -framework IOKit -framework SwiftUI \
  "${script_dir}/OpenStationMacOS/BLEWire.swift" \
  "${script_dir}/OpenStationMacOS/BLETransfer.swift" \
  "${script_dir}/OpenStationMacOS/BLESetupResponse.swift" \
  "${script_dir}/OpenStationMacOS/main.swift" \
  -o "${app_dir}/Contents/MacOS/OpenStationMacOS"

libusb_source="/opt/homebrew/opt/libusb/lib/libusb-1.0.dylib"
if [[ ! -f "${libusb_source}" ]]; then
  echo "Для сборки диагностики Identity установите нативную libusb: brew install libusb" >&2
  exit 1
fi
cp "${libusb_source}" "${app_dir}/Contents/Frameworks/libusb-1.0.dylib"
cp "${script_dir}/../service_flash/Drivers/LIBUSB-LICENSE.txt" "${app_dir}/Contents/Resources/LIBUSB-LICENSE.txt"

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
  <key>CFBundleShortVersionString</key><string>0.6.2</string>
  <key>CFBundleVersion</key><string>9</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSBluetoothAlwaysUsageDescription</key><string>Поиск станции по объявлениям Bluetooth без подключения и изменения устройства.</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

echo "Built ${app_dir}"
