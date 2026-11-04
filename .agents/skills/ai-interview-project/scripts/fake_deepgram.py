"""Scratch-only fake Deepgram: /v1/auth/grant, /v1/speak and a scripted /v1/listen socket."""
import asyncio, io, math, struct, time, wave
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

app = FastAPI()
stats = {"mute": False, "open": 0, "frames": 0, "conns": 0, "speak_calls": 0, "grant_calls": 0, "speak_fail": False, "drop_conn": None, "events": []}

TEXTS = [
    ("I built a caching layer", "I built a caching layer for our", "I built a caching layer for our placement portal."),
    ("We chose LRU because", "We chose LRU because access was", "We chose LRU because access was mostly recent items."),
    ("The hardest part was", "The hardest part was invalidating", "The hardest part was invalidating entries safely."),
    ("My part was the", "My part was the eviction", "My part was the eviction logic and the tests."),
]


def tone(seconds=1.4, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(2500 * math.sin(2 * math.pi * 330 * i / rate))) for i in range(int(seconds * rate))))
    return buf.getvalue()


WAV = tone()


@app.post("/v1/auth/grant")
async def grant(request: Request):
    stats["grant_calls"] += 1
    assert request.headers["authorization"] == "Token test-key"
    return {"access_token": "jwt-fake", "expires_in": 60}


@app.post("/v1/speak")
async def speak(request: Request):
    stats["speak_calls"] += 1
    if stats["speak_fail"]:
        return Response(status_code=500)
    return Response(content=WAV, media_type="audio/wav")


@app.get("/_stats")
async def get_stats():
    return stats


@app.post("/_set")
async def set_flags(request: Request):
    stats.update(await request.json())
    return stats


def result(text, final, from_finalize=False):
    return {"type": "Results", "is_final": final, "speech_final": final, "from_finalize": from_finalize,
            "channel": {"alternatives": [{"transcript": text}]}}


@app.websocket("/v1/listen")
async def listen(ws: WebSocket):
    protos = ws.scope.get("subprotocols", [])
    if "jwt-fake" not in protos:
        await ws.close(code=1008); return
    await ws.accept(subprotocol="bearer")
    stats["conns"] += 1; idx = stats["conns"]; stats["open"] += 1
    stats["events"].append(["open", idx, round(time.time(), 2)])
    a, b, c = TEXTS[(idx - 1) % len(TEXTS)]

    async def script():
        if stats['mute']:
            await asyncio.Event().wait()
        await asyncio.sleep(1.0); await ws.send_json(result(a, False))
        await asyncio.sleep(0.8); await ws.send_json(result(b, False))
        if stats["drop_conn"] == idx:
            await asyncio.sleep(0.3); await ws.close(code=1011); return
        await asyncio.sleep(0.8); await ws.send_json(result(c, True))
        while True:  # then only silence frames
            await asyncio.sleep(0.5); await ws.send_json(result("", True))

    task = asyncio.create_task(script())
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes"):
                stats["frames"] += 1
            elif msg.get("text"):
                import json
                t = json.loads(msg["text"]).get("type")
                if t == "Finalize":
                    await ws.send_json(result("", True, from_finalize=True))
                elif t == "CloseStream":
                    break
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel(); stats["open"] -= 1
        stats["events"].append(["close", idx, round(time.time(), 2)])
