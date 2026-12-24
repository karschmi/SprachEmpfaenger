# The idea

Press a key, speak, and the text appears in the window you were already typing in. No web
page, no account, no upload, no subscription.

## The three decisions everything follows from

**Local.** faster-whisper runs on the machine, so the audio never leaves it and the app
works without reception. The price is one model download and a second or two of CPU per
utterance.

**Invisible until called.** No main window. A tray icon shows the state in colour - green
ready, red recording, orange working, black something is wrong - readable at 16 px
without hovering. Left click opens the settings, right click quits.

**One key, pressed twice.** `Strg + <` starts the recording and ends it. Not
hold-to-talk: holding a key through a long sentence is tiring and fights with whatever
the application below does with it.

## Who it is for

One non-technical German-speaking user on a Windows laptop, who double-clicks a single
`.exe` and dictates a minute later. Hence no UAC prompt, a German interface over English
code, and a plain sentence under every setting.

## What it deliberately does not do

- No voice commands and no punctuation by keyword. It transcribes.
- No language auto-detect: it costs an extra pass over the audio every time.
- No background update check, no self-installing update.
- No cloud fallback when the model is slow. Slow is a model choice.
