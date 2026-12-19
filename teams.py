"""Recall.ai Teams guest and Soniox streaming transcription."""

import os
import re
from urllib.parse import urlsplit

import httpx

from language import unpack


def valid_link(link):
    url = urlsplit(link)
    return (
        url.scheme == "https"
        and url.netloc.lower()
        in {"teams.microsoft.com", "teams.live.com", "teams.cloud.microsoft"}
        and not re.search(r"[\s\\]", link)
        and re.match(r"^/(?:l/meetup-join/[^/]+|meet/\d+|meetup-join/[^/]+)", url.path)
    )


def config(link, speech, terms, when):
    stt = {
        "model": os.getenv("SONIOX_MODEL", "stt-rt-v6"),
        "language_hints": ["ar", "en"] if speech == "mixed" else [speech],
        "enable_language_identification": True,
    }
    if terms:
        stt["context"] = {"terms": terms}
    body = {
        "meeting_url": link,
        "bot_name": "Kateb",
        "chat": {
            "on_bot_join": {
                "send_to": "everyone",
                "message": "كاتب مساعد آلي ينسخ الحديث لإعداد محضر الاجتماع. "
                "Kateb is an AI assistant transcribing this meeting for minutes.",
            }
        },
        "automatic_leave": {
            "waiting_room_timeout": 600,
            "noone_joined_timeout": 600,
            "everyone_left_timeout": {"timeout": 10},
            "in_call_recording_timeout": 14400,
        },
        "recording_config": {
            "video_mixed_mp4": None,
            "retention": {"type": "timed", "hours": 48},
            "transcript": {"provider": {"soniox_streaming": stt}},
        },
    }
    if when:
        body["join_at"] = when.isoformat()
    return body


def recall(method, path, **kwargs):
    region = os.environ.get("RECALL_REGION", "us-east-1")
    if region not in {"us-east-1", "us-west-2", "eu-central-1", "ap-northeast-1"}:
        raise ValueError("region")
    response = httpx.request(
        method,
        f"https://{region}.recall.ai/api/v1/bot/{path}",
        headers={"Authorization": "Token " + os.environ["RECALL_API_KEY"]},
        timeout=25,
        **kwargs,
    )
    response.raise_for_status()
    return response.json() if response.content else {}


def status(bot_id):
    bot = recall("GET", f"{bot_id}/")
    changes = bot.get("status_changes") or []
    code = changes[-1]["code"] if changes else "joining_call"
    if code == "call_ended":
        return "processing", [], ""
    if code == "fatal":
        return "failed", [], "bot"
    if code not in {"done", "analysis_done", "media_expired"}:
        return code, [], ""
    if code == "media_expired":
        return "failed", [], "expired"
    lines = []
    recordings = bot.get("recordings", [])
    for rec in recordings:
        transcript = rec.get("media_shortcuts", {}).get("transcript") or {}
        state = (transcript.get("status") or {}).get("code")
        if state in {"failed", "deleted"} or rec["status"]["code"] == "failed":
            return "failed", [], "transcription"
        link = (transcript.get("data") or {}).get("download_url")
        if not link:
            if not transcript and code == "done":
                return "failed", [], "transcription"
            return "processing", [], ""
        if urlsplit(link).scheme != "https":
            raise ValueError("invalid download url")
        # Pre-signed storage links must never receive the Recall token.
        result = httpx.get(link, timeout=60)
        result.raise_for_status()
        lines.extend(unpack(result.json()))
    if lines:
        return "writing", lines, ""
    return "failed", [], "empty"
