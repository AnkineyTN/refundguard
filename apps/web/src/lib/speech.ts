/**
 * The speech of the browser (Web Speech API), nothing else: recognition to ask the assistant by voice, synthesis to hear
 * its answer. No audio ever goes to our server; the browser sends it to its own recognition service (docs/18).
 * Each part is used only when the browser has it, so a browser without it shows no button and no error.
 */

export const SPEECH_LANG = "vi-VN";

/** The part of a recognition result that this app reads. */
export interface RecognitionResultLike {
  readonly isFinal: boolean;
  readonly 0: { readonly transcript: string };
}

export interface RecognitionEventLike {
  readonly results: ArrayLike<RecognitionResultLike>;
}

/** The part of `SpeechRecognition` that this app uses (TypeScript's DOM lib does not ship the type). */
export interface RecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: RecognitionEventLike) => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

export type RecognitionCtor = new () => RecognitionLike;

interface SpeechWindow {
  SpeechRecognition?: RecognitionCtor;
  webkitSpeechRecognition?: RecognitionCtor;
  speechSynthesis?: SpeechSynthesis;
  SpeechSynthesisUtterance?: typeof SpeechSynthesisUtterance;
}

const speechWindow = (): SpeechWindow | null => (typeof window === "undefined" ? null : (window as unknown as SpeechWindow));

export function recognitionCtor(): RecognitionCtor | null {
  const w = speechWindow();
  return w?.SpeechRecognition ?? w?.webkitSpeechRecognition ?? null;
}

export function canSpeak(): boolean {
  const w = speechWindow();
  return Boolean(w?.speechSynthesis && w.SpeechSynthesisUtterance);
}

/** What this browser can do; read on every render because it costs nothing and a test may change the window. */
export function speechSupport(): { listen: boolean; speak: boolean } {
  return { listen: recognitionCtor() !== null, speak: canSpeak() };
}

/** All the text the recognizer has so far (final and interim parts), joined and trimmed. */
export function transcriptOf(e: RecognitionEventLike): string {
  let text = "";
  for (let i = 0; i < e.results.length; i++) text += e.results[i]![0].transcript;
  return text.trim();
}

/** True when the last part of the result is final: the seller stopped talking. */
export function isFinalResult(e: RecognitionEventLike): boolean {
  const last = e.results.length - 1;
  return last >= 0 && e.results[last]!.isFinal;
}

/**
 * The answer as plain words for the voice: a `[text](url)` of the markup becomes its text, a bare address is dropped.
 * Cited request ids stay as they are, read as text.
 */
export function plainSpeech(answer: string): string {
  return answer
    .replace(/\[([^\]]*)\]\((?:[^)\s]*)\)/g, "$1")
    .replace(/\bhttps?:\/\/\S*[^\s.,;:!?)]/gi, "")
    .trim();
}

/** Reads `text` aloud in Vietnamese, with a `vi` voice when the browser has one. Does nothing without synthesis. */
export function speak(text: string): void {
  const w = speechWindow();
  if (!w?.speechSynthesis || !w.SpeechSynthesisUtterance || text.trim() === "") return;
  try {
    const utterance = new w.SpeechSynthesisUtterance(text);
    utterance.lang = SPEECH_LANG;
    const voice = w.speechSynthesis.getVoices?.().find((v) => v.lang.toLowerCase().startsWith("vi"));
    if (voice) utterance.voice = voice;
    w.speechSynthesis.speak(utterance);
  } catch {
    // The voice is a convenience; the written answer is already on screen.
  }
}

/** Stops what is being read, and drops what is queued. */
export function cancelSpeech(): void {
  try {
    speechWindow()?.speechSynthesis?.cancel();
  } catch {
    // Nothing to stop.
  }
}
