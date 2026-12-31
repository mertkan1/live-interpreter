# pyinstaller packaging/mac.spec
import os

a = Analysis(["app.py"], pathex=[os.path.dirname(SPECPATH)], hiddenimports=["keyring.backends.macOS"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Live Interpreter", console=False)
app = BUNDLE(
    COLLECT(exe, a.binaries, a.datas, name="Live Interpreter"),
    name="Live Interpreter.app",
    bundle_identifier="io.github.mertkan1.live-interpreter",
    version=os.environ.get("APP_VERSION", "0.0.0"),
    info_plist={
        "LSMinimumSystemVersion": "13.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Your speech is translated for the people in your meeting.",
        "CFBundleLocalizations": ["en", "tr"],
    },
)
