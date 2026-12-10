// Playback: queue of PCM16 mono (context runs at 24 kHz) in a Float32 ring buffer.
class PlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.cap = 24000 * 60;
    this.ring = new Float32Array(this.cap);
    this.r = 0; this.w = 0; this.len = 0;
    this.speaking = false;
    this.silent = 0;
    this.port.onmessage = (e) => {
      const d = e.data;
      if (d.type === 'flush') { this.r = this.w = this.len = 0; }
      else if (d.type === 'pcm') {
        const s = new Int16Array(d.buffer);
        for (let i = 0; i < s.length; i++) {
          if (this.len === this.cap) { this.r = (this.r + 1) % this.cap; this.len--; }
          this.ring[this.w] = s[i] / 32768;
          this.w = (this.w + 1) % this.cap;
          this.len++;
        }
      }
    };
  }
  process(inputs, outputs) {
    const out = outputs[0];
    const ch0 = out[0];
    for (let i = 0; i < ch0.length; i++) {
      if (this.len > 0) { ch0[i] = this.ring[this.r]; this.r = (this.r + 1) % this.cap; this.len--; }
      else ch0[i] = 0;
    }
    for (let c = 1; c < out.length; c++) out[c].set(ch0);
    const playing = this.len > 0;
    if (playing) this.silent = 0; else this.silent += ch0.length;
    const now = playing || this.silent < 2400; // hold 100 ms to avoid flicker
    if (now !== this.speaking) { this.speaking = now; this.port.postMessage({ speaking: now }); }
    return true;
  }
}
registerProcessor('player-processor', PlayerProcessor);
