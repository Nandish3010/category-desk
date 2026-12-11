export const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
export const isMobile = () => matchMedia('(max-width: 767px)').matches;

// shared audio bus: only one clip plays at a time
const stops = new Set<() => void>();
export const onStopAll = (fn: () => void) => { stops.add(fn); };
export const stopAllAudio = () => stops.forEach((f) => f());
