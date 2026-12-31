#!/usr/bin/env python3
"""
Turns text into sound, for the voice of the dashboard (src/voice.py).

It runs beside the dashboard with Python packages of its own, so nobody needs those without a voice, and what a model
takes in memory is gone when it stops. Each line on standard input is a job in JSON: engine, model, voices (a file, for
Kokoro), voice, text and to, the file to write. Each gets one line back: {} when it worked, or {"error": …}.
"""

import json
import os
import sys
import wave

SILENCE_S = 0.35        # Before the first word: an amplifier that slept misses the start


def kokoro(job: dict, loaded: dict):
    """One file with the model, one with all its voices."""
    from kokoro_onnx import Kokoro
    if job['model'] not in loaded:
        loaded.clear()
        loaded[job['model']] = Kokoro(job['model'], job['voices'])
    return loaded[job['model']].create(job['text'], voice=job['voice'], lang="en-gb" if job['voice'].startswith("b") else "en-us")


def piper(job: dict, loaded: dict):
    """A file for each voice, with its settings beside it."""
    import numpy
    from piper import PiperVoice
    if job['model'] not in loaded:
        loaded.clear()
        loaded[job['model']] = PiperVoice.load(job['model'])
    parts = list(loaded[job['model']].synthesize(job['text']))
    return numpy.concatenate([p.audio_float_array for p in parts]), parts[0].sample_rate


def write(path: str, sound, rate: int):
    """A wav file, at the same loudness whatever the voice. It appears only when it is whole."""
    import numpy
    sound = numpy.asarray(sound, dtype=numpy.float32).squeeze()
    peak = float(numpy.abs(sound).max()) or 1.0
    sound = numpy.concatenate([numpy.zeros(int(rate * SILENCE_S), dtype=numpy.float32), sound * (0.89 / peak)])
    with wave.open(path + ".part", 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((sound * 32767).astype('<i2').tobytes())
    os.replace(path + ".part", path)


def main():
    """Until standard input closes."""
    os.umask(0o077)
    os.nice(10)         # The screen goes first
    answers = os.fdopen(os.dup(1), 'w')
    os.dup2(2, 1)       # Libraries may print; that mustn't look like an answer
    loaded = {}
    for line in sys.stdin:
        try:
            job = json.loads(line)
            write(job['to'], *{'kokoro': kokoro, 'piper': piper}[job['engine']](job, loaded))
            answer = {}
        except Exception as e:
            answer = {'error': f"{type(e).__name__}: {e}"}
        print(json.dumps(answer), file=answers, flush=True)


if __name__ == "__main__":
    main()
