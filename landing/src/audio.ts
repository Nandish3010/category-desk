import { stopAllAudio, onStopAll, reduced } from './state';

let ctx: AudioContext | null = null;

export function makeVoice(src: string, btn: HTMLButtonElement, canvas: HTMLCanvasElement, color: string, idle = 'Play voice') {
  let el: HTMLAudioElement | null = null, analyser: AnalyserNode | null = null, raf = 0, playing = false;
  const g = canvas.getContext('2d')!;
  const label = btn.querySelector('span')!;
  const draw = () => {
    const w = canvas.width, h = canvas.height;
    g.clearRect(0, 0, w, h);
    const n = 32; const data = new Uint8Array(analyser ? analyser.frequencyBinCount : 0);
    if (analyser) analyser.getByteFrequencyData(data);
    g.fillStyle = color;
    for (let i = 0; i < n; i++) {
      const v = analyser ? data[Math.floor((i / n) * data.length * 0.6)] / 255 : 0.05;
      const bh = Math.max(2, v * h); g.fillRect(i * (w / n) + 1, (h - bh) / 2, w / n - 3, bh);
    }
    if (playing) raf = requestAnimationFrame(draw);
  };
  const stop = () => {
    if (!playing && !el) return;
    playing = false; cancelAnimationFrame(raf); el?.pause(); if (el) el.currentTime = 0;
    btn.setAttribute('aria-pressed', 'false'); label.textContent = idle;
    g.clearRect(0, 0, canvas.width, canvas.height);
  };
  onStopAll(stop);
  btn.addEventListener('click', async () => {
    if (playing) { stop(); return; }
    stopAllAudio();
    if (!el) {
      el = new Audio(); el.preload = 'none'; el.src = src; el.addEventListener('ended', stop);
      try {
        const AC = window.AudioContext || (window as any).webkitAudioContext;
        ctx = ctx || new AC();
        const srcNode = ctx.createMediaElementSource(el); analyser = ctx.createAnalyser(); analyser.fftSize = 128;
        srcNode.connect(analyser); analyser.connect(ctx.destination);
      } catch { analyser = null; }
    }
    if (ctx && ctx.state === 'suspended') await ctx.resume();
    try { await el.play(); } catch { return; }
    playing = true; btn.setAttribute('aria-pressed', 'true'); label.textContent = 'Stop';
    if (!reduced()) raf = requestAnimationFrame(draw); else draw();
  });
}
