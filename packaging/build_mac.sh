#!/usr/bin/env bash
# Build Chaucer for macOS: dist/Chaucer.app and dist/Chaucer.dmg
set -e
cd "$(dirname "$0")/.."
[ -d .venv-build ] || python3 -m venv .venv-build
source .venv-build/bin/activate
pip install --upgrade pip
pip install -r requirements.txt pyinstaller
python packaging/fetch_deno.py
pyinstaller packaging/chaucer.spec --noconfirm --distpath dist --workpath build/pyi
rm -f dist/Chaucer.dmg
hdiutil create -volname Chaucer -srcfolder dist/Chaucer.app -ov -format UDZO dist/Chaucer.dmg
echo "Done: dist/Chaucer.app and dist/Chaucer.dmg"
