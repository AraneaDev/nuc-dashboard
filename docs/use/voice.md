# The voice

The dashboard can say aloud what it shows. It is off until you turn it on.

## Turn it on

You need a speaker on the machine the dashboard runs on.

1. Open Settings, **Assistant**, and tap **Voice**.
2. Choose a voice with the arrows and tap **Download**. Kokoro takes about 350 MB, and some more for the packages it needs.
3. Tap **Hear it**, and turn on **Speak aloud** when you like it.

From a terminal:

```bash
scripts/nucdash set voice.voice bm_george
scripts/nucdash voice install
scripts/nucdash voice test
scripts/nucdash set voice.enabled on
```

## What it says

| It says | When |
| --- | --- |
| The morning briefing | When it opens at the first touch. Closing it ends the voice too |
| A reminder | When it is due, also at night. With the screen locked it only says that there is one |
| A finished timer | When it ends |
| An urgent alert | When a service or container stops, the disk is nearly full or the processor runs hot. The same one at most once an hour |
| An answer in the chat | When you tap the speaker beside it. With **Read chat answers** it also reads the start of each new answer by itself |
| An appointment | Only with **Say appointments too**, as anyone in the room hears it |

Except for reminders it is silent during the hours of the dark screen, once nobody has touched the dashboard for a while. **Mute voice** in the shade keeps it silent until you tap it again.

Radio on the NUC gets softer while it speaks. Radio on a TV or another speaker doesn't.

A tap reads the whole answer, without code, tables and web addresses, and another tap stops it. On your phone the same button lets the machine at home speak, not the phone. By itself it only reads while the chat is open on the screen, and never when the assistant looked at your calendar, unless **Say appointments too** is on. Closing the chat or asking something new ends it.

The screen always shows the message first. The voice can come some seconds later on a slow machine.

## Choose what speaks

| Choice | What it is |
| --- | --- |
| **Kokoro** | Sounds best of the two on this machine, and needs about as long to make a sentence as to say it |
| **Piper** | Much faster, and plainer |
| **Another machine** | A speech server on your network, for any other model |

For a Piper voice of your own, put its `.onnx` file and the `.onnx.json` that belongs to it in `~/.nuc-dashboard/voice/piper`. It then stands among the others.

**Another machine** takes the address of a server that understands OpenAI's `/v1/audio/speech` and answers with a wav file. There are such servers for Chatterbox, for example. That server gets every sentence, so use one you trust.

## Take it off

Turn off **Speak aloud** and delete `~/.nuc-dashboard/voice`.
