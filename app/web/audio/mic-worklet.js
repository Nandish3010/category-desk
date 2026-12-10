// Mic capture: downsample (box-average) the context rate to 16 kHz mono PCM16 LE, ~40 ms chunks.
class MicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.target = 16000;
    this.chunk = 640; // 40 ms at 16 kHz
    this.buf = new Int16Array(this.chunk);
    this.n = 0;
    this.acc = 0;
    this.cnt = 0;
    this.phase = 0;
    this.sumSq = 0;
    this.active = true;
    this.port.onmessage = (e) => { if (e.data && e.data.type === 'active') this.active = !!e.data.value; };
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i];
      this.cnt++;
      this.phase += this.target;
      if (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        let v = this.acc / this.cnt;
        this.acc = 0; this.cnt = 0;
        if (v > 1) v = 1; else if (v < -1) v = -1;
        this.sumSq += v * v;
        this.buf[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
        if (this.n === this.chunk) {
          const out = this.buf.buffer;
          const rms = Math.sqrt(this.sumSq / this.chunk);
          this.buf = new Int16Array(this.chunk);
          this.n = 0; this.sumSq = 0;
          if (this.active) this.port.postMessage({ pcm: out, rms }, [out]);
        }
      }
    }
    return true;
  }
}
registerProcessor('mic-processor', MicProcessor);
