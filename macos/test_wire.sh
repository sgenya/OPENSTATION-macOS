#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
output_dir="${script_dir}/build/wire-tests"
mkdir -p "${output_dir}"
mkdir -p "${output_dir}/module-cache"
sdk_args=()
compatible_sdk="${MACOS_SDK:-/Library/Developer/CommandLineTools/SDKs/MacOSX26.sdk}"
if [[ -d "${compatible_sdk}" ]]; then sdk_args=(-sdk "${compatible_sdk}"); fi
xcrun swiftc "${sdk_args[@]}" -module-cache-path "${output_dir}/module-cache" -framework CoreBluetooth \
  "${script_dir}/OpenStationMacOS/BLEWire.swift" \
  "${script_dir}/OpenStationMacOS/BLETransfer.swift" \
  "${script_dir}/OpenStationMacOS/BLESetupResponse.swift" \
  "${script_dir}/tests/BLEWireTests.swift" \
  -o "${output_dir}/BLEWireTests"
"${output_dir}/BLEWireTests"
