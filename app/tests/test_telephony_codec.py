import numpy as np

from categorydesk import audio_codec as c


def tone(freq, rate, ms, amp=8000):
    t = np.arange(int(rate * ms / 1000)) / rate
    return (amp * np.sin(2 * np.pi * freq * t)).astype("<i2").tobytes()


def rms(pcm):
    a = np.frombuffer(pcm, dtype="<i2").astype(float)
    return float(np.sqrt(np.mean(a**2))) if len(a) else 0.0


def test_mulaw_known_values():
    assert c.mulaw_encode(b"\x00\x00") == b"\xff"  # 0 -> 0xFF (G.711)
    assert c.mulaw_decode(b"\xff") == b"\x00\x00"
    assert int(np.frombuffer(c.mulaw_decode(b"\x00"), "<i2")[0]) == -32124  # most negative code
    assert int(np.frombuffer(c.mulaw_decode(b"\x80"), "<i2")[0]) == 32124


def test_mulaw_roundtrip_error_bounded():
    pcm = tone(440, 8000, 200)
    back = c.mulaw_decode(c.mulaw_encode(pcm))
    a, b = np.frombuffer(pcm, "<i2").astype(float), np.frombuffer(back, "<i2").astype(float)
    snr = 10 * np.log10(np.sum(a**2) / np.sum((a - b) ** 2))
    assert len(back) == len(pcm) and snr > 30  # mu-law is ~38 dB for loud speech-level tones


def test_mulaw_all_codes_stable():
    codes = bytes(range(256))
    # decode -> encode -> decode is a fixed point (0x7F/0xFF both mean zero)
    once = c.mulaw_decode(codes)
    assert c.mulaw_decode(c.mulaw_encode(once)) == once


def test_resample_lengths():
    assert len(c.resample(tone(300, 8000, 20), 8000, 16000)) == 2 * 320
    assert len(c.resample(tone(300, 24000, 60), 24000, 8000)) == 2 * 480
    assert len(c.resample(tone(300, 16000, 20), 16000, 16000)) == 640
    assert len(c.phone_to_gemini(b"\xff" * 160)) == 640  # 20 ms frame in -> 20 ms @16k
    assert len(c.gemini_to_phone(tone(300, 24000, 40))) == 320  # 40 ms @24k -> 320 mu-law bytes


def test_resample_preserves_tone_and_rejects_alias():
    # 1 kHz survives 24k -> 8k; 6 kHz (above the 4 kHz phone Nyquist) is filtered, not aliased to 2 kHz
    keep = c.resample(tone(1000, 24000, 200), 24000, 8000)
    drop = c.resample(tone(6000, 24000, 200), 24000, 8000)
    assert rms(keep[200:-200]) > 4500
    assert rms(drop[200:-200]) < 0.1 * rms(keep[200:-200])


def test_streaming_resampler_matches_total_length_and_is_continuous():
    src = tone(500, 24000, 200)
    r = c.Resampler(24000, 8000)
    out = b"".join(r.feed(src[i : i + 960]) for i in range(0, len(src), 960))  # 20 ms chunks
    assert len(out) == len(c.resample(src, 24000, 8000))
    a = np.frombuffer(out, "<i2").astype(float)
    assert np.max(np.abs(np.diff(a[100:]))) < 3200  # the tone's own max step is ~3118; a click would exceed it


def test_streaming_up_resampler_odd_chunking():
    src = tone(500, 8000, 100)
    r = c.Resampler(8000, 16000)
    out = r.feed(src[:100]) + r.feed(src[100:700]) + r.feed(src[700:])
    assert len(out) == 2 * len(src)
