"""Offline preflight. Pass a short, consented test recording to exercise both stages."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from dotenv import load_dotenv


def sample_memory(done, peak):
    """Report device-wide VRAM, including the desktop, without keeping a CUDA context."""
    while not done.is_set():
        try:
            reading = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=index,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=4,
                stderr=subprocess.DEVNULL,
            )
            for line in reading.splitlines():
                gpu, used, total = map(int, line.split(","))
                peak[gpu] = max(peak.get(gpu, (0, total)), (used, total))
        except (OSError, subprocess.SubprocessError, ValueError):
            return
        done.wait(0.5)


def run(stage, **kwargs):
    done = threading.Event()
    peak = {}
    monitor = threading.Thread(target=sample_memory, args=(done, peak))
    if shutil.which("nvidia-smi") and os.getenv("KATEB_DEVICE") != "cpu":
        monitor.start()
    start = time.monotonic()
    try:
        result = subprocess.run(
            [sys.executable, "inference.py", stage],
            input=json.dumps(kwargs).encode(),
            stdout=subprocess.PIPE,
            check=True,
        )
    finally:
        done.set()
        if monitor.is_alive():
            monitor.join()
        print(f"{stage} elapsed {time.monotonic() - start:.1f}s")
        for gpu, (used, total) in peak.items():
            print(f"GPU {gpu} sampled peak including other apps: {used} / {total} MiB")
    response = json.loads(result.stdout)
    if "error" in response:
        raise SystemExit(response["error"])
    return response["result"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="?")
    args = parser.parse_args()
    path = args.recording.resolve() if args.recording else None
    os.chdir(Path(__file__).resolve().parent)
    load_dotenv(".env")
    import inference

    files = inference.available()
    print("Target:", files["device"])
    print("Whisper:", inference.WHISPER, "loaded from disk only")
    print("Minutes:", inference.GGUF)
    missing = [k for k, v in files.items() if not v]
    if missing:
        raise SystemExit("Missing model files: " + ", ".join(missing))
    if not inference.CPU:
        import ctranslate2
        import llama_cpp

        if not ctranslate2.get_cuda_device_count():
            raise SystemExit("No CUDA device available to CTranslate2.")
        if "int8_float16" not in ctranslate2.get_supported_compute_types("cuda"):
            raise SystemExit("GPU does not support int8_float16.")
        if not llama_cpp.llama_supports_gpu_offload():
            raise SystemExit(
                "llama.cpp has no GPU backend. Check the Vulkan wheel and driver."
            )
    print("Basic checks passed. Supply a recording path for an inference test.")
    if path:
        lines = run("speech", path=str(path), speech="ar", terms=[], speakers=True)
        print(f"Transcribed {len(lines)} segments. Starting minutes.")
        report = run("minutes", lines=lines, language="ar", terms=[])
        print(f"Minutes generated. Found {len(report['actions'])} actions.")
        print("Test results were not written to the meeting database.")


if __name__ == "__main__":
    main()
