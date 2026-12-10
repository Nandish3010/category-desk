"""Telephony audio: G.711 mu-law, PCM16 and resampling (numpy only).

Phone side: mu-law (or PCM16) at 8 kHz mono. Gemini Live side: PCM16 16 kHz in, PCM16 24 kHz out.
Resampling is polyphase with a windowed-sinc low-pass (integer ratios 8k<->16k<->24k), so there is
no aliasing when going down (24k -> 8k) and no imaging when going up (8k -> 16k).
"""

from __future__ import annotations

import numpy as np

_BIAS = 0x84
_CLIP = 32635


def _build_decode_table() -> np.ndarray:
    t = np.zeros(256, dtype=np.int16)
    for i in range(256):
        u = ~i & 0xFF
        sign, exp, man = u & 0x80, (u >> 4) & 7, u & 0x0F
        mag = (((man << 3) + _BIAS) << exp) - _BIAS
        t[i] = -mag if sign else mag
    return t


_DECODE = _build_decode_table()


def mulaw_decode(data: bytes) -> bytes:
    """mu-law bytes -> PCM16 little-endian bytes (same sample rate)."""
    return _DECODE[np.frombuffer(data, dtype=np.uint8)].astype("<i2").tobytes()


def mulaw_encode(pcm: bytes) -> bytes:
    """PCM16 little-endian bytes -> mu-law bytes (same sample rate)."""
    n = len(pcm) // 2
    x = np.frombuffer(pcm[: n * 2], dtype="<i2").astype(np.int32)
    sign = np.where(x < 0, 0x80, 0).astype(np.int32)
    mag = np.minimum(np.abs(x), _CLIP) + _BIAS
    exp = np.floor(np.log2(mag)).astype(np.int32) - 7  # mag in [0x84, 0x7FFF+0x84]: segment 0..7
    exp = np.clip(exp, 0, 7)
    man = (mag >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | man) & 0xFF).astype(np.uint8).tobytes()


def _lowpass(cutoff: float, taps: int = 63) -> np.ndarray:
    """Windowed-sinc low-pass; cutoff as a fraction of the sample rate (0..0.5)."""
    n = np.arange(taps) - (taps - 1) / 2
    h = 2 * cutoff * np.sinc(2 * cutoff * n) * np.blackman(taps)
    return h / h.sum()


def resample(pcm: bytes, rate_in: int, rate_out: int) -> bytes:
    """Resample PCM16 mono by a rational ratio (polyphase-equivalent, via upsample/filter/decimate)."""
    if rate_in == rate_out or not pcm:
        return pcm
    n = len(pcm) // 2
    x = np.frombuffer(pcm[: n * 2], dtype="<i2").astype(np.float64)
    g = np.gcd(rate_in, rate_out)
    up, down = rate_out // g, rate_in // g
    if up > 1:
        z = np.zeros(len(x) * up)
        z[::up] = x * up
        x = z
    cutoff = 0.5 / max(up, down) * 0.92  # of the (upsampled) rate
    y = np.convolve(x, _lowpass(cutoff), mode="same")
    if down > 1:
        y = y[::down]
    expected = (n * up + down - 1) // down
    y = y[:expected]
    return np.clip(np.rint(y), -32768, 32767).astype("<i2").tobytes()


class Resampler:
    """Streaming resampler: keeps filter history so chunk boundaries do not click.

    Adds a fixed group delay of (taps-1)/2 samples of the upsampled domain (about 1 ms at 24 kHz).
    """

    TAPS = 63

    def __init__(self, rate_in: int, rate_out: int):
        self.rate_in, self.rate_out = rate_in, rate_out
        g = int(np.gcd(rate_in, rate_out))
        self.up, self.down = rate_out // g, rate_in // g
        self.h = _lowpass(0.5 / max(self.up, self.down) * 0.92, self.TAPS)
        self.hist = np.zeros(self.TAPS - 1)
        self.idx = 0  # absolute index (upsampled domain) of the next sample to be produced

    def feed(self, pcm: bytes) -> bytes:
        if self.rate_in == self.rate_out:
            return pcm
        n = len(pcm) // 2
        if n == 0:
            return b""
        x = np.frombuffer(pcm[: n * 2], dtype="<i2").astype(np.float64)
        if self.up > 1:
            z = np.zeros(n * self.up)
            z[:: self.up] = x * self.up
            x = z
        buf = np.concatenate([self.hist, x])
        full = np.convolve(buf, self.h, mode="valid")  # len(full) == len(x)
        self.hist = buf[-(self.TAPS - 1) :]
        first = (-self.idx) % self.down
        out = full[first :: self.down]
        self.idx += len(full)
        return np.clip(np.rint(out), -32768, 32767).astype("<i2").tobytes()


def phone_to_gemini(mulaw_8k: bytes) -> bytes:
    """Twilio media payload (mu-law 8 kHz) -> PCM16 16 kHz for Gemini Live."""
    return resample(mulaw_decode(mulaw_8k), 8000, 16000)


def gemini_to_phone(pcm_24k: bytes) -> bytes:
    """Gemini Live output (PCM16 24 kHz) -> mu-law 8 kHz for Twilio."""
    return mulaw_encode(resample(pcm_24k, 24000, 8000))
