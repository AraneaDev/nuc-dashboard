#!/usr/bin/env python3
"""
Turns speech into text, for the dashboard (src/hearing.py). Its first argument is the folder with the model.

It runs beside the dashboard with Python packages of its own, and what the model takes in memory is gone when it stops. Each line
on standard input is a job in JSON: {} to be ready, or {"sound": …} with 16,000 samples of 16 bits a second, in base64. Each gets
one line back: {"text": …} or {"error": …}. Nothing is written down.
"""

import base64
import json
import os
import sys

RATE = 16000
THREADS = 6     # More makes it hotter, hardly faster


def load(folder: str):
    """The model, in memory."""
    import onnx_asr
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(THREADS, max(1, (os.cpu_count() or 2) // 2))
    return onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", folder, quantization="int8", sess_options=options, providers=["CPUExecutionProvider"])


def main():
    """Until standard input closes."""
    answers = os.fdopen(os.dup(1), 'w')
    os.dup2(2, 1)       # Libraries may print; that mustn't look like an answer
    model = None
    for line in sys.stdin:
        try:
            job = json.loads(line)
            model = model or load(sys.argv[1])
            answer = {}
            if job.get('sound'):
                import numpy
                sound = numpy.frombuffer(base64.b64decode(job['sound']), dtype='<i2').astype(numpy.float32) / 32768
                answer = {'text': str(model.recognize(sound, sample_rate=RATE))}
        except Exception as e:
            answer = {'error': f"{type(e).__name__}: {e}"}
        print(json.dumps(answer), file=answers, flush=True)


if __name__ == "__main__":
    main()
