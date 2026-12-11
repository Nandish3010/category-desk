import base64
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from categorydesk import audio_codec as codec
from categorydesk import main, telephony
from categorydesk.main import app
from categorydesk.session import iter_client, safe_send_bytes

TOKEN = "test-token-123"
EXOTEL_KEY = "exotel-test-key"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("TELEPHONY_ENABLED", "1")
    monkeypatch.setenv("EXOTEL_STREAM_KEY", EXOTEL_KEY)
    telephony.CALL_LOG.clear()


SIGNED = {"x-twilio-signature": telephony.twilio_signature(TOKEN, "ws://testserver/twilio/stream", {})}


def voice_sig(path_qs, form, base="http://testserver"):
    return {"x-twilio-signature": telephony.twilio_signature(TOKEN, base + path_qs, form)}


def start_msg(**params):
    p = {"agent": "harbor", "counterparty": "DRV-07", **params}
    return {"event": "start", "sequenceNumber": "1", "streamSid": "MZ123",
            "start": {"streamSid": "MZ123", "callSid": "CA123", "tracks": ["inbound"], "customParameters": p,
                      "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1}}}  # fmt: skip


def media(payload: bytes, n=1):
    return {"event": "media", "sequenceNumber": str(n), "streamSid": "MZ123",
            "media": {"track": "inbound", "chunk": str(n), "timestamp": str(n * 20), "payload": base64.b64encode(payload).decode()}}  # fmt: skip


def recv_until(ws, event, limit=200):
    got = []
    for _ in range(limit):
        m = json.loads(ws.receive_text())
        got.append(m)
        if m["event"] == event:
            return got
    raise AssertionError(f"no {event} in {[g['event'] for g in got]}")


def fake_engine(monkeypatch, script):
    async def run_call(ws, ctx, si, opening):
        await script(ws, ctx)

    monkeypatch.setattr(main, "_runner", lambda: SimpleNamespace(run_call=run_call))


def pcm24(ms=40):
    import numpy as np

    t = np.arange(24 * ms) / 24000
    return (9000 * np.sin(2 * np.pi * 440 * t)).astype("<i2").tobytes()


# ---- protocol with the real mock engine ----


def test_start_media_stop_runs_a_full_mock_call():
    with TestClient(app) as c, c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
        ws.send_text(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
        ws.send_text(json.dumps(start_msg()))
        for i in range(10):
            ws.send_text(json.dumps(media(b"\xff" * 160, i)))
        ws.send_text(json.dumps({"event": "stop", "streamSid": "MZ123"}))
        # server closes the socket after the call ends
        with pytest.raises(Exception):  # noqa: B017
            for _ in range(50):
                ws.receive_text()
    log = telephony.CALL_LOG[-1]
    assert log["agent"] == "harbor" and log["counterparty"] == "DRV-07" and log["stream_sid"] == "MZ123"
    assert log["call_id"] and log["ended"] and log["audio_bytes_in"] == 10 * 640
    assert any(t["name"] == "get_po" for t in log["tools"])
    assert any(t["role"] == "agent" for t in log["transcript"])
    with TestClient(app) as c:  # the shared engine logged the call on the timeline
        titles = [e["title"] for e in c.get("/api/state").json()["events"]]
    assert any(t.startswith("Call started") for t in titles) and any(t.startswith("Call ended") for t in titles)


def test_unknown_counterparty_reports_error_and_closes():
    with TestClient(app) as c, c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
        ws.send_text(json.dumps(start_msg(counterparty="NOPE")))
        with pytest.raises(Exception):  # noqa: B017
            for _ in range(20):
                ws.receive_text()
    assert telephony.CALL_LOG[-1]["call_id"] is None


# ---- audio path, barge-in, marks (fake engine, no model) ----


def test_audio_out_is_mulaw_frames_then_clear_on_interrupt(monkeypatch):
    seen = {"frames": 0}

    async def script(ws, ctx):
        async for kind, data in iter_client(ws):
            if kind == "audio":
                assert len(data) == 640  # 20 ms of PCM16 @16k from one 160-byte mu-law frame
                seen["frames"] += 1
                if seen["frames"] == 2:
                    await safe_send_bytes(ws, pcm24(40))
                if seen["frames"] == 4:
                    await ctx.send({"type": "interrupted"})
            elif kind == "stop":
                break

    fake_engine(monkeypatch, script)
    with TestClient(app) as c, c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
        ws.send_text(json.dumps(start_msg()))
        ws.send_text(json.dumps(media(b"\xff" * 160, 1)))
        ws.send_text(json.dumps(media(b"\xff" * 160, 2)))
        got = recv_until(ws, "mark")
        medias = [m for m in got if m["event"] == "media"]
        assert len(medias) == 2 and all(m["streamSid"] == "MZ123" for m in medias)
        assert all(len(base64.b64decode(m["media"]["payload"])) == 160 for m in medias)  # 40 ms = 2 x 20 ms
        assert got[-1]["mark"]["name"] == "a1"
        pcm = codec.mulaw_decode(b"".join(base64.b64decode(m["media"]["payload"]) for m in medias))
        assert max(abs(x) for x in __import__("numpy").frombuffer(pcm, "<i2")) > 3000  # tone survived
        ws.send_text(json.dumps(media(b"\xff" * 160, 3)))
        ws.send_text(json.dumps(media(b"\xff" * 160, 4)))
        clear = recv_until(ws, "clear")[-1]
        assert clear == {"event": "clear", "streamSid": "MZ123"}
        ws.send_text(json.dumps({"event": "mark", "streamSid": "MZ123", "mark": {"name": "a1"}}))
        ws.send_text(json.dumps({"event": "stop", "streamSid": "MZ123"}))
    assert len(telephony.CALL_LOG[-1]["interrupted"]) == 1


def test_outbound_track_media_is_ignored(monkeypatch):
    got = []

    async def script(ws, ctx):
        async for kind, data in iter_client(ws):
            if kind == "audio":
                got.append(data)
                await ctx.send({"type": "interrupted"})  # signals the client that frame 2 was consumed
            elif kind == "stop":
                break

    fake_engine(monkeypatch, script)
    with TestClient(app) as c, c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
        ws.send_text(json.dumps(start_msg()))
        m = media(b"\xff" * 160)
        m["media"]["track"] = "outbound"
        ws.send_text(json.dumps(m))
        ws.send_text(json.dumps(media(b"\xff" * 160, 2)))
        recv_until(ws, "clear")
        ws.send_text(json.dumps({"event": "stop"}))
    assert len(got) == 1


def test_exotel_variant_uses_pcm16_8k_and_snake_case(monkeypatch):
    async def script(ws, ctx):
        async for kind, data in iter_client(ws):
            if kind == "audio":
                assert len(data) == 640  # 320 bytes PCM16 @8k -> 640 bytes @16k
                await safe_send_bytes(ws, pcm24(40))
                await ctx.send({"type": "interrupted"})
            elif kind == "stop":
                break

    fake_engine(monkeypatch, script)
    start = {"event": "start", "stream_sid": "EX1", "start": {"stream_sid": "EX1", "call_sid": "C1", "custom_parameters": {"agent": "harbor", "counterparty": "DRV-07"}}}  # fmt: skip
    with TestClient(app) as c, c.websocket_connect(f"/exotel/stream?agent=harbor&key={EXOTEL_KEY}") as ws:
        ws.send_text(json.dumps(start))
        ws.send_text(json.dumps({"event": "media", "stream_sid": "EX1", "media": {"payload": base64.b64encode(b"\x00" * 320).decode()}}))
        got = recv_until(ws, "clear")
        m = next(x for x in got if x["event"] == "media")
        assert m["stream_sid"] == "EX1" and len(base64.b64decode(m["media"]["payload"])) == 320
        assert got[-1] == {"event": "clear", "stream_sid": "EX1"}
        ws.send_text(json.dumps({"event": "stop"}))


# ---- TwiML + signatures ----


def test_twiml_endpoint():
    with TestClient(app) as c:
        q = "/twilio/voice?agent=harbor&counterparty=DRV-07"
        r = c.post(q, data={"CallSid": "CA1"}, headers=voice_sig(q, {"CallSid": "CA1"}))
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/xml")
        assert '<Stream url="ws://testserver/twilio/stream">' in r.text
        assert '<Parameter name="agent" value="harbor"/>' in r.text
        assert '<Parameter name="counterparty" value="DRV-07"/>' in r.text
        assert c.post("/twilio/voice?agent=nope", headers=voice_sig("/twilio/voice?agent=nope", {})).status_code == 400
        r = c.post("/twilio/voice", headers={"x-forwarded-proto": "https", "x-forwarded-host": "cd.run.app", **voice_sig("/twilio/voice", {}, "https://cd.run.app")})
        assert '<Stream url="wss://cd.run.app/twilio/stream">' in r.text
        assert 'value="harbor"' in r.text and 'value="DRV-07"' in r.text  # defaults


def test_twilio_signature_known_vector():
    # Example from Twilio's security docs
    token = "12345"
    url = "https://mycompany.com/myapp.php?foo=1&bar=2"
    params = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675310", "Digits": "1234", "From": "+14158675310", "To": "+18005551212"}
    assert telephony.twilio_signature(token, url, params) == "GvWf1cFY/Q7PnoempGyD5oXAezc="
    assert telephony.validate_signature(token, url, params, "GvWf1cFY/Q7PnoempGyD5oXAezc=")
    assert not telephony.validate_signature(token, url, params, "bad")
    assert not telephony.validate_signature(token, url, params, None)


def test_voice_requires_valid_signature_when_token_set(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://cd.example.com")
    form = {"CallSid": "CA1", "From": "+911234567890"}
    url = "https://cd.example.com/twilio/voice?agent=harbor&counterparty=DRV-07"
    with TestClient(app) as c:
        assert c.post("/twilio/voice?agent=harbor&counterparty=DRV-07", data=form).status_code == 403
        bad = {"x-twilio-signature": "AAAA"}
        assert c.post("/twilio/voice?agent=harbor&counterparty=DRV-07", data=form, headers=bad).status_code == 403
        good = {"x-twilio-signature": telephony.twilio_signature(TOKEN, url, form)}
        assert c.post("/twilio/voice?agent=harbor&counterparty=DRV-07", data=form, headers=good).status_code == 200
        # tampered params break it
        assert c.post("/twilio/voice?agent=harbor&counterparty=DRV-07", data={**form, "From": "+1"}, headers=good).status_code == 403


def test_stream_requires_valid_signature_when_token_set(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://cd.example.com")
    with TestClient(app) as c:
        with pytest.raises(Exception):  # noqa: B017
            with c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
                ws.receive_text()
        sig = telephony.twilio_signature(TOKEN, "wss://cd.example.com/twilio/stream", {})
        with c.websocket_connect("/twilio/stream", headers={"x-twilio-signature": sig}) as ws:
            ws.send_text(json.dumps(start_msg()))
            ws.send_text(json.dumps({"event": "stop"}))


def test_telephony_off_by_default(monkeypatch):
    monkeypatch.delenv("TELEPHONY_ENABLED")
    with TestClient(app) as c:
        q = "/twilio/voice?agent=harbor"
        assert c.post(q, headers=voice_sig(q, {})).status_code == 404
        for url, hdr in (("/twilio/stream", SIGNED), (f"/exotel/stream?key={EXOTEL_KEY}", {})):
            with pytest.raises(Exception):  # noqa: B017  refused during the handshake
                with c.websocket_connect(url, headers=hdr) as ws:
                    ws.receive_text()


def test_twilio_fails_closed_without_auth_token(monkeypatch):
    monkeypatch.delenv("TWILIO_AUTH_TOKEN")
    with TestClient(app) as c:
        assert c.post("/twilio/voice?agent=harbor", data={}).status_code == 403
        with pytest.raises(Exception):  # noqa: B017
            with c.websocket_connect("/twilio/stream") as ws:
                ws.receive_text()


def test_exotel_requires_the_stream_key(monkeypatch):
    with TestClient(app) as c:
        for url in ("/exotel/stream?agent=harbor", "/exotel/stream?agent=harbor&key=wrong"):
            with pytest.raises(Exception):  # noqa: B017
                with c.websocket_connect(url) as ws:
                    ws.receive_text()
        monkeypatch.delenv("EXOTEL_STREAM_KEY")  # unset key: fail closed even for an empty `key`
        for url in ("/exotel/stream?agent=harbor", "/exotel/stream?agent=harbor&key="):
            with pytest.raises(Exception):  # noqa: B017
                with c.websocket_connect(url) as ws:
                    ws.receive_text()


def test_phone_call_does_not_need_or_carry_the_demo_passcode(monkeypatch):
    """The carrier is authenticated by signature; the passcode is never injected, yet the call is placed even when a passcode is set."""
    monkeypatch.setenv("DEMO_PASSCODE", "Secret99")
    seen = {}

    async def script(ws, ctx):
        seen["trusted"] = getattr(ws, "trusted", False)
        async for kind, _ in iter_client(ws):
            if kind == "stop":
                break

    fake_engine(monkeypatch, script)

    with TestClient(app) as c, c.websocket_connect("/twilio/stream", headers=SIGNED) as ws:
        ws.send_text(json.dumps(start_msg()))
        ws.send_text(json.dumps({"event": "stop"}))
        with pytest.raises(Exception):  # noqa: B017
            for _ in range(20):
                ws.receive_text()
    assert seen["trusted"] is True
    assert "Secret99" not in json.dumps(list(telephony.CALL_LOG))


def test_debug_endpoint_gated(monkeypatch):
    with TestClient(app) as c:
        assert c.get("/twilio/debug/calls").status_code == 404
        monkeypatch.setenv("TELEPHONY_DEBUG", "1")
        assert c.get("/twilio/debug/calls").status_code == 200
