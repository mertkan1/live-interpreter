import sys

if sys.argv[1:] == ["--check"]:  # the build runs this to prove that nothing was left out of the bundle
    from google import genai
    from google.genai import types  # noqa: F401

    from live_interpreter import mac

    import AVFoundation, Quartz, ScreenCaptureKit  # noqa: E401, F401
    mac._make_output(None, None)
    genai.Client(api_key="none")
    print("bundle complete, cable:", mac.find_cable())
    raise SystemExit

from live_interpreter.window import main

raise SystemExit(main())
