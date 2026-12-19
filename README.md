# كاتب | Kateb

ارفع تسجيل الاجتماع من جهازك. ينسخ كاتب الصوت ويقدّر المتحدثين بالأرقام ثم يكتب المحضر بالفصحى أو الإنجليزية. راجع القرارات والمهام والمواعيد بالضغط على «المصدر». بعد تنزيل النماذج مرة واحدة، يعمل التطبيق دون إنترنت أو مفاتيح خدمات خارجية.

**Offline meeting minutes for an 8 GB RTX desktop.** Upload a recording or import a transcript. Review timestamped speech alongside decisions, actions, owners, deadlines and unresolved questions. Download the transcript or use **Print / Save PDF**.

[View a fictional Arabic report (PDF)](docs/sample.pdf) · [Arabic accuracy check](#check-arabic-accuracy)

![Arabic minutes with source references beside a sample transcript](docs/preview.png)

## What works offline

The browser connects only to the Python server on your own computer. Speech recognition, speaker labeling, minutes, SQLite history, fonts and exports are local. No API key, model server or cloud fallback is needed. Only dependency and model installation requires an internet connection. You can prepare files on another machine.

**Teams requires a network connection.** This version cannot join or schedule calls. Import a recording or a Teams WebVTT transcript instead. The [previous online version](https://github.com/MHDKHAIR/alkateb/tree/6ff0be6c1e04c869926cdf54c052b166511524b3) remains available in Git history. If upgrading, cancel any existing Recall bookings separately. Upgrading cannot cancel remote jobs while offline.

## Local models

| Stage | Default | Why |
| --- | --- | --- |
| Transcription | [Whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) through faster-whisper, CUDA INT8 with FP16 compute | Multilingual recognition, Arabic mode, per-window language detection for mixed speech, glossary hints and local voice activity detection |
| Speaker labels | [Pyannote segmentation 3.0](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-segmentation-models) + [WeSpeaker ResNet34 LM](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) via sherpa-onnx on CPU | Optional local grouping by voice. Labels such as #1 and #2 are estimates, not identities. |
| Minutes | [Qwen3 8B Q4_K_M](https://huggingface.co/Qwen/Qwen3-8B-GGUF) via llama.cpp with Vulkan acceleration on RTX | 4-bit weights, non-thinking mode and constrained JSON with references to source lines |

The queue processes one meeting at a time. The speech process exits before Qwen starts so their GPU allocations do not overlap. Audio features use roughly ten-minute windows. Qwen uses an 8,192-token context, with token-counted chunks and pairwise summaries for long meetings. Its model file is about 4.68 GiB. GPU caches, compute buffers and the desktop also consume VRAM. Actual peak use depends on the driver and card.

## Install on Windows or Linux

Use a 64-bit Python 3.12 environment. Recommended hardware is an NVIDIA RTX with 8 GB VRAM, 16 GB or more of system RAM and at least 14 GB free disk space plus room for uploads. Install a recent NVIDIA driver with Vulkan support, CUDA 12 with cuBLAS and cuDNN 9 for CUDA 12. Ensure the NVIDIA runtime libraries are discoverable by the shell running Kateb. See [faster-whisper GPU setup](https://github.com/SYSTRAN/faster-whisper#gpu) and [NVIDIA cuDNN installation](https://docs.nvidia.com/deeplearning/cudnn/installation/latest/).

```sh
git clone https://github.com/MHDKHAIR/alkateb.git
cd alkateb
python -m venv .venv
```

Activate the environment with `.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` in Linux. Run the following commands in that environment.

```sh
python -m pip install -r requirements-rtx.txt
python prepare_models.py
python check_setup.py
python run.py
```

The model installer downloads about 8.2 GB to `models/`. It pins the Whisper and Qwen revisions and checks the hashes of both model weights and both speaker downloads. Check the model licenses before redistributing weights. The installer is separate from the running app. Do not run it on every launch.

Open **http://127.0.0.1:8000**. The sample works without model files. After setup, disconnect the internet and start Kateb with `python run.py`. The first run creates `.env`. Restart after changing it.

For an **air-gapped machine**, on a matching connected OS, architecture and Python version, run the installer above and `python -m pip download --only-binary=:all: -r requirements-rtx.txt -d wheels`. Transfer the project, the complete `models/` directory, the wheels and required GPU runtime installers. Install the GPU runtimes and use `python -m pip install --no-index --find-links=wheels -r requirements-rtx.txt` in a fresh environment. Do not copy an activated virtual environment.

## Process a recording

1. Select **رفع تسجيل / Upload recording**. Choose WAV, MP3, M4A, AAC, FLAC, OGG, Opus, MP4, WebM or MKV with an audio track. Limit per upload is 1 GiB and three hours. Only the first audio track is used.
2. For Arabic-dominant meetings, leave **العربية** selected. For frequent switches choose **عربي وإنجليزي / Arabic + English**. This enables automatic language detection per Whisper window. Short English phrases may still be rendered phonetically.
3. Pick a minutes language and optionally add spellings such as `آلاء، مسار، Power BI`. Keep speaker labels on for distinct voices. Overlapping speech or shared microphones can cause mistakes. Use **Import transcript** with a Teams VTT if you already have names.
4. Confirm permission to process the recording. Start transcription and keep the server running. Closing the browser is fine. If minutes fail, the transcript stays available for retry.
5. Check sources before sharing. The source link validates a line number, not the model's interpretation. The hand-written sample uses fictional names. Real audio uploads do not automatically identify people.

## Check Arabic accuracy

Disconnect from the internet and read [the Arabic script](tests/read-aloud.txt) into a short recording in your usual dialect, with consent. Use `python check_setup.py path/to/test.wav` for a full two-stage smoke test without adding to meeting history. When available, nvidia-smi samples device-wide memory for each stage, including the desktop and other apps. Brief spikes may be missed. The no-argument version checks files and backend capabilities only.

Upload the same recording in the UI and download its TXT. Run `python check_arabic.py path/to/Kateb-test.txt` for normalized word error rate. For a different short test add `--reference path/to/verbatim.txt` containing only spoken words. The comparison ignores common diacritics, alef variants, punctuation, case and differences between Arabic-Indic and Western digits. It does not measure speaker accuracy or factual accuracy.

Verify that ١٥٠٠ ريال is a proposal, the budget is **unapproved**, Sunday is the agreed trial start, آلاء owns Thursday's Power BI report, and خالد has no stated deadline. Review names, currencies, dates, negations and future tense by hand.

## Troubleshooting and privacy

* On GPU memory errors, close other GPU workloads. Set `KATEB_GPU_LAYERS=25` in `.env` to move some Qwen layers to system RAM. Lower further if needed. For a slower CPU-only fallback set `KATEB_DEVICE=cpu`. A machine without Vulkan can use `requirements.txt` plus the [CPU build of llama-cpp-python](https://abetlen.github.io/llama-cpp-python/whl/cpu/llama-cpp-python/) version 0.3.38 in a separate environment.
* If inference fails, use `python check_setup.py recording.wav` for diagnostic output. Check for missing NVIDIA libraries or an incomplete model download. The UI indicates file presence only. The offline test suite runs with `python -m unittest discover -s tests -v`.
* Use a single process and keep it on loopback. On shared computers set `KATEB_PASSWORD` in `.env` for HTTP Basic login with username `kateb`. Use disk encryption. The SQLite database, temporary audio and any downloaded reports are unencrypted.
* Browser uploads may spool to the system temp directory. Kateb keeps a local working copy in `data/` while queued or transcribing, removes it after transcription or failure and resumes interrupted jobs on restart. Keep the original until you have checked the results. Deleting a meeting removes its SQLite row. It does not securely erase disk blocks, originals, backups or exports.
