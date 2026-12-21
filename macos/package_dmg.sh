#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
output_dir="${1:-${script_dir}/build}"
app_dir="${output_dir}/OpenStationMacOS.app"
if [[ ! -d "${app_dir}" ]]; then
  echo "Сначала соберите приложение: zsh macos/build.sh" >&2
  exit 1
fi

version=$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "${app_dir}/Contents/Info.plist")
dmg_path="${output_dir}/OpenStationMacOS-${version}-arm64.dmg"

hdiutil create -volname "OpenStation macOS" -srcfolder "${app_dir}" \
  -ov -format UDZO "${dmg_path}"
echo "Built ${dmg_path}"
