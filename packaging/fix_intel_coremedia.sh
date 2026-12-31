#!/bin/bash
# The Intel half of the PyObjC CoreMedia wheel looks for CoreMedia's functions in a Swift library
# that does not have them, and fails to load. Point it at the framework itself.
set -e
cd "$(python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')/CoreMedia"
for so in *.so; do
    otool -L "$so" | grep -q '@rpath/libswiftCoreMedia.dylib' || continue
    install_name_tool -change @rpath/libswiftCoreMedia.dylib \
        /System/Library/Frameworks/CoreMedia.framework/Versions/A/CoreMedia "$so"
    codesign -f -s - "$so"
    otool -L "$so"
done
python -c "import CoreMedia; CoreMedia.CMSampleBufferGetDataBuffer"
