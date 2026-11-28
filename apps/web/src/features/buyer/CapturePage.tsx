import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router";
import { ApiError, errorMessageVi } from "@/api/errors";
import { captureJpeg } from "@/camera/encode";
import { captureReducer, initialCapture } from "@/camera/captureMachine";
import { createMetaCollector, type MetaCollector } from "@/camera/metaCollector";
import { attachStream, openRearCamera, stopStream } from "@/camera/stream";
import { classifyCameraError } from "@/camera/support";
import { Countdown } from "@/components/Countdown";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { Clock } from "@/lib/time";
import { createServerClock } from "@/lib/time";
import { cn } from "@/lib/utils";
import { nextStepCall, uploadFrameCall, useBuyerRequest, useStartChallenge } from "@/queries/buyer";
import { qk } from "@/queries/keys";
import { usePublicConfig } from "@/queries/public";
import { CaptureIntro } from "./CaptureIntro";
import { HandoffQr } from "./HandoffQr";
import { ResultPanel } from "./ResultPanel";

/** Every challenge has step 0 + 3 pool steps (docs/05 §2.2). */
const STEP_COUNT = 4;

/** W-13 → W-14. Real camera in every mode; no file input anywhere (AGENTS rule 7). */
export default function CapturePage() {
  const { requestCode = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const request = useBuyerRequest(requestCode);
  const config = usePublicConfig();
  const start = useStartChallenge(requestCode);
  const [state, dispatch] = useReducer(captureReducer, initialCapture);
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [clock, setClock] = useState<Clock | null>(null);
  const [stepPending, setStepPending] = useState(false);
  const [introError, setIntroError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const collectorRef = useRef<MetaCollector | null>(null);
  const activeRef = useRef(false); // capture session running (not idle/done)
  const lostRef = useRef(false); // stream ended mid-session and must be reopened
  const [restartTick, setRestartTick] = useState(0);

  useEffect(() => {
    const c = createMetaCollector();
    collectorRef.current = c;
    return () => {
      c.dispose();
      stopStream(streamRef.current);
      streamRef.current = null;
    };
  }, []);

  const openCamera = useCallback(async (restart: boolean) => {
    try {
      stopStream(streamRef.current);
      const stream = await openRearCamera();
      streamRef.current = stream;
      const track = stream.getVideoTracks()[0] ?? null;
      collectorRef.current?.setTrack(track);
      track?.addEventListener("ended", () => {
        if (streamRef.current !== stream) return;
        // iOS ends the track when backgrounded; the effect below reopens it once visible again.
        lostRef.current = true;
        dispatch({ type: "STREAM_ENDED" });
        setRestartTick((n) => n + 1);
      });
      if (restart) collectorRef.current?.onRestart();
      await attachStream(videoRef.current!, stream);
      dispatch({ type: "STREAM_READY" });
    } catch (e) {
      dispatch({ type: "STREAM_FAILED", reason: classifyCameraError(e), message: "Camera đang bận hoặc chưa sẵn sàng. Đóng ứng dụng khác đang dùng camera rồi thử lại." });
    }
  }, []);

  useEffect(() => {
    const onVis = () => {
      const track = streamRef.current?.getVideoTracks()[0];
      if (document.visibilityState !== "visible" || !activeRef.current) return;
      if (!track || track.readyState === "ended") {
        lostRef.current = true;
        dispatch({ type: "STREAM_ENDED" });
      }
      setRestartTick((n) => n + 1);
    };
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  useEffect(() => {
    if (lostRef.current && activeRef.current && document.visibilityState === "visible") {
      lostRef.current = false;
      void openCamera(true);
    }
  }, [restartTick, openCamera]);

  const endSession = useCallback(
    (message: string | null) => {
      activeRef.current = false;
      stopStream(streamRef.current);
      streamRef.current = null;
      setChallengeId(null);
      setIntroError(message);
      dispatch({ type: "STREAM_FAILED", reason: null, message: message ?? "" });
      void qc.invalidateQueries({ queryKey: qk.buyerRequest(requestCode) });
    },
    [qc, requestCode],
  );

  const loadStep = useCallback(
    async (cid: string) => {
      setStepPending(true);
      try {
        const step = await nextStepCall(cid);
        setClock(createServerClock(step.serverNow));
        collectorRef.current?.markStepShown();
        dispatch({ type: "STEP_LOADED", step });
      } catch (e) {
        if (e instanceof ApiError && e.code === "CHALLENGE_EXPIRED") endSession("Phiên chụp đã hết hạn.");
        else if (e instanceof ApiError && e.code === "INVALID_STATE") {
          activeRef.current = false;
          stopStream(streamRef.current);
          navigate(`/r/${requestCode}`, { replace: true });
        } else endSession(errorMessageVi(e));
      } finally {
        setStepPending(false);
      }
    },
    [endSession, navigate, requestCode],
  );

  const onStart = async () => {
    if (state.phase !== "idle" || start.isPending || !request.data) return;
    setIntroError(null);
    activeRef.current = true;
    dispatch({ type: "START" });
    void openCamera(false); // inside the user gesture (iOS)
    try {
      const cid = request.data.activeChallengeId ?? (await start.mutateAsync()).challengeId;
      setChallengeId(cid);
      await loadStep(cid);
    } catch (e) {
      endSession(errorMessageVi(e));
    }
  };

  const onCapture = async () => {
    const video = videoRef.current;
    const step = state.step;
    if (state.phase !== "live" || !video || !step) return;
    dispatch({ type: "CAPTURE" });
    let blob: Blob;
    try {
      blob = await captureJpeg(video, 1280, config.data?.maxUploadBytes ?? 2_097_152);
    } catch {
      dispatch({ type: "CAPTURE_FAILED", message: "Chưa chụp được ảnh. Giữ máy yên rồi thử lại." });
      return;
    }
    dispatch({ type: "ENCODED" });
    try {
      const result = await uploadFrameCall(step.stepId, blob, collectorRef.current!.snapshot());
      dispatch({ type: "UPLOAD_DONE", result });
    } catch (e) {
      if (e instanceof ApiError && e.code === "CHALLENGE_EXPIRED") endSession("Phiên chụp đã hết hạn.");
      else dispatch({ type: "UPLOAD_FAILED", message: `${errorMessageVi(e)} Ảnh chưa được tính, hãy chụp lại.` });
    }
  };

  const onNext = () => {
    if (!state.result || !challengeId) return;
    if (state.result.next === "challenge_completed") {
      activeRef.current = false;
      dispatch({ type: "COMPLETED" });
      stopStream(streamRef.current);
      void qc.invalidateQueries({ queryKey: qk.buyerRequest(requestCode) });
      navigate(`/r/${requestCode}`, { replace: true });
      return;
    }
    void loadStep(challengeId);
  };

  if (request.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (request.isError) return <Alert tone="error">{errorMessageVi(request.error)}</Alert>;
  const canCapture = request.data.buyerStatus === "in_progress" || request.data.buyerStatus === "reshoot_requested";
  if (state.phase === "idle" && !canCapture) return <Navigate to={`/r/${requestCode}`} replace />;
  if (state.phase === "unavailable" && state.unavailable) return <HandoffQr reason={state.unavailable} />;

  const step = state.step;
  const active = state.phase !== "idle";
  return (
    <>
      {!active && (
        <CaptureIntro request={request.data} onStart={onStart} pending={start.isPending} error={introError ?? state.error} />
      )}
      <section className={cn("mx-auto flex max-w-lg flex-col gap-3", !active && "hidden")} aria-label="Màn hình chụp">
        {step && (
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between text-sm text-slate-600">
              <span>
                Nhịp {step.index + 1}/{STEP_COUNT} · Lần {step.attemptNo}/2
              </span>
              {clock && state.phase !== "result" && <Countdown deadlineAt={step.deadlineAt} clock={clock} />}
            </div>
            <p className="text-lg font-semibold leading-snug" data-testid="step-instruction">
              {step.instructionVi}
            </p>
            {step.params.code && (
              <p className="text-center font-mono text-4xl font-bold tracking-[0.3em]" data-testid="step-code">
                {step.params.code}
              </p>
            )}
          </div>
        )}
        <div className="relative overflow-hidden rounded-lg bg-black">
          <video ref={videoRef} playsInline muted autoPlay className="aspect-[3/4] w-full object-cover" />
          {(state.phase === "starting" || stepPending) && (
            <div className="absolute inset-0 flex items-center justify-center text-sm text-white">Đang mở camera…</div>
          )}
          {state.phase === "uploading" && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/50 text-sm text-white">Đang kiểm tra ảnh…</div>
          )}
        </div>
        {state.error && <Alert tone="error">{state.error}</Alert>}
        {state.phase === "result" && state.result ? (
          <ResultPanel result={state.result} onNext={onNext} pending={stepPending} />
        ) : (
          <Button size="lg" className="h-14 text-lg" onClick={onCapture} disabled={state.phase !== "live"}>
            {state.phase === "capturing" || state.phase === "uploading" ? "Đang gửi…" : "Chụp"}
          </Button>
        )}
      </section>
    </>
  );
}
