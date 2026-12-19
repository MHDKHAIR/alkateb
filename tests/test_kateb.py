import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

import app
import inference
import language

DATA = {"title": "مشروع مسار", "terms": ["مسار", "Power BI"], "consent": True}
REPORT = {
    "summary": "تحديث",
    "decisions": [],
    "actions": [
        {"text": "تقرير Power BI", "owner": "آلاء", "due": "الخميس", "source": 1}
    ],
    "questions": [],
}
LINES = [{"speaker": "#1", "time": 0.25, "text": "هسلّم تقرير Power BI الخميس"}]


def wav():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(bytes(16000))
    return stream.getvalue()


class OfflineTests(unittest.TestCase):
    def test_decode_resamples(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "random.kateb-audio"
            path.write_bytes(wav())
            self.assertEqual(len(inference.decode(path)), 16000)
            with (
                patch.object(inference, "MAX_SECONDS", 0),
                self.assertRaisesRegex(inference.AudioError, "duration"),
            ):
                inference.decode(path)
            path.write_text("#EXTM3U\nhttps://example.invalid/audio.mp3")
            with self.assertRaises(inference.AudioError):
                inference.decode(path)

    def test_windows(self):
        with patch.object(inference, "RATE", 100):
            audio = np.ones(150000)
            audio[59500:59520] = 0
            parts = list(inference.windows(audio))
            self.assertEqual(parts[1][0], 595.1)
            self.assertTrue(
                np.array_equal(audio, np.concatenate([a for _, a in parts]))
            )

    def test_speaker_overlap(self):
        turns = [
            SimpleNamespace(start=0, end=1, speaker=8),
            SimpleNamespace(start=1, end=3, speaker=3),
        ]
        lines = [
            {"time": 0, "end": 0.7},
            {"time": 0.8, "end": 2.5},
            {"time": 4, "end": 5, "speaker": ""},
        ]
        self.assertEqual(
            [l["speaker"] for l in inference.assign(lines, turns)], ["#1", "#2", ""]
        )

    @patch("faster_whisper.WhisperModel")
    @patch("inference.decode", return_value=np.ones(8000))
    @patch("inference.available", return_value={"whisper": True})
    @patch("inference.CPU", False)
    def test_gpu_and_language(self, available, decode, model):
        model.return_value.transcribe.return_value = (
            [SimpleNamespace(start=0, end=1, text="مسار")],
            None,
        )
        inference.transcribe("file", "mixed", ["مسار"], False)
        self.assertEqual(model.call_args.kwargs["compute_type"], "int8_float16")
        self.assertTrue(model.call_args.kwargs["local_files_only"])
        settings = model.return_value.transcribe.call_args.kwargs
        self.assertTrue(settings["multilingual"])
        self.assertEqual(settings["hotwords"], "مسار")
        self.assertEqual(settings["task"], "transcribe")

    @patch("language.complete")
    def test_long_meeting_and_invented_reference(self, complete):
        model = SimpleNamespace(tokenize=lambda value, **kwargs: value)
        lines = language.parse_text("سارة: " + "ب" * 40000)
        complete.return_value = language.Minutes(**REPORT)
        self.assertEqual(language.summarize(model, lines, "ar", []), REPORT)
        self.assertGreaterEqual(complete.call_count, 3)
        complete.return_value = language.Minutes(
            **{**REPORT, "questions": [{"text": "?", "source": 22}]}
        )
        with self.assertRaises(ValueError):
            language.summarize(model, lines, "ar", [])

    def test_teams_vtt(self):
        lines = language.parse_text(
            "\ufeffWEBVTT\r\n\r\n1\r\n00:02:01.250 --> 00:02:06.000\r\n<v هُدى>لسّه ما اعتمدنا R&amp;D بـ ٥٠٠ ريال.</v>"
        )
        self.assertEqual(
            lines,
            [
                {
                    "speaker": "هُدى",
                    "time": 121.25,
                    "text": "لسّه ما اعتمدنا R&D بـ ٥٠٠ ريال.",
                }
            ],
        )

    def test_plain_text(self):
        self.assertEqual(
            language.parse_text("خالد: بكرا الساعة 10:30\nتمام")[0],
            {"speaker": "خالد", "time": None, "text": "بكرا الساعة 10:30"},
        )


class AccuracyTests(unittest.TestCase):
    def test_arabic_normalization_and_word_error_rate(self):
        from check_arabic import error_rate, words

        original = words("آلاء: أرسلي ١٥٠٠ ريال")
        observed = words("\ufeff00:00:09  سارة  الاء، ارسلي 1500 رِيال.")
        self.assertEqual(error_rate(original, observed), 0)
        self.assertEqual(error_rate(original, observed[:-1]), 0.25)
        self.assertEqual(error_rate(original, words("الاء ارسلي 15 ريال")), 0.25)


class ApiTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(app, "DB", Path(root) / "test.sqlite"))
        self.enterContext(patch.dict(os.environ, KATEB_PASSWORD=""))
        self.models = self.enterContext(
            patch.object(
                inference,
                "available",
                return_value={"whisper": True, "minutes": True, "speakers": True},
            )
        )
        app.init()
        self.client = TestClient(
            app.app, base_url="http://localhost", headers={"X-Kateb": "1"}
        )

    def audio(self, data=DATA, content=None):
        return self.client.post(
            "/api/meetings/audio",
            data={"metadata": json.dumps(data)},
            files={
                "audio": (
                    "../../bad.wav",
                    wav() if content is None else content,
                    "audio/wav",
                )
            },
        )

    def test_consent_size_and_models(self):
        self.assertEqual(self.audio({**DATA, "consent": False}).status_code, 422)
        self.assertEqual(self.audio(content=b"").status_code, 413)
        with patch.object(app, "MAX_UPLOAD", 25):
            self.assertEqual(self.audio().status_code, 413)
        self.models.return_value["whisper"] = False
        self.assertEqual(self.audio().status_code, 503)
        self.assertEqual(
            self.client.post(
                "/api/meetings", json={**DATA, "transcript": "حاضر"}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/meetings",
                json={**DATA, "link": "https://teams.microsoft.com/meet/123"},
            ).status_code,
            422,
        )

    def test_audio_queue_and_cleanup(self):
        uid = self.audio({**DATA, "speech": "ar", "speakers": True}).json()["id"]
        self.assertEqual(app.row(uid)["state"], "queued")
        path = app.audio_path(uid)
        self.assertEqual(path.read_bytes(), wav())

        def stage(name, **kwargs):
            if name == "speech":
                self.assertTrue(kwargs["speakers"])
                self.assertEqual(kwargs["speech"], "ar")
                self.assertTrue(path.exists())
                return {"result": LINES}
            self.assertFalse(path.exists())
            self.assertEqual(kwargs["lines"], LINES)
            self.assertEqual(kwargs["language"], "ar")
            return {"result": REPORT}

        app.init()
        with patch.object(app, "run_stage", side_effect=stage) as run:
            app.tick()
            self.assertEqual(
                [c.args[0] for c in run.call_args_list], ["speech", "minutes"]
            )
        self.assertEqual(
            self.client.get("/api/meetings/" + uid).json()["report"], REPORT
        )
        self.assertEqual(self.client.delete("/api/meetings/" + uid).status_code, 200)

    def test_invalid_audio_subprocess(self):
        uid = self.audio(content=b"invalid").json()["id"]
        with patch.object(app, "run_stage", return_value={"error": "audio"}):
            app.tick()
        self.assertEqual(app.row(uid)["error"], "audio")
        self.assertFalse(app.audio_path(uid).exists())

    def test_minutes_failure_does_not_repeat_speech(self):
        uid = self.audio().json()["id"]
        with (
            patch.object(
                app, "run_stage", side_effect=[{"result": LINES}, RuntimeError()]
            ),
            self.assertLogs("uvicorn.error"),
        ):
            app.tick()
        self.assertEqual(app.row(uid)["error"], "minutes")
        self.assertEqual(
            self.client.post(f"/api/meetings/{uid}/retry").status_code, 200
        )
        with patch.object(app, "run_stage", return_value={"result": REPORT}) as run:
            app.tick()
            self.assertEqual(run.call_args.args[0], "minutes")
        self.assertEqual(app.row(uid)["state"], "ready")

    def test_cloud_upgrade_keeps_history_local(self):
        with patch.object(app, "DB", app.DB.parent / "old.sqlite"):
            with app.database() as db:
                db.execute(
                    "CREATE TABLE meetings(id TEXT,state TEXT,error TEXT,bot TEXT,date REAL)"
                )
                db.execute(
                    "INSERT INTO meetings(id,state,error,bot) VALUES('1','scheduled','','old-id')"
                )
                db.execute(
                    "INSERT INTO meetings(id,state,error,bot) VALUES('2','ready','','old-id')"
                )
            app.init()
            self.assertEqual(app.row("1")["error"], "legacy")
            self.assertEqual(app.row("2")["state"], "ready")
            self.assertFalse(app.tick())

    def test_access(self):
        self.assertEqual(
            self.client.get("/api/meetings", headers={"host": "evil.test"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/meetings", headers={"X-Kateb": "0"}, json=DATA
            ).status_code,
            403,
        )
        with patch.dict(os.environ, KATEB_PASSWORD="private"):
            self.assertEqual(self.client.get("/api/meetings").status_code, 401)
            self.assertEqual(
                self.client.get("/api/meetings", auth=("kateb", "private")).status_code,
                200,
            )


class SetupTests(unittest.TestCase):
    def test_memory_monitor_keeps_highest_sample(self):
        from threading import Event

        from check_setup import sample_memory

        done = Event()
        peak = {0: (6500, 8192)}

        def reading(*args, **kwargs):
            done.set()
            return "0, 6200, 8192\n1, 512, 8192"

        with patch("check_setup.subprocess.check_output", side_effect=reading):
            sample_memory(done, peak)
        self.assertEqual(peak, {0: (6500, 8192), 1: (512, 8192)})
