import { afterEach, describe, expect, it, vi } from "vitest";
import { cancelSpeech, canSpeak, isFinalResult, plainSpeech, recognitionCtor, speak, speechSupport, transcriptOf } from "./speech";

const win = window as unknown as Record<string, unknown>;
afterEach(() => {
  for (const key of ["SpeechRecognition", "webkitSpeechRecognition", "speechSynthesis", "SpeechSynthesisUtterance"]) delete win[key];
});

describe("support", () => {
  it("is absent in a bare browser; cancel and speak then do nothing", () => {
    expect(speechSupport()).toEqual({ listen: false, speak: false });
    expect(() => {
      speak("xin chào");
      cancelSpeech();
    }).not.toThrow();
  });

  it("prefers the standard recognizer over the webkit one", () => {
    class Std {}
    class Webkit {}
    win.webkitSpeechRecognition = Webkit;
    expect(recognitionCtor()).toBe(Webkit);
    win.SpeechRecognition = Std;
    expect(recognitionCtor()).toBe(Std);
  });

  it("synthesis needs both the engine and the utterance class", () => {
    win.speechSynthesis = { speak: vi.fn(), cancel: vi.fn() };
    expect(canSpeak()).toBe(false);
    win.SpeechSynthesisUtterance = class {};
    expect(canSpeak()).toBe(true);
  });
});

describe("speak", () => {
  it("does not read an empty text, and survives an engine that throws", () => {
    const engine = { speak: vi.fn(() => { throw new Error("boom"); }), cancel: vi.fn(() => { throw new Error("boom"); }) };
    win.speechSynthesis = engine;
    win.SpeechSynthesisUtterance = class {
      constructor(public text: string) {}
    };
    speak("   ");
    expect(engine.speak).not.toHaveBeenCalled();
    expect(() => speak("Chào")).not.toThrow();
    expect(() => cancelSpeech()).not.toThrow();
  });
});

describe("what the recognizer heard", () => {
  const event = (parts: [string, boolean][]) => ({ results: parts.map(([transcript, isFinal]) => ({ isFinal, 0: { transcript } })) });

  it("joins the parts and trims; final only when the last part is", () => {
    expect(transcriptOf(event([["hồ sơ ", true], ["nào", false]]))).toBe("hồ sơ nào");
    expect(isFinalResult(event([["hồ sơ ", true], ["nào", false]]))).toBe(false);
    expect(isFinalResult(event([["hồ sơ nào", true]]))).toBe(true);
    expect(isFinalResult(event([]))).toBe(false);
  });
});

describe("plainSpeech", () => {
  it("keeps plain text and ids as they are", () => {
    expect(plainSpeech("Có 3 hồ sơ, mã yêu cầu 01KB30B4C6D8E0F2G4H6J8K0M2.")).toBe("Có 3 hồ sơ, mã yêu cầu 01KB30B4C6D8E0F2G4H6J8K0M2.");
  });

  it("drops link markup and bare addresses", () => {
    expect(plainSpeech("Xem [hồ sơ](https://a.vn/x) và https://b.vn/y.")).toBe("Xem hồ sơ và .");
  });
});
