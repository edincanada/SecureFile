#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export IPHONEOS_DEPLOYMENT_TARGET="${IPHONEOS_DEPLOYMENT_TARGET:-13.0}"
for target in aarch64-apple-ios aarch64-apple-ios-sim x86_64-apple-ios; do
  cargo build --release --target "$target"
done
mkdir -p dist/ios/sim dist/ios/headers
cp include/securefile.h dist/ios/headers/
printf 'module SecureFileC { header "securefile.h" export * }\n' > dist/ios/headers/module.modulemap
lipo -create target/aarch64-apple-ios-sim/release/libsecurefile.a target/x86_64-apple-ios/release/libsecurefile.a -output dist/ios/sim/libsecurefile.a
rm -rf dist/ios/SecureFile.xcframework
xcodebuild -create-xcframework \
  -library target/aarch64-apple-ios/release/libsecurefile.a -headers dist/ios/headers \
  -library dist/ios/sim/libsecurefile.a -headers dist/ios/headers \
  -output dist/ios/SecureFile.xcframework
