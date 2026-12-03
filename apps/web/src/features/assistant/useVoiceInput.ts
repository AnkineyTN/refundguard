import { useCallback, useEffect, useRef, useState } from "react";
import { cancelSpeech, isFinalResult, recognitionCtor, SPEECH_LANG, transcriptOf, type RecognitionLike } from "@/lib/speech";

export const VOICE_ERROR_VI = "Không nghe được, bạn thử lại hoặc gõ câu hỏi.";

interface VoiceOptions {
  draft: string;
  setDraft: (text: string) => void;
  /** The chat's own `send`: it trims, refuses an empty or too long question and clears the box on a 200. */
  send: (text?: string) => Promise<void>;
  /** The chat is waiting for an answer or locked: the microphone is off. */
  disabled: boolean;
}

export interface VoiceInput {
  supported: boolean;
  listening: boolean;
  error: string | null;
  toggle: () => void;
}

/** One press of the microphone. */
interface Session {
  rec: RecognitionLike;
  /** What was already typed in the box when the seller pressed the button. */
  prefix: string;
  /** Everything the recognizer has heard so far (final and interim). */
  heard: string;
  /** Sent, stopped by the seller or failed: whatever comes later changes nothing but the box. */
  done: boolean;
}

/**
 * Asks by voice with the browser's recognizer (vi-VN, interim results). The words fill the box as they come; when the
 * seller stops talking the question goes through the chat's usual `send`. Pressing the button again while listening
 * stops without sending, and what was heard stays in the box to edit. An error stops the listening and says so in one
 * line; the chat is not touched.
 */
export function useVoiceInput({ draft, setDraft, send, disabled }: VoiceOptions): VoiceInput {
  const supported = recognitionCtor() !== null;
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const current = useRef<Session | null>(null);
  // The handlers outlive the render that made them: they read the latest values from here.
  const latest = useRef({ draft, setDraft, send });
  useEffect(() => {
    latest.current = { draft, setDraft, send };
  });

  /** Drops the session without a trace: no handler of it runs any more. */
  const abort = useCallback(() => {
    const s = current.current;
    current.current = null;
    if (!s) return;
    s.done = true;
    s.rec.onresult = s.rec.onerror = s.rec.onend = null;
    try {
      s.rec.abort();
    } catch {
      // Already stopped.
    }
    setListening(false);
  }, []);

  const start = useCallback(() => {
    // An answer being read aloud would reach the microphone: stop it before listening (G2b).
    cancelSpeech();
    const Ctor = recognitionCtor();
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = SPEECH_LANG;
    rec.interimResults = true;
    rec.continuous = false;
    const typed = latest.current.draft.trim();
    const s: Session = { rec, prefix: typed === "" ? "" : `${typed} `, heard: "", done: false };

    const end = (sendIt: boolean) => {
      if (s.done) return;
      s.done = true;
      if (current.current === s) current.current = null;
      setListening(false);
      if (sendIt && s.heard !== "") void latest.current.send(`${s.prefix}${s.heard}`);
    };
    rec.onresult = (e) => {
      s.heard = transcriptOf(e);
      latest.current.setDraft(`${s.prefix}${s.heard}`);
      if (!s.done && isFinalResult(e)) {
        end(true);
        try {
          rec.stop();
        } catch {
          // Already stopped.
        }
      }
    };
    rec.onerror = () => {
      if (s.done) return;
      s.done = true;
      if (current.current === s) current.current = null;
      setListening(false);
      setError(VOICE_ERROR_VI);
    };
    rec.onend = () => end(true);

    current.current = s;
    setError(null);
    setListening(true);
    try {
      rec.start();
    } catch {
      s.done = true;
      current.current = null;
      setListening(false);
      setError(VOICE_ERROR_VI);
    }
  }, []);

  const toggle = useCallback(() => {
    const s = current.current;
    if (!s) {
      start();
      return;
    }
    // The stop button: keep what was heard, send nothing.
    s.done = true;
    current.current = null;
    setListening(false);
    try {
      s.rec.stop();
    } catch {
      // Already stopped.
    }
  }, [start]);

  // A question went out another way (Enter in the box), or the chat locked: stop listening.
  useEffect(() => {
    if (disabled) abort();
  }, [disabled, abort]);

  useEffect(() => abort, [abort]);

  return { supported, listening, error, toggle };
}
