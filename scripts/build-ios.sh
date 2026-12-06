#!/usr/bin/env bash
# Copyright 2026 Ed Arvelaez
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

set -euo pipefail
cd "$(dirname "$0")/.."
export IPHONEOS_DEPLOYMENT_TARGET="${IPHONEOS_DEPLOYMENT_TARGET:-13.0}"
target_dir="${CARGO_TARGET_DIR:-target}"
for target in aarch64-apple-ios aarch64-apple-ios-sim x86_64-apple-ios; do
  cargo build --release --target "$target" "$@"
done
mkdir -p dist/ios/sim dist/ios/headers
cp include/securefile.h dist/ios/headers/
printf 'module SecureFileC { header "securefile.h" export * }\n' > dist/ios/headers/module.modulemap
lipo -create "$target_dir/aarch64-apple-ios-sim/release/libsecurefile.a" "$target_dir/x86_64-apple-ios/release/libsecurefile.a" -output dist/ios/sim/libsecurefile.a
rm -rf dist/ios/SecureFile.xcframework
xcodebuild -create-xcframework \
  -library "$target_dir/aarch64-apple-ios/release/libsecurefile.a" -headers dist/ios/headers \
  -library dist/ios/sim/libsecurefile.a -headers dist/ios/headers \
  -output dist/ios/SecureFile.xcframework
