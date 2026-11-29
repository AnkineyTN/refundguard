export interface Rng {
  /** Uniform float in [0, 1). */
  next(): number;
}

/** Seeded (mulberry32 over a string hash) in tests; crypto-backed when no seed is given. */
export function createRng(seed?: string): Rng {
  if (seed === undefined) {
    return {
      next: () => {
        const buf = new Uint32Array(1);
        crypto.getRandomValues(buf);
        return buf[0]! / 2 ** 32;
      },
    };
  }
  let h = 1779033703 ^ seed.length;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 3432918353);
  let a = h >>> 0;
  return {
    next: () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    },
  };
}

export function pick<T>(rng: Rng, items: readonly T[]): T {
  return items[Math.floor(rng.next() * items.length)]!;
}

export function shuffle<T>(rng: Rng, items: readonly T[]): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rng.next() * (i + 1));
    [out[i], out[j]] = [out[j]!, out[i]!];
  }
  return out;
}

export function randomId(rng: Rng, prefix: string): string {
  let s = "";
  for (let i = 0; i < 12; i++) s += Math.floor(rng.next() * 36).toString(36);
  return `${prefix}_${s}`;
}

export function between(rng: Rng, [lo, hi]: readonly [number, number]): number {
  return Math.round(lo + rng.next() * (hi - lo));
}
