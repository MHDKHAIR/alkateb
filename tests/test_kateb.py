import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import app
import language
import teams

LINK = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_test/0?context=test"
DATA = {
    "title": "مشروع مسار",
    "link": LINK,
    "terms": ["مسار", "Power BI"],
    "consent": True,
}
HEADERS = {"X-Kateb": "1"}
REPORT = {
    "summary": "تحديث مسار",
    "decisions": [],
    "actions": [
        {"text": "تسليم تقرير Power BI", "owner": "آلاء", "due": "الخميس", "source": 1}
    ],
    "questions": [],
}
TURN = {
    "participant": {"id": 2, "name": "آلاء"},
    "words": [
        {"text": "هسلّم", "start_timestamp": {"relative": 1.75}},
        {"text": "تقرير Power BI الخميس"},
        {"text": "،"},
        {"text": "إن شاء الله"},
    ],
}


class ArabicTests(unittest.TestCase):
    def test_teams_words_and_speaker_fallback(self):
        lines = language.unpack([TURN, {**TURN, "participant": {"id": 12}}])
        self.assertEqual(
            lines[0],
            {
                "speaker": "آلاء",
                "time": 1.75,
                "text": "هسلّم تقرير Power BI الخميس، إن شاء الله",
            },
        )
        self.assertEqual(lines[1]["speaker"], "#12")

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

    @patch("language.complete")
    def test_long_meeting_and_invented_reference(self, complete):
        lines = language.parse_text("سارة: " + "ب" * 40000)
        complete.return_value = language.Minutes(**REPORT)
        self.assertEqual(language.summarize(lines, "ar", []), REPORT)
        self.assertGreaterEqual(complete.call_count, 3)
        complete.return_value = language.Minutes(
            **{**REPORT, "questions": [{"text": "?", "source": 22}]}
        )
        with self.assertRaises(ValueError):
            language.summarize(lines, "ar", [])

    def test_teams_urls(self):
        for url in [LINK, "https://teams.microsoft.com/meet/12345?p=abc"]:
            self.assertTrue(teams.valid_link(url))
        for url in [
            "http://teams.microsoft.com/meet/123",
            "https://teams.microsoft.com@evil.test/meet/123",
            "https://teams.microsoft.com.attacker.test/meet/123",
            "https://teams.microsoft.com/",
        ]:
            self.assertFalse(teams.valid_link(url))


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(app, "DB", Path(tmp.name) / "db.sqlite"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "RECALL_API_KEY": "fake",
                    "OPENAI_API_KEY": "fake",
                    "KATEB_PASSWORD": "",
                    "RECALL_REGION": "us-east-1",
                },
            )
        )
        app.init()
        self.client = TestClient(app.app, base_url="http://localhost", headers=HEADERS)
        self.recall = self.enterContext(
            patch("teams.recall", return_value={"id": "bot-1"})
        )

    def create(self, **kwargs):
        result = self.client.post("/api/meetings", json={**DATA, **kwargs})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["id"]

    def test_scheduled_guest(self):
        when = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        uid = self.create(when=when)
        payload = self.recall.call_args.kwargs["json"]
        self.assertEqual(payload["bot_name"], "Kateb")
        self.assertEqual(payload["join_at"], when)
        self.assertIn("كاتب", payload["chat"]["on_bot_join"]["message"])
        config = payload["recording_config"]
        self.assertIsNone(config["video_mixed_mp4"])
        stt = config["transcript"]["provider"]["soniox_streaming"]
        self.assertEqual(stt["language_hints"], ["ar", "en"])
        self.assertEqual(stt["context"]["terms"], DATA["terms"])
        app.tick(False)
        self.assertEqual(self.recall.call_count, 1)
        self.assertEqual(
            self.client.post("/api/meetings", json={**DATA, "when": when}).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(f"/api/meetings/{uid}/stop").json()["state"], "cancelled"
        )
        self.recall.assert_called_with("DELETE", "bot-1/")

    def test_no_consent_or_bad_time(self):
        for bad in [
            {"consent": False},
            {"when": "2019-01-01T00:00:00Z"},
            {"when": "2032-01-01T11:00:00"},
            {"link": "https://evil.test"},
        ]:
            self.assertEqual(
                self.client.post("/api/meetings", json={**DATA, **bad}).status_code, 422
            )
        self.recall.assert_not_called()

    def test_protection(self):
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

    def test_meeting_lifecycle(self):
        uid = self.create()
        self.recall.return_value = {"status_changes": [{"code": "in_call_recording"}]}
        app.tick(False)
        self.assertEqual(app.row(uid)["state"], "in_call_recording")
        self.client.post(f"/api/meetings/{uid}/stop")
        self.recall.assert_called_with("POST", "bot-1/leave_call/")
        download = "https://storage.example.test/signed"
        self.recall.return_value = {
            "status_changes": [{"code": "done"}],
            "recordings": [
                {
                    "status": {"code": "done"},
                    "media_shortcuts": {
                        "transcript": {
                            "status": {"code": "done"},
                            "data": {"download_url": download},
                        }
                    },
                }
            ],
        }
        with patch(
            "httpx.get",
            return_value=httpx.Response(
                200, json=[TURN], request=httpx.Request("GET", download)
            ),
        ) as get:
            app.tick(False)
            get.assert_called_once_with(download, timeout=60)
        self.assertEqual(app.row(uid)["state"], "writing")
        with patch("httpx.post") as post:
            post.return_value.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": language.Minutes(**REPORT).model_dump_json()
                        }
                    }
                ]
            }
            app.tick(True)
            body = post.call_args.kwargs["json"]
            self.assertFalse(body["store"])
            self.assertIn("الفصحى", body["messages"][0]["content"])
            self.assertIn("آلاء", body["messages"][1]["content"])
            self.assertNotIn(LINK, str(body))
        result = self.client.get("/api/meetings/" + uid).json()
        self.assertEqual(result["report"], REPORT)
        self.assertEqual(result["state"], "ready")

    def test_import_retry_and_delete(self):
        uid = self.create(link="", transcript="آلاء: هسلّم تقرير Power BI الخميس")
        path = "/api/meetings/" + uid
        with patch("language.complete", side_effect=RuntimeError):
            app.tick(True)
        self.assertEqual(app.row(uid)["error"], "minutes")
        self.assertEqual(self.client.post(path + "/retry").json()["state"], "writing")
        with patch("language.complete", return_value=language.Minutes(**REPORT)):
            app.tick(True)
        self.assertEqual(app.row(uid)["state"], "ready")
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.recall.assert_not_called()

    def test_failed_attendance(self):
        uid = self.create()
        self.recall.return_value = {"status_changes": [{"code": "fatal"}]}
        app.tick(False)
        self.assertEqual(app.row(uid)["error"], "bot")
        self.assertEqual(
            self.client.post(f"/api/meetings/{uid}/retry").status_code, 409
        )


class AccuracyTests(unittest.TestCase):
    def test_arabic_normalization_and_word_error_rate(self):
        from check_arabic import error_rate, words

        original = words("آلاء: أرسلي ١٥٠٠ ريال")
        observed = words("\ufeff00:00:09  سارة  الاء، ارسلي 1500 رِيال.")
        self.assertEqual(error_rate(original, observed), 0)
        self.assertEqual(error_rate(original, observed[:-1]), 0.25)
        self.assertEqual(error_rate(original, words("الاء ارسلي 15 ريال")), 0.25)
