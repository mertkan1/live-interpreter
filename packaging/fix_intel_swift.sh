#!/bin/bash
# The Intel half of some PyObjC wheels looks for Apple's Swift libraries in no particular folder
# and fails to load. Point it at the folder macOS keeps them in.
set -e
cd "$(python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')"
find AVFoundation CoreMedia ScreenCaptureKit Quartz -name '*.so' | while read -r so; do
    libs=$(otool -L "$so" | grep -o '@rpath/libswift[A-Za-z_]*\.dylib' | sort -u || true)
    for lib in $libs; do
        install_name_tool -change "$lib" "/usr/lib/swift/${lib#@rpath/}" "$so"
    done
    [ -z "$libs" ] || { codesign -f -s - "$so"; echo "fixed $so"; }
done
