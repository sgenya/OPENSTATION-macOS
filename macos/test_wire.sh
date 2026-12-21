#!/bin/zsh
set -euo pipefail

script_dir="${0:A:h}"
output_dir="${script_dir}/build/wire-tests"
mkdir -p "${output_dir}"
mkdir -p "${output_dir}/module-cache"
sdk_args=()
older_sdk="/Library/Developer/CommandLineTools/SDKs/MacOSX15.4.sdk"
if [[ -d "${older_sdk}" ]]; then sdk_args=(-sdk "${older_sdk}"); fi
xcrun swiftc "${sdk_args[@]}" -module-cache-path "${output_dir}/module-cache" \
  "${script_dir}/OpenStationMacOS/BLEWire.swift" \
  "${script_dir}/tests/BLEWireTests.swift" \
  -o "${output_dir}/BLEWireTests"
"${output_dir}/BLEWireTests"
