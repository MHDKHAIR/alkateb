"""Each stage runs in a fresh process. Only the installer may download models."""

import json
import os
import sys
from pathlib import Path

os.environ.update(
    HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1"
)
WHISPER = Path(os.getenv("KATEB_WHISPER", "models/whisper"))
GGUF = Path(os.getenv("KATEB_GGUF", "models/Qwen3-8B-Q4_K_M.gguf"))
SEGMENTATION = Path("models/segmentation.onnx")
EMBEDDING = Path("models/embedding.onnx")
CPU = os.getenv("KATEB_DEVICE", "cuda") == "cpu"
RATE = 16000
MAX_SECONDS = 3 * 3600


def available():
    return {
        "whisper": all(
            (WHISPER / name).is_file()
            for name in ["model.bin", "tokenizer.json", "config.json"]
        ),
        "minutes": GGUF.is_file(),
        "speakers": SEGMENTATION.is_file() and EMBEDDING.is_file(),
        "device": "CPU" if CPU else "RTX",
    }


class AudioError(Exception):
    pass


def decode(path):
    """Accept self-contained audio only. Prevent playlists or external URL access."""
    import io

    import av
    import numpy as np

    out = io.BytesIO()

    def write(frames):
        for frame in frames:
            if out.tell() + frame.samples * 2 > MAX_SECONDS * RATE * 2:
                raise AudioError("duration")
            out.write(frame.to_ndarray().tobytes())

    try:
        with (
            open(path, "rb") as file,
            av.open(
                file,
                options={
                    "protocol_whitelist": "pipe",
                    "format_whitelist": "mp3,wav,flac,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
                },
            ) as container,
        ):
            if not container.streams.audio:
                raise AudioError("audio")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                frame.pts = None
                write(resampler.resample(frame))
            write(resampler.resample(None))
    except (av.error.FFmpegError, ValueError, IndexError) as exc:
        raise AudioError("audio") from exc
    if not out.tell():
        raise AudioError("audio")
    return np.frombuffer(out.getbuffer(), dtype=np.int16).astype(np.float32) / 32768


def diarize(samples):
    import sherpa_onnx as so

    config = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(SEGMENTATION)
            )
        ),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(EMBEDDING)),
        clustering=so.FastClusteringConfig(num_clusters=-1, threshold=0.5),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    if not config.validate():
        raise ValueError("Invalid speaker models")
    engine = so.OfflineSpeakerDiarization(config)
    return engine.process(samples).sort_by_start_time()


def assign(lines, turns):
    # Maximize actual overlap. Keep unknowns anonymous and number by first appearance.
    cursor = 0
    names = {}
    for line in lines:
        while cursor < len(turns) and turns[cursor].end <= line["time"]:
            cursor += 1
        best = 0
        for i in range(cursor, len(turns)):
            turn = turns[i]
            if turn.start >= line["end"]:
                break
            overlap = min(turn.end, line["end"]) - max(turn.start, line["time"])
            if overlap > best:
                best = overlap
                line["speaker"] = names.setdefault(turn.speaker, f"#{len(names) + 1}")
        del line["end"]
    return lines


def windows(samples):
    """Bound feature extraction memory. Split near ten minutes at a quiet 200 ms."""
    import numpy as np

    start = 0
    while len(samples) - start > 601 * RATE:
        stop = start + 600 * RATE
        region = samples[stop - 10 * RATE : stop].reshape(50, -1)
        quiet = int(np.argmin(np.mean(region**2, axis=1)))
        end = stop - 10 * RATE + quiet * (RATE // 5) + RATE // 10
        yield start / RATE, samples[start:end]
        start = end
    yield start / RATE, samples[start:]


def transcribe(path, speech, terms, speakers):
    import onnxruntime

    onnxruntime.disable_telemetry_events()
    from faster_whisper import WhisperModel

    if not available()["whisper"]:
        raise FileNotFoundError("Missing offline speech model")
    samples = decode(path)
    model = WhisperModel(
        str(WHISPER),
        device="cpu" if CPU else "cuda",
        compute_type="int8" if CPU else "int8_float16",
        local_files_only=True,
    )
    hints = "، ".join(terms) or None
    lines = []
    for offset, clip in windows(samples):
        segments, _ = model.transcribe(
            clip,
            task="transcribe",
            language=None if speech == "mixed" else speech,
            multilingual=speech == "mixed",
            beam_size=5,
            condition_on_previous_text=False,
            hotwords=hints,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 600},
        )
        lines.extend(
            {
                "speaker": "",
                "time": float(s.start + offset),
                "end": float(s.end + offset),
                "text": s.text.strip(),
            }
            for s in segments
            if s.text.strip()
        )
    if not lines:
        raise AudioError("empty")
    del model
    turns = diarize(samples) if speakers and len(samples) >= RATE * 2 else []
    return assign(lines, turns)


def minutes(lines, language, terms):
    from llama_cpp import Llama

    from language import summarize

    layers = 0 if CPU else int(os.getenv("KATEB_GPU_LAYERS", "-1"))
    model = Llama(
        model_path=str(GGUF),
        n_gpu_layers=layers,
        n_ctx=8192,
        n_threads=min(8, os.cpu_count() or 2) if CPU else None,
        n_batch=256,
        n_ubatch=128,
        flash_attn=True,
        verbose=False,
    )
    try:
        return summarize(model, lines, language, terms)
    finally:
        model.close()


if __name__ == "__main__":
    job = json.load(sys.stdin.buffer)
    try:
        result = {
            "result": {"speech": transcribe, "minutes": minutes}[sys.argv[1]](**job)
        }
    except AudioError as exc:
        result = {"error": str(exc)}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode())
