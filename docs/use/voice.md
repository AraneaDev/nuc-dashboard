# The voice

The dashboard can say aloud what it shows. It is off until you turn it on.

## Turn it on

You need a speaker on the machine the dashboard runs on.

1. Open Settings, **Assistant**, and tap **Voice**.
2. Choose a voice with the arrows and tap **Download**. Kokoro takes about 350 MB, and some more for the packages it needs.
3. Tap **Hear it**, and turn on **Speak aloud** when you like it.

Give it a name if you like, at **Its name**. It then introduces itself with that now and then.

From a terminal:

```bash
scripts/nucdash set voice.voice bm_george
scripts/nucdash set voice.name Ada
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
| Updates | When they are installed, or didn't install |
| Coming and going | Before the dashboard or the machine stops or restarts, which waits until it has finished, and once the dashboard is done starting. Not at night, and at most once in ten minutes |
| A short answer | When you ask for something on your phone: a restart, a timer, a reminder, a note, a speed test, or something to show. Not for the volume or turning pages, and at most one in 20 seconds |
| How it ended | When something you asked for took longer than 20 seconds, or didn't work |
| Good night | When you tap **Dark now** in the evening |
| An appointment | Only with **Say appointments too**, as anyone in the room hears it |

Except for reminders it is silent during the hours of the dark screen, once nobody has touched the dashboard for a while. **Mute voice** in the shade keeps it silent until you tap it again.

Radio on the NUC gets softer while it speaks. Radio on a TV or another speaker doesn't.

What it says in the same words each time is made ahead, once, and kept: the lines above, a line for each container and service that can stop, and reminders that repeat. That takes some minutes after you turn it on or choose another voice; the Voice sheet counts down. Such a line then comes at once. Most have a few variants, so you don't hear the same words twice in a row.

The screen always shows the message first. Anything new can come some seconds later on a slow machine.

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
