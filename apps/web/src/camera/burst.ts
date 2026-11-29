export interface BurstOptions {
  count: number;
  gapMs: number;
  grab: () => Promise<Blob>;
  now?: () => Date;
  wait?: (ms: number) => Promise<void>;
}

/** Takes `count` frames from the live stream, `gapMs` apart; the buyer never picks or uploads a photo. */
export async function captureBurst({ count, gapMs, grab, now = () => new Date(), wait = (ms) => new Promise((r) => setTimeout(r, ms)) }: BurstOptions): Promise<{ frames: Blob[]; times: string[] }> {
  const frames: Blob[] = [];
  const times: string[] = [];
  for (let i = 0; i < count; i++) {
    if (i > 0) await wait(gapMs);
    times.push(now().toISOString());
    frames.push(await grab());
  }
  return { frames, times };
}
