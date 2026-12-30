# Live Interpreter

You speak your language. The people in your Teams, Zoom or Meet call hear theirs.

[Türkçe](README.tr.md)

<img src="docs/screenshot-en.png" width="420" alt="The app window: your speech and its translation above, the other side's speech in your language below">

It listens to your microphone, translates while you talk, and plays the translation into a virtual microphone. In the meeting you pick that microphone instead of your real one. The other side is optional: press **Translate them** and you read what they say in your language, or hear it if you tick **Read aloud**.

Translation is done by Google's `gemini-4-live-translate` model with your own API key. There is no server of ours in between. You can choose from 20 languages.

## What you need

- Windows 11, or Windows 10 build 20348 and later
- Python 3.11 or newer
- A Gemini API key. The free tier is enough: [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)
- A virtual audio cable. [VB-CABLE](https://vb-audio.com/Cable/) is free. If your ASUS board came with "Sonic Studio Virtual Mixer", the app uses that and you install nothing.

## Start

1. Download this repository and double-click `start.bat`. The first run installs what it needs.
2. Paste your Gemini key in Settings and press **Done**.
3. Press **Start**.
4. In your meeting app, choose the microphone the window names, for example `CABLE Output`.

Use headphones. With speakers, your microphone also picks up the other side.

If VB-CABLE became your default microphone when you installed it, set your own microphone back as the default in Windows sound settings.

## During the call

| Button | What they hear |
| --- | --- |
| Translate | Your words in their language |
| My own voice | You, untranslated |
| Mute me | Nothing |

In one measured run, the translated voice began 1.8 seconds after the speaker started and finished about 5 seconds after they stopped. Say a sentence, then leave a short pause. The model sometimes misses the very first word, so open with a greeting.

## Free tier

At the end of December 2026 the free tier of this model allowed 20,000 input tokens a minute, with no daily request limit. One direction uses about 7.5% of that, both use about 15%. The window shows your current share. Google can change these limits; [this page](https://aistudio.google.com/rate-limit) shows yours.

## Privacy

- Your audio goes to Google. While translation of the other side is on, theirs does too, along with any other sound your computer plays. On the free tier Google may use that data to improve its products, so do not use it for confidential calls. Tell the people you are talking to.
- The key is stored in Windows Credential Manager. The app saves no audio and no transcripts.

## Tested so far

Both directions were tested with recorded speech through the real model and the ASUS virtual microphone. VB-CABLE support is written but has not been tried on a real machine yet. An hour-long meeting has not been tried either. If something breaks, open an issue.

## Development

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pytest
.venv\Scripts\python -m pytest
```

The tests need no key and no sound card.

MIT licence. Not affiliated with Google, Microsoft, Zoom, ASUS or VB-Audio.
