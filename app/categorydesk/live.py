"""One call: browser <-> Gemini Live bridge.

Docs used (checked 2026-12-01; ai.google.dev pages redirect to aistudio.google.com):
  https://ai.google.dev/gemini-api/docs/live          (-> https://aistudio.google.com/docs/live-api)
  https://ai.google.dev/gemini-api/docs/live-tools    (-> https://aistudio.google.com/docs/live-api/tools)
  https://ai.google.dev/gemini-api/docs/live-session  (-> https://aistudio.google.com/docs/live-api/session-management)
SDK: client.aio.live.connect(model=, config=), session.send_realtime_input(audio=Blob),
session.send_client_content(turns=, turn_complete=), session.receive(), session.send_tool_response(function_responses=[...]).
Audio in: PCM16 16 kHz; audio out: PCM16 24 kHz.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from google.genai import types

from . import agents, config
from .session import CallContext, Transcriber, iter_client, safe_send_bytes
from .tools import common

SILENCE_MS = int(os.environ.get("VAD_SILENCE_MS", "700"))  # server VAD silence that ends the caller's turn (docs: 500-800 ms; default about 800)
START_SENSITIVITY = os.environ.get("VAD_START_SENSITIVITY", "default").lower()  # default | low | high: how readily noise starts a "caller is speaking" (and so a barge-in)
END_GRACE_S = 8.0  # after end_call, wait at most this long for the goodbye to finish
END_QUIET_S = 2.0  # ... and stop earlier once the agent has been silent this long
AFFECTIVE_DIALOG = os.environ.get("AFFECTIVE_DIALOG", "0") == "1"  # enable_affective_dialog: see reports/live_checks.md Round 3
log = logging.getLogger("categorydesk.live")


class VoiceRejected(RuntimeError):
    """The model refused the configured voice. Never fall back silently to a default voice."""


def _start_sensitivity(level: str | None = None) -> dict[str, Any]:
    level = (level or START_SENSITIVITY).lower()
    sens = {"low": types.StartSensitivity.START_SENSITIVITY_LOW, "high": types.StartSensitivity.START_SENSITIVITY_HIGH}.get(level)
    return {"start_of_speech_sensitivity": sens} if sens else {}


def build_config(system_instruction: str, tool_names: list[str], voice: str | None = None,
                 language_code: str | None = None, start_sensitivity: str | None = None,
                 affective: bool | None = None) -> types.LiveConnectConfig:  # fmt: skip
    """language_code is None for the vendor agents (they follow the caller's language). start_sensitivity "low" (env VAD_START_SENSITIVITY) keeps
    line noise from interrupting the agent mid-sentence, but measurably hurt real barge-in at 10 dB (README), so it is not the default."""
    voice = voice or config.get_settings().voice
    decls = [types.FunctionDeclaration.model_validate(d) for d in common.declarations(tool_names)]
    extra: dict[str, Any] = {"enable_affective_dialog": True} if (AFFECTIVE_DIALOG if affective is None else affective) else {}
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)),
            language_code=language_code or None,
        ),
        **extra,
        system_instruction=types.Content(parts=[types.Part(text=system_instruction)]),
        tools=[types.Tool(function_declarations=decls)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False, silence_duration_ms=SILENCE_MS, **_start_sensitivity(start_sensitivity)),
            activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
        ),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        session_resumption=types.SessionResumptionConfig(),
    )


def _offset_s(v: Any) -> float | None:
    """voice_activity.audio_offset arrives as '6.600s' (or a number)."""
    try:
        return float(str(v).rstrip("s"))
    except (TypeError, ValueError):
        return None


class _Latency:
    """End of the caller's last real speech -> first agent audio byte.

    Audio turns: Gemini's ACTIVITY_END carries `audio_offset`, the position in our mic stream where the server's VAD
    decided the caller had stopped, which includes SILENCE_MS of trailing silence; subtract it to get the end of speech.
    That is mapped to our clock through the arrival time of the first mic frame (frames are real-time paced). Noise cannot
    reset it, because only the server's speech/no-speech decision counts. Typed turns: the moment the text is sent.
    """

    def __init__(self) -> None:
        self.t_first: float | None = None
        self.end_wall: float | None = None
        self.waiting = False

    def mic_frame(self) -> None:
        if self.t_first is None:
            self.t_first = time.monotonic()

    def typed_turn(self) -> None:
        self.end_wall = time.monotonic()
        self.waiting = True

    def activity_end(self, offset_s: float | None) -> None:
        now = time.monotonic()
        if offset_s is None or self.t_first is None:
            self.end_wall = now
        else:
            self.end_wall = min(now, self.t_first + offset_s - SILENCE_MS / 1000)
        self.waiting = True

    def first_audio(self) -> int | None:
        if self.waiting and self.end_wall is not None:
            self.waiting = False
            return max(0, int((time.monotonic() - self.end_wall) * 1000))
        return None


def run_tool_calls(ctx: CallContext, calls: list[Any]) -> list[dict[str, Any]]:
    """The function calls of ONE model turn, run one after another in the order given (never in parallel): a later call such as
    set_onboarding_status must see the write of an earlier one such as mark_doc_received in the same turn."""
    return [common.run_tool(ctx, fc.name, dict(fc.args or {})) for fc in calls]


async def run_call(ws, ctx: CallContext, system_instruction: str, opening: str) -> None:
    settings = config.get_settings()
    client = config.genai_client(live=True)
    voice, language_code = agents.voice_for(ctx.agent)
    vendor_agent = ctx.agent != "compass"
    cfg = build_config(system_instruction, sorted(ctx.allowed_tools or []), voice, language_code,
                       start_sensitivity=os.environ.get("VAD_START_SENSITIVITY") or None)  # fmt: skip (default; LOW cost barge-in detection at 10 dB, see README)
    ctx.require_evidence = vendor_agent or agents.is_vendor_review(ctx.agent, ctx.counterparty) or (ctx.counterparty or {}).get("kind") != "manager"  # a write must be backed by the caller's own words (grounding.py)
    tr = Transcriber(ctx)
    lat = _Latency()
    stop = asyncio.Event()
    end_requested = asyncio.Event()
    resume_handle: dict[str, str | None] = {"h": None}
    last_audio = {"t": 0.0}

    async def send(msg: dict) -> None:
        if ctx.send:
            await ctx.send(msg)

    try:
        try:
            await _run_session(client, settings, cfg, ctx, ws, opening, tr, lat, stop, end_requested, resume_handle, last_audio, send)
        except Exception as e:
            # one reconnect on an abnormal close (1006) or a GoAway, continuing the same model session from its resumption handle
            if not (_transient(e) and resume_handle["h"] and not stop.is_set() and not end_requested.is_set()):
                raise
            log.warning("live session dropped (%s); resuming once with the stored session handle", str(e)[:120])
            await tr.finish_all()
            cfg2 = cfg.model_copy(update={"session_resumption": types.SessionResumptionConfig(handle=resume_handle["h"])})
            await _run_session(client, settings, cfg2, ctx, ws, opening, tr, lat, stop, end_requested, resume_handle, last_audio, send, resumed=True)
    except Exception as e:
        msg = str(e)
        if "voice" in msg.lower() and ("1007" in msg or "no matching" in msg.lower() or "invalid" in msg.lower()):
            log.error("VOICE REJECTED by %s: voice=%r (%s). Failing the call; no fallback to a default voice.", settings.model_live, voice, msg[:200])
            raise VoiceRejected(f"The live model {settings.model_live} rejected the voice {voice!r}: {msg[:160]}") from e
        raise


def _transient(e: Exception) -> bool:
    """A dropped connection (1006 / 1011 / GoAway / socket closed), as opposed to a rejected voice or a bad config."""
    msg = str(e).lower()
    if "voice" in msg and ("1007" in msg or "no matching" in msg or "invalid" in msg):
        return False
    return type(e).__name__.startswith("ConnectionClosed") or any(k in msg for k in ("1006", "1011", "goaway", "go_away", "going away", "connection closed"))


async def _run_session(client, settings, cfg, ctx, ws, opening, tr, lat, stop, end_requested, resume_handle, last_audio, send, resumed: bool = False) -> None:
    async with client.aio.live.connect(model=settings.model_live, config=cfg) as session:

        async def send_text(text: str) -> None:
            try:
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True
                )
            except Exception:
                await session.send_realtime_input(text=text)

        async def inject(notice: dict[str, str]) -> None:
            """A document photo was read during the call (docs_api.py): tell the running session the result so the agent says it aloud."""
            await send_text(notice["text"])

        ctx.inject = inject

        async def from_browser() -> None:
            async for kind, data in iter_client(ws):
                if kind == "audio":
                    lat.mic_frame()
                    await session.send_realtime_input(audio=types.Blob(data=data, mime_type="audio/pcm;rate=16000"))
                elif kind == "text":
                    lat.typed_turn()
                    ctx.transcript.append({"role": "caller", "text": data})  # typed turn: not echoed back
                    await send_text(data)
                elif kind == "stop":
                    break
            stop.set()

        async def handle_tool_call(tc: Any) -> None:
            calls = list(tc.function_calls or [])
            # run the calls of this round one after another, in the order given, off the event loop (a later call, for example
            # set_onboarding_status after mark_doc_received, must see the earlier call's write); answer Gemini first, tell the browser after
            results = await asyncio.to_thread(run_tool_calls, ctx, calls)
            silent = types.FunctionResponseScheduling.SILENT  # note-taking tools: no new spoken turn (see common.SILENT_TOOLS)
            responses = [types.FunctionResponse(id=fc.id, name=fc.name, response={"result": r},
                                                scheduling=silent if fc.name in common.SILENT_TOOLS and r.get("ok") is not False else None)
                         for fc, r in zip(calls, results, strict=True)]  # fmt: skip
            await session.send_tool_response(function_responses=responses)
            for fc, r in zip(calls, results, strict=True):
                await send({"type": "tool", "name": fc.name, "args": dict(fc.args or {}), "result": r})
            if ctx.ended:
                end_requested.set()

        async def from_gemini() -> None:
            while not stop.is_set():
                async for msg in session.receive():
                    if msg.session_resumption_update and msg.session_resumption_update.new_handle:
                        resume_handle["h"] = msg.session_resumption_update.new_handle
                    if msg.tool_call:
                        await handle_tool_call(msg.tool_call)
                        continue
                    if msg.voice_activity and msg.voice_activity.voice_activity_type == types.VoiceActivityType.ACTIVITY_END:
                        lat.activity_end(_offset_s(msg.voice_activity.audio_offset))
                    sc = msg.server_content
                    if sc is None:
                        continue
                    if sc.interrupted:
                        lat.waiting = False
                        await tr.finish("agent")
                        await send({"type": "interrupted"})
                    if sc.input_transcription and sc.input_transcription.text:
                        await tr.delta("caller", sc.input_transcription.text)
                    if sc.model_turn:
                        for part in sc.model_turn.parts or []:
                            if part.inline_data and part.inline_data.data:
                                await tr.finish("caller")
                                ms = lat.first_audio()
                                if ms is not None:
                                    await send({"type": "latency", "ms": ms})
                                last_audio["t"] = time.monotonic()
                                await safe_send_bytes(ws, part.inline_data.data)
                    if sc.output_transcription and sc.output_transcription.text:
                        last_audio["t"] = time.monotonic()
                        await tr.finish("caller")
                        await tr.delta("agent", sc.output_transcription.text)
                    if sc.generation_complete or sc.turn_complete:
                        await tr.finish_all()
                    if sc.turn_complete and end_requested.is_set():
                        stop.set()
                        return
                else:
                    await asyncio.sleep(0.01)  # receive() ends after each turn; loop for the next one

        async def end_watchdog() -> None:
            await end_requested.wait()
            t0 = time.monotonic()
            while time.monotonic() - t0 < END_GRACE_S:  # end_call is answered silently, so no turn_complete follows: stop once the goodbye audio ends
                await asyncio.sleep(0.25)
                now = time.monotonic()
                if now - t0 > 1.0 and now - last_audio["t"] > END_QUIET_S:
                    break
            stop.set()

        if not resumed:  # a resumed session already has the conversation: do not open the call again
            await send_text(opening)  # the agent speaks first
        tasks = [asyncio.create_task(t()) for t in (from_browser, from_gemini, end_watchdog)]
        stop_wait = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait([*tasks, stop_wait], return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t is not stop_wait and t.exception():
                    raise t.exception()  # surfaces to main.py, which reports the error and still ends the call
        finally:
            for t in [*tasks, stop_wait]:
                t.cancel()
            await asyncio.gather(*tasks, stop_wait, return_exceptions=True)
            ctx.inject = None
            await tr.finish_all()
