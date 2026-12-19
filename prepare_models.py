"""Explicit online installation step. Kateb never imports this module."""

import hashlib
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from huggingface_hub import hf_hub_download, snapshot_download

DEST = Path(__file__).resolve().parent / "models"
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"


def fetch(url, digest, output):
    with (
        urllib.request.urlopen(BASE + url, timeout=120) as response,
        output.open("wb") as f,
    ):
        shutil.copyfileobj(response, f)
    verify(output, digest)


def verify(output, digest):
    with output.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {output.name}")


def speakers():
    with tempfile.TemporaryDirectory(dir=DEST) as tmp:
        archive = Path(tmp) / "seg.tar.bz2"
        fetch(
            "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
            "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488",
            archive,
        )
        with tarfile.open(archive) as tar:
            for file, out in [
                ("model.onnx", "segmentation.onnx"),
                ("LICENSE", "segmentation.LICENSE"),
            ]:
                source = tar.extractfile(
                    "sherpa-onnx-pyannote-segmentation-3-0/" + file
                )
                (Path(tmp) / out).write_bytes(source.read())
                (Path(tmp) / out).replace(DEST / out)
        embedding = Path(tmp) / "embedding.onnx"
        fetch(
            "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
            "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b",
            embedding,
        )
        embedding.replace(DEST / embedding.name)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    snapshot_download(
        "Systran/faster-whisper-large-v3",
        revision="edaa852ec7e145841d8ffdb056a99866b5f0a478",
        allow_patterns=["*.json", "model.bin"],
        local_dir=DEST / "whisper",
    )
    hf_hub_download(
        "Qwen/Qwen3-8B-GGUF",
        filename="Qwen3-8B-Q4_K_M.gguf",
        revision="7c41481f57cb95916b40956ab2f0b139b296d974",
        local_dir=DEST,
    )
    verify(
        DEST / "whisper" / "model.bin",
        "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1",
    )
    verify(
        DEST / "Qwen3-8B-Q4_K_M.gguf",
        "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785",
    )
    speakers()
    print("Offline model files installed.")
