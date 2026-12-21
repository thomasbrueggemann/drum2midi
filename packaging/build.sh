#!/bin/sh
# Builds the installer for the system it runs on, with Python, the engine and
# ffmpeg inside: a .dmg on macOS, a setup .exe on Windows (run it in Git Bash).
# The result is in build/installers. Takes a few minutes.
set -e
cd "$(dirname "$0")/.."
version=$(cat version.txt)
uv sync --locked --extra dev
uv run --no-sync pyinstaller -y --log-level ERROR --name drum2midi-sidecar --onedir \
  --distpath build/dist --workpath build/work --specpath build \
  --paths "$PWD" --hidden-import drum2midi.sidecar --collect-submodules drum2midi \
  --add-data "../drum2midi/notemap.yaml:drum2midi" --collect-data imageio_ffmpeg \
  --collect-all madmom --collect-all adtof_pytorch --collect-all demucs --collect-data librosa \
  packaging/sidecar.py
rm -rf build/installers
mkdir -p build/installers
cd app
npm ci

if [ "$(uname)" != Darwin ]; then
  npm run tauri build -- --config src-tauri/installer.windows.json
  cp src-tauri/target/release/bundle/nsis/*-setup.exe \
    "../build/installers/Drum-to-MIDI_${version}_windows-x64-setup.exe"
  exit
fi

npm run tauri build
app="src-tauri/target/release/bundle/macos/Drum to MIDI.app"
rm -rf "$app/Contents/Resources/engine"
mkdir -p "$app/Contents/Resources"
# Copied by hand because Tauri would turn the engine's symlinks into second copies.
cp -R ../build/dist/drum2midi-sidecar "$app/Contents/Resources/engine"
codesign --force --deep --sign - "$app"
rm -rf ../build/dmg
mkdir ../build/dmg
cp -R "$app" ../build/dmg/
ln -s /Applications ../build/dmg/Applications
hdiutil create -quiet -volname "Drum to MIDI" -srcfolder ../build/dmg -format ULFO \
  "../build/installers/Drum-to-MIDI_${version}_macos-arm64.dmg"
rm -rf ../build/dmg
