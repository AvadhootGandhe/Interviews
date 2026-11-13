"""The voice seam: speech-to-text access and text-to-speech.

Callers depend only on `VoiceProvider`. Two adapters satisfy it:
  - DeepgramVoice: real Deepgram (short-lived browser token + Aura speech).
  - FakeVoice: scripted, no network.

The API key stays on the server. The browser only ever gets a short-lived token.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

import httpx


class VoiceError(Exception):
    """Voice could not be set up or the provider failed."""


@dataclass(frozen=True)
class ListenAccess:
    token: str  # short-lived; only needs to be valid when the socket opens
    url: str  # full websocket URL with all query parameters
    expires_in: float


class VoiceProvider(Protocol):
    def listen_access(self) -> ListenAccess: ...

    def speak(self, text: str) -> tuple[bytes, str]:
        """Return (audio bytes, mime type)."""
        ...


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def split_for_speech(text: str, limit: int = 1000) -> list[str]:
    """Split on sentence ends into chunks of at most `limit` characters."""
    chunks: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(text.strip()):
        while len(sentence) > limit:  # one very long sentence: hard split
            head, sentence = sentence[:limit], sentence[limit:]
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        if current and len(current) + 1 + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


class DeepgramVoice:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.deepgram.com",
        stt_model: str = "nova-3",
        stt_language: str = "en",
        tts_model: str = "aura-2-hera-en",
        token_ttl_seconds: int = 60,
        client: httpx.Client | None = None,
    ) -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._stt_model = stt_model
        self._stt_language = stt_language
        self._tts_model = tts_model
        self._ttl = token_ttl_seconds
        self._http = client or httpx.Client(timeout=30)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Token {self._key}"}

    def listen_access(self) -> ListenAccess:
        try:
            resp = self._http.post(
                f"{self._base}/v1/auth/grant", headers=self._headers(), json={"ttl_seconds": self._ttl}
            )
            resp.raise_for_status()
            data = resp.json()
            token = data["access_token"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise VoiceError(f"Could not get a Deepgram access token: {exc}") from exc

        ws_base = self._base.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        query = urlencode(
            {
                "model": self._stt_model,
                "language": self._stt_language,
                "smart_format": "true",
                "interim_results": "true",
                "endpointing": 800,
                "utterance_end_ms": 1500,
                "vad_events": "true",
            }
        )
        # No encoding/sample_rate: browser WebM/Opus is containerized audio.
        return ListenAccess(token, f"{ws_base}/v1/listen?{query}", float(data.get("expires_in", self._ttl)))

    def speak(self, text: str) -> tuple[bytes, str]:
        parts = split_for_speech(text)
        if not parts:
            raise VoiceError("Nothing to say")
        audio = b""
        mime = "audio/mpeg"
        try:
            for i, part in enumerate(parts):
                resp = self._http.post(
                    f"{self._base}/v1/speak",
                    params={"model": self._tts_model, "encoding": "mp3"},
                    headers=self._headers(),
                    json={"text": part},
                )
                resp.raise_for_status()
                audio += resp.content
                if i == 0:
                    mime = resp.headers.get("content-type", mime).split(";")[0]
        except httpx.HTTPError as exc:
            raise VoiceError(f"Deepgram speech failed: {exc}") from exc
        return audio, mime


class FakeVoice:
    def __init__(
        self,
        *,
        audio: bytes = b"FAKE-AUDIO",
        mime: str = "audio/mpeg",
        error: Exception | None = None,
    ) -> None:
        self.audio, self.mime, self.error = audio, mime, error
        self.spoken: list[str] = []
        self.listen_calls = 0

    def listen_access(self) -> ListenAccess:
        self.listen_calls += 1
        if self.error:
            raise self.error
        return ListenAccess("fake-token", "ws://fake.test/v1/listen?model=fake", 60.0)

    def speak(self, text: str) -> tuple[bytes, str]:
        if self.error:
            raise self.error
        self.spoken.append(text)
        return self.audio, self.mime
