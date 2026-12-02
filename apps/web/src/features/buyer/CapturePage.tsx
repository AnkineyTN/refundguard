import { useQueryClient } from "@tanstack/react-query";
import { ImagePlus, RotateCw, Scan, ZoomIn, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { api } from "@/api/http";
import { putFrame, uploadFailedVi, UploadError } from "@/api/upload";
import { captureBurst } from "@/camera/burst";
import { captureReducer, initialCapture, type EndReason } from "@/camera/captureMachine";
import { routeForError } from "@/camera/errorRoute";
import { captureJpeg } from "@/camera/encode";
import { createMetaCollector, type MetaCollector } from "@/camera/metaCollector";
import { attachStream, openRearCamera, stopStream } from "@/camera/stream";
import { classifyCameraError } from "@/camera/support";
import { Countdown } from "@/components/Countdown";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { createServerClock, type Clock } from "@/lib/time";
import { cn } from "@/lib/utils";
import { buyerKeys, useBuyerSession } from "@/queries/buyer";
import { AssessmentWait } from "./AssessmentWait";
import { CameraGate } from "./CameraGate";
import { claimedFrom, type ClaimedState } from "./claimed";
import { CaptureIntro } from "./CaptureIntro";
import { ExtraIntro } from "./ExtraIntro";
import { HandoffQr } from "./HandoffQr";
import { ResultPanel } from "./ResultPanel";

const FRAMES_PER_BEAT = 3;
const FRAME_GAP_MS = 400;

const ROLE_VI = { overview: "Toàn cảnh", closeup: "Cận cảnh", rotate: "Đổi góc", extra: "Chụp thêm" } as const;

/** Small illustration of each beat role, shown next to its name. */
const ROLE_ICON: Record<keyof typeof ROLE_VI, LucideIcon> = { overview: Scan, closeup: ZoomIn, rotate: RotateCw, extra: ImagePlus };

const END_VI: Record<EndReason, string> = {
  moved: "Phiên chụp đã chuyển sang điện thoại khác.",
  expired: "Phiên chụp đã hết hạn (30 phút). Bạn mở lại link của shop để gửi yêu cầu mới.",
  complete: "Bạn đã chụp xong.",
  other: "Không tiếp tục được phiên chụp.",
};

function endReasonOf(e: unknown): EndReason | null {
  const r = routeForError(e);
  return r === "done" ? "complete" : r;
}

/**
 * W-13 → W-14: the server's beats (ceil(n/4) + n + 1 for n items), 3 frames each, straight from the live camera
 * (no file input: AGENTS rule). The web app never computes the beat list itself.
 */
function CaptureScreen() {
  const navigate = useNavigate();
  const routerState = useLocation().state as unknown;
  const claimed = useMemo(() => claimedFrom(routerState), [routerState]);
  /** Router state for /done: what was just sent, and that it was photographed. */
  const doneState = useMemo<ClaimedState>(() => ({ claimed, captured: true }), [claimed]);
  const session = useBuyerSession();
  const qc = useQueryClient();
  const [state, dispatch] = useReducer(captureReducer, initialCapture);
  /** (P1) The first beats are done: wait for the assessment until the session leaves "open". */
  const [waiting, setWaiting] = useState(false);
  /** (P1) First index and count of the extra beats, fixed when the extra phase starts ("Chụp thêm i/k"). */
  const [extraSpan, setExtraSpan] = useState<{ first: number; total: number } | null>(null);
  const sessionData = session.data;
  useEffect(() => {
    if (sessionData?.status !== "extra_pending" || state.phase !== "idle") return;
    const total = Math.max(1, sessionData.extra_items?.length ?? 1);
    const first = sessionData.beats.length - total + 1;
    setExtraSpan((cur) => (cur?.first === first && cur.total === total ? cur : { first, total }));
  }, [sessionData, state.phase]);
  const [clock, setClock] = useState<Clock | null>(null);
  const [loadingBeat, setLoadingBeat] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const collectorRef = useRef<MetaCollector | null>(null);
  const activeRef = useRef(false);
  const lostRef = useRef(false);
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
        lostRef.current = true; // iOS ends the track in the background; reopened once visible
        dispatch({ type: "STREAM_ENDED" });
        setRestartTick((n) => n + 1);
      });
      if (restart) collectorRef.current?.onRestart();
      await attachStream(videoRef.current!, stream);
      dispatch({ type: "STREAM_READY" });
    } catch (e) {
      dispatch({
        type: "STREAM_FAILED",
        reason: classifyCameraError(e),
        message: "Camera đang bận hoặc chưa sẵn sàng. Đóng ứng dụng khác đang dùng camera rồi thử lại.",
      });
    }
  }, []);

  useEffect(() => {
    const onVis = () => {
      if (document.visibilityState !== "visible" || !activeRef.current) return;
      const track = streamRef.current?.getVideoTracks()[0];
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

  const end = useCallback((reason: EndReason, message?: string) => {
    activeRef.current = false;
    stopStream(streamRef.current);
    streamRef.current = null;
    dispatch({ type: "ENDED", reason, message });
  }, []);

  /** Server releases a beat only once the camera runs (camera_ready: true). */
  const loadBeat = useCallback(async () => {
    setLoadingBeat(true);
    try {
      const beat = await api("buyer.nextBeat", { body: { camera_ready: true } });
      setClock(createServerClock(beat.server_now));
      collectorRef.current?.markBeatShown();
      dispatch({ type: "BEAT_LOADED", beat });
    } catch (e) {
      const reason = endReasonOf(e);
      if (reason === "complete") navigate("/done", { replace: true, state: doneState });
      else if (reason) end(reason, errorMessageVi(e));
      else dispatch({ type: "FAILED", message: errorMessageVi(e) });
    } finally {
      setLoadingBeat(false);
    }
  }, [end, navigate, doneState]);

  useEffect(() => {
    if (state.phase === "starting" && state.streamReady && !state.beat && !loadingBeat) void loadBeat();
  }, [state.phase, state.streamReady, state.beat, loadingBeat, loadBeat]);

  const onStart = () => {
    if (state.phase !== "idle") return;
    activeRef.current = true;
    dispatch({ type: "START" });
    void openCamera(false); // inside the user gesture (iOS)
  };

  const onCapture = async () => {
    const video = videoRef.current;
    const beat = state.beat;
    if (state.phase !== "live" || !video || !beat) return;
    dispatch({ type: "CAPTURE" });
    let burst: { frames: Blob[]; times: string[] };
    try {
      burst = await captureBurst({ count: FRAMES_PER_BEAT, gapMs: FRAME_GAP_MS, grab: () => captureJpeg(video) });
    } catch {
      dispatch({ type: "FAILED", message: "Chưa chụp được ảnh. Giữ máy yên rồi thử lại." });
      return;
    }
    dispatch({ type: "FRAMES_READY" });
    try {
      const urls = await api("buyer.uploadUrls", { params: { index: beat.index } });
      await Promise.all(urls.frames.map((f) => putFrame(f.upload_url, burst.frames[f.frame_index]!)));
      dispatch({ type: "UPLOADED" });
      const result = await api("buyer.completeBeat", {
        params: { index: beat.index },
        body: { attempt: urls.attempt, capture_meta: collectorRef.current!.snapshot(burst.times) },
      });
      dispatch({ type: "CHECKED", result });
    } catch (e) {
      const route = routeForError(e);
      if (route === "done") {
        activeRef.current = false;
        stopStream(streamRef.current);
        return navigate("/done", { replace: true, state: doneState });
      }
      if (route) return end(route, errorMessageVi(e));
      if (isApiError(e, "beat_closed") || (e instanceof UploadError && e.kind === "expired")) {
        // Past deadline + 5 s: the next beats/next records the attempt as late and moves on.
        dispatch({ type: "BEAT_EXPIRED", message: "Đã quá thời gian cho nhịp này." });
        return void loadBeat();
      }
      console.warn("[capture] beat failed", e);
      const message =
        e instanceof UploadError
          ? e.kind === "network"
            ? "Mất kết nối. Kiểm tra mạng rồi chụp lại nhịp này."
            : uploadFailedVi(e)
          : `${errorMessageVi(e)} Hãy chụp lại.`;
      dispatch({ type: "FAILED", message });
    }
  };

  const toDone = useCallback(() => navigate("/done", { replace: true, state: doneState }), [navigate, doneState]);
  const refetchSession = useCallback(() => void session.refetch(), [session]);

  const onNext = () => {
    if (!state.result) return;
    if (state.result.next === "done") {
      activeRef.current = false;
      stopStream(streamRef.current);
      streamRef.current = null;
      if (state.beat?.role === "extra") {
        dispatch({ type: "COMPLETED" });
        toDone();
        return;
      }
      // (P1) The session goes on to assessing, then extra_pending or complete; with P1 off it is complete at once.
      dispatch({ type: "RESET" });
      setWaiting(true);
      void qc.invalidateQueries({ queryKey: buyerKeys.session });
      return;
    }
    dispatch({ type: "REQUEST_BEAT" });
    void loadBeat();
  };

  if (session.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  // Past the first beats the request is already sent: an error while waiting (or when the extra beat timer ends) goes to /done.
  // The query keeps the last good data after a failed refetch, so its status is still readable here.
  const pastFirstBeats = waiting || session.data?.status === "assessing" || session.data?.status === "extra_pending";
  if (session.isError && pastFirstBeats) return <Navigate to="/done" replace state={doneState} />;
  if (session.isError) {
    const reason = endReasonOf(session.error);
    return (
      <div className="mx-auto flex max-w-md flex-col gap-3">
        <Alert tone="error">{reason ? END_VI[reason] : errorMessageVi(session.error)}</Alert>
        <Link to="/" className="text-center text-sm underline">
          Về trang chủ
        </Link>
      </div>
    );
  }
  const status = session.data.status;
  if (status === "complete" || status === "expired") return <Navigate to="/done" replace state={doneState} />;
  if (state.phase === "unavailable" && state.unavailable) return <HandoffQr reason={state.unavailable} />;
  if (state.phase === "ended" && state.ended) return <Alert tone="error">{END_VI[state.ended]}</Alert>;
  if (status === "assessing" || (waiting && status === "open")) return <AssessmentWait onGiveUp={toDone} />;

  const beat = state.beat;
  const active = state.phase !== "idle";
  const extraPhase = status === "extra_pending";
  const resuming = session.data.beats.some((b) => b.status !== "pending");
  const beatCount = session.data.beats.length;
  const progress =
    beat?.role === "extra" && extraSpan
      ? { label: `Chụp thêm ${beat.index - extraSpan.first + 1}/${extraSpan.total}`, done: (beat.index - extraSpan.first) / extraSpan.total }
      : beat
        ? { label: `Nhịp ${beat.index}/${beatCount}`, done: (beat.index - 1) / beatCount }
        : null;
  const RoleIcon = beat ? ROLE_ICON[beat.role] : null;
  /** Closeup and rotate beats of a product bought in quantity: one unit is enough (docs/11-ui-changes.md §4.2). The quantities come from the server, so they survive a move to the phone. */
  const reminderFor =
    beat && (beat.role === "closeup" || beat.role === "rotate") ? beat.item_labels.filter((_, i) => (beat.item_quantities[i] ?? 1) > 1) : [];
  return (
    <>
      {!active &&
        (extraPhase ? (
          <ExtraIntro session={session.data} onStart={onStart} onExpire={refetchSession} error={state.error} />
        ) : (
          <CaptureIntro claimed={claimed} items={session.data.items} beats={beatCount} onStart={onStart} pending={false} error={state.error} resuming={resuming} />
        ))}
      <section className={cn("mx-auto flex max-w-lg flex-col gap-2.5 sm:gap-3", !active && "hidden")} aria-label="Màn hình chụp">
        {beat && (
          <div className="flex flex-col gap-1.5 sm:gap-2">
            <div className="flex items-center justify-between text-xs text-slate-600 sm:text-sm dark:text-slate-400">
              <span className="font-medium">
                {progress?.label} · Lần {beat.attempt}/{beat.max_attempts}
              </span>
              {clock && state.phase === "live" && <Countdown deadlineAt={beat.deadline_at} clock={clock} />}
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" aria-hidden>
              <div
                className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500 transition-all duration-300"
                style={{ width: `${Math.max(8, (progress?.done ?? 0) * 100)}%` }}
              />
            </div>
            <p
              className="rounded-xl border border-indigo-200/70 bg-indigo-50/90 px-3 py-1.5 text-sm text-indigo-950 sm:px-3.5 sm:py-2 sm:text-base dark:border-indigo-800/60 dark:bg-indigo-950/60 dark:text-indigo-100"
              data-testid="beat-items"
            >
              <span className="font-semibold">
                {RoleIcon && <RoleIcon className="mr-1 inline size-4 align-[-2px]" aria-hidden data-testid={`role-icon-${beat.role}`} />}
                {ROLE_VI[beat.role]} {beat.item_labels.length > 1 ? `${beat.item_labels.length} sản phẩm` : "sản phẩm"}:
              </span>{" "}
              {beat.item_labels.join(", ")}
            </p>
            <p className="text-base font-semibold leading-snug text-slate-900 sm:text-lg dark:text-slate-50" data-testid="beat-instruction">
              {beat.instruction_vi}
            </p>
          </div>
        )}
        <div className="relative overflow-hidden rounded-2xl border-2 border-slate-200 bg-black shadow-lg dark:border-slate-800">
          <video ref={videoRef} playsInline muted autoPlay className="aspect-[3/4] max-h-[50dvh] w-full object-cover sm:max-h-[58dvh]" />
          <div aria-hidden className="pointer-events-none absolute inset-4">
            <span className="absolute top-0 left-0 size-5 rounded-tl-lg border-t-2 border-l-2 border-white/70" />
            <span className="absolute top-0 right-0 size-5 rounded-tr-lg border-t-2 border-r-2 border-white/70" />
            <span className="absolute bottom-0 left-0 size-5 rounded-bl-lg border-b-2 border-l-2 border-white/70" />
            <span className="absolute right-0 bottom-0 size-5 rounded-br-lg border-r-2 border-b-2 border-white/70" />
          </div>
          {reminderFor.length > 0 && state.phase !== "result" && (
            <p className="absolute inset-x-0 top-0 bg-black/65 px-3 py-2 text-center text-sm font-medium text-white backdrop-blur-xs" data-testid="beat-reminder">
              {reminderFor.map((name) => `Chụp 1 chiếc ${name} bị lỗi`).join(". ")}
            </p>
          )}
          {(state.phase === "starting" || state.phase === "issuing" || loadingBeat) && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/50 text-sm font-medium text-white backdrop-blur-xs">Đang chuẩn bị nhịp…</div>
          )}
          {state.phase === "capturing" && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/35 text-sm font-medium text-white backdrop-blur-[2px]">Đang chụp 3 khung hình…</div>
          )}
          {(state.phase === "uploading" || state.phase === "checking") && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/55 text-sm font-medium text-white backdrop-blur-xs">Đang kiểm tra…</div>
          )}
        </div>
        {state.error && <Alert tone="error">{state.error}</Alert>}
        {state.phase === "result" && state.result ? (
          <ResultPanel result={state.result} onNext={onNext} pending={loadingBeat} />
        ) : (
          <Button size="lg" className="h-14 text-lg" onClick={onCapture} disabled={state.phase !== "live" || loadingBeat}>
            {state.phase === "capturing" || state.phase === "uploading" || state.phase === "checking" ? "Đang gửi…" : "Chụp"}
          </Button>
        )}
      </section>
    </>
  );
}

export default function CapturePage() {
  return (
    <CameraGate>
      <CaptureScreen />
    </CameraGate>
  );
}
