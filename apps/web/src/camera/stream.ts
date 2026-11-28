/** Rear camera preferred; audio never requested. Call from a user gesture (iOS). */
export function openRearCamera(md: MediaDevices = navigator.mediaDevices): Promise<MediaStream> {
  return md.getUserMedia({
    video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
    audio: false,
  });
}

/** Stop every track: otherwise Android keeps the camera busy (NotReadableError on the next open). */
export function stopStream(stream: MediaStream | null | undefined): void {
  stream?.getTracks().forEach((t) => t.stop());
}

/** Resolves once the video has real dimensions (iOS reports 0×0 until metadata + play). */
export async function attachStream(video: HTMLVideoElement, stream: MediaStream): Promise<void> {
  video.srcObject = stream;
  video.muted = true;
  video.playsInline = true;
  if (video.readyState < 1) await new Promise<void>((res) => video.addEventListener("loadedmetadata", () => res(), { once: true }));
  await video.play().catch(() => undefined);
}
