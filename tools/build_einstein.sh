#!/bin/bash
# Builds the Einstein that screenshots.py runs: the commit checked out in
# ../Einstein plus einstein-owner-name.patch, which lets the Newton's owner be
# "Newton User" instead of the person running it. Run again after updating
# Einstein. The build is in .einstein (not in git); ../Einstein is not changed.
set -e
TOOLS="$(cd "$(dirname "$0")" && pwd)"
SOURCE="${EINSTEIN_SOURCE:-$TOOLS/../../Einstein}"
BUILD="$TOOLS/../.einstein"
COMMIT="$(git -C "$SOURCE" rev-parse HEAD)"

[ -d "$BUILD/.git" ] || git clone --quiet --no-checkout "$SOURCE" "$BUILD"
SOURCE="$(cd "$SOURCE" && pwd)"
cd "$BUILD"
rm -f build/headless/Einstein   # never leave an older or unpatched one
git fetch --quiet "$SOURCE" HEAD
git checkout --quiet --force --detach "$COMMIT"
git apply "$TOOLS/einstein-owner-name.patch"
export CC=/usr/bin/clang CXX=/usr/bin/clang++
cmake --preset headless -G Ninja
cmake --build --preset headless
