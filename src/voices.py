"""
The voices to choose from, and fetching what they need.

Everything lands in ~/.nuc-dashboard/voice, with Python packages of its own beside it: a dashboard without a voice needs
none of it. What is fetched has to be exactly the file that was tried out, or it isn't used.
"""

import hashlib
import logging
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

import requests

from files import kept

logger = logging.getLogger(__name__)

FOLDER = kept("voice")
ENGINES = {'kokoro': "Kokoro", 'piper': "Piper", 'server': "Another machine"}
PACKAGES = {'kokoro': "kokoro-onnx==0.7.0", 'piper': "piper-tts==1.9.3"}
KOKORO_FILES = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
PIPER_FILES = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/"
PIP_WAIT_S = 900
KOKORO = {name: f"{name[3:].capitalize()}, {'British' if name[0] == 'b' else 'American'}" for name in (
    'bm_george', 'bm_daniel', 'bm_fable', 'bm_lewis', 'bf_alice', 'bf_emma', 'bf_isabella', 'bf_lily',
    'am_adam', 'am_echo', 'am_eric', 'am_fenrir', 'am_liam', 'am_michael', 'am_onyx', 'am_puck',
    'af_alloy', 'af_aoede', 'af_bella', 'af_heart', 'af_jessica', 'af_kore', 'af_nicole', 'af_nova', 'af_river', 'af_sarah', 'af_sky')}
KOKORO_SUMS = {
    'kokoro-v1.0.onnx': "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    'voices-v1.0.bin': "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
# Name of the file: what people see, where it is, and the sums of the model and its settings
PIPER = {
    "en_GB-alan-medium": ("Alan, British", "en_GB/alan/medium",
        "149984ff0aedb53d9d5a0051f5ce5d0532bca5237d7a8f16ec624d4d98904dd1",
        "7031e69a78c5341023de991664157704abc5c2e1e8068cdf0e91c7338fcfe685"),
    "en_GB-northern_english_male-medium": ("Northern English", "en_GB/northern_english_male/medium",
        "41199d55776c142c151e018cf77bea80ca5f01b7b834f81cd781df5b751bf2fb",
        "0159d481609238e47e31114496d004b86d7b49d1f95a81adfb6e5ff758d99013"),
    "en_GB-cori-high": ("Cori, British", "en_GB/cori/high",
        "470b4dd634c98f8a4850d7626ffc3dfc90774628eeef6605a6dd8f88f30a5903",
        "9e7fb5b5671612c22f3c81cbe46c1ae87b031a4632bcb509e499dad6f1e2adec"),
    "en_US-joe-medium": ("Joe, American", "en_US/joe/medium",
        "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2",
        "9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56"),
    "en_US-ryan-high": ("Ryan, American", "en_US/ryan/high",
        "b3990d7606e183ec8dbfba70a4607074f162de1a0c412e0180d1ff60bb154eca",
        "c6d3b98f08315cb4bebf0d49d50fc4ff491b503c64b940cd3d5ca28543b48011"),
}


@dataclass(frozen=True)
class Chosen:
    """A voice as the settings have it, brought back to one that exists."""

    engine: str
    voice: str
    server: str = ""

    @property
    def name(self) -> str:
        """For people."""
        return {**KOKORO, **{k: v[0] for k, v in PIPER.items()}}.get(self.voice, self.voice)


def end(process: subprocess.Popen | None):
    """Stop a program that waits for work, when it still runs."""
    if process and process.poll() is None:
        process.kill()
        process.wait(5)


def own_voices(folder: str) -> list[str]:
    """Piper voices someone put in the folder: a model with its settings beside it."""
    try:
        there = set(os.listdir(os.path.join(folder, 'piper')))
    except OSError:
        return []
    return sorted(f[:-5] for f in there if f.endswith(".onnx") and f + ".json" in there and f[:-5] not in PIPER)


def choices(engine: str, folder: str) -> list[str]:
    """The voices of this engine, by id. None for a server: that has names of its own."""
    return {'kokoro': list(KOKORO), 'piper': [*PIPER, *own_voices(folder)]}.get(engine, [])


def chosen(engine: str, voice: str, server: str, folder: str) -> Chosen:
    """Anything unknown becomes the first of its engine."""
    if engine == 'server':
        return Chosen(engine, voice, server.strip().rstrip("/"))
    there = choices(engine, folder)
    return Chosen(engine, voice if voice in there else there[0])


def _files(one: Chosen, folder: str) -> list[tuple[str, str, str]]:
    """What it needs: path, address and sum."""
    if one.engine == 'kokoro':
        return [(os.path.join(folder, 'kokoro', name), KOKORO_FILES + name, told) for name, told in KOKORO_SUMS.items()]
    path = os.path.join(folder, 'piper', f"{one.voice}.onnx")
    if one.voice not in PIPER:
        return [(path, "", ""), (path + ".json", "", "")]
    _name, where, model, settings = PIPER[one.voice]
    return [(path, f"{PIPER_FILES}{where}/{one.voice}.onnx", model), (path + ".json", f"{PIPER_FILES}{where}/{one.voice}.onnx.json", settings)]


def python_of(folder: str) -> str:
    """The Python with the packages for voices."""
    return os.path.join(folder, 'env', 'bin', 'python')


def _marker(engine: str, folder: str) -> str:
    return os.path.join(folder, 'env', f".{PACKAGES[engine]}")


def ready(one: Chosen, folder: str) -> bool:
    """Whether it can speak now, as far as this machine goes."""
    if one.engine == 'server':
        return one.server.startswith(("http://", "https://"))
    return os.path.exists(_marker(one.engine, folder)) and all(os.path.exists(path) for path, _, _ in _files(one, folder))


def job(one: Chosen, folder: str) -> dict:
    """What scripts/speak.py wants to know about it."""
    paths = [path for path, _, _ in _files(one, folder)]
    return {'engine': one.engine, 'model': paths[0], 'voices': paths[1], 'voice': one.voice}


def fetch(path: str, url: str, told: str, get=requests.get):
    """Download a file, and keep it only when it is the one we know."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part, found = path + ".part", hashlib.sha256()
    try:
        with get(url, stream=True, timeout=30) as answer, open(part, 'wb') as f:
            answer.raise_for_status()
            for piece in answer.iter_content(1 << 20):
                found.update(piece)
                f.write(piece)
        if found.hexdigest() != told:
            raise ValueError(f"{os.path.basename(path)} isn't the file it should be")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def add_packages(folder: str, package: str, marker: str, run=subprocess.run):
    """A Python environment in this folder, with this in it. The marker says that it worked."""
    quiet = {'check': True, 'capture_output': True, 'timeout': PIP_WAIT_S}
    if not os.path.exists(python_of(folder)):
        run([sys.executable, '-m', 'venv', os.path.join(folder, 'env')], **quiet)
    run([python_of(folder), '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', *package.split()], **quiet)
    with open(marker, 'w'):
        pass


def install(one: Chosen, folder: str, say: Callable[[str], None] = lambda _: None, run=subprocess.run, get=requests.get):
    """Fetch what this voice still misses. Takes minutes the first time; raises when it can't."""
    if one.engine == 'server':
        return
    os.makedirs(folder, mode=0o700, exist_ok=True)
    if not os.path.exists(_marker(one.engine, folder)):
        say("Installing the packages…")
        add_packages(folder, PACKAGES[one.engine], _marker(one.engine, folder), run)
    for path, url, told in _files(one, folder):
        if url and not os.path.exists(path):
            say("Downloading the voice…")
            fetch(path, url, told, get)
    logger.info(f"The voice {one.name} is ready")
