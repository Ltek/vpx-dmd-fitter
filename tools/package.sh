#!/usr/bin/env bash
# Build the release ZIPs into release/ (git-ignored):
#   release/vpx-dmd-fitter-v<version>-win64-portable.zip   (the one the app's update check looks for)
#   release/vpx-dmd-fitter-latest.zip                      (the same file, for the README's download link)
# The portable ZIP carries the Python.org embeddable runtime.  ffmpeg is not in it (it is large): the app finds
# tools\ffmpeg.exe, PinUPSystem\Recordings\ffmpeg.exe or one on PATH.  Needs curl.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_EMBED_URL="https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
VERSION="$(python3 -c "import re;print(re.search(r'^VERSION = \"([^\"]+)\"', open('fitter_version.py').read(), re.M).group(1))")"
FILES=(vpx_dmd_fitter.py fitter_ui.py fitter_measure.py fitter_selfupdate.py fitter_version.py run_fitter.bat run_fitter_console.bat README.md CHANGELOG.md LICENSE)

for f in *.py; do
  case " ${FILES[*]} " in *" $f "*) ;; *) echo "$f is not in FILES: the ZIP would miss it" >&2; exit 1;; esac
done
for f in "${FILES[@]}"; do [ -f "$f" ] || { echo "missing $f" >&2; exit 1; }; done
python3 vpx_dmd_fitter.py --self-test >/dev/null
# the page itself: its script must start, fill in the settings and send a scan (a stand-in browser in node)
python3 -c "import re,fitter_ui as u;open('build-page.js','w').write(re.findall(r'<script>(.*?)</script>',u.PAGE,re.S)[0])"
node tools/page-test.mjs build-page.js; rm -f build-page.js

rm -rf build release
mkdir -p build release
PORT="vpxfitter"
mkdir -p "build/$PORT/python" "build/$PORT/tools"
cp "${FILES[@]}" "build/$PORT/"
curl -fsSL -o build/python-embed.zip "$PYTHON_EMBED_URL"
unzip -q build/python-embed.zip -d "build/$PORT/python"
# let the embedded Python import the sibling modules in the parent folder
for pth in build/"$PORT"/python/python*._pth; do printf '..\r\n' >> "$pth"; done
printf '%s\r\n' "Put ffmpeg.exe here if the app says it cannot find ffmpeg (or give --ffmpeg)." > "build/$PORT/tools/PUT_FFMPEG_HERE.txt"
(cd build && python3 -c "import shutil;shutil.make_archive('../release/vpx-dmd-fitter-v$VERSION-win64-portable','zip','.','$PORT')")
cp "release/vpx-dmd-fitter-v$VERSION-win64-portable.zip" release/vpx-dmd-fitter-latest.zip
echo "built release/vpx-dmd-fitter-v$VERSION-win64-portable.zip and release/vpx-dmd-fitter-latest.zip"
rm -rf build
