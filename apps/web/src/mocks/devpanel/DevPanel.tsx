import { useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { getState, mockNow, reset, subscribe, updateSettings } from "../store";
import { SCENARIOS, type Scenario } from "../store/state";

const FAST = { checkLatencyMs: [300, 500] as [number, number], verdictLatencyMs: [2000, 3000] as [number, number] };
const NORMAL = { checkLatencyMs: [2000, 3000] as [number, number], verdictLatencyMs: [20000, 30000] as [number, number] };

/** Floating mock controls: scenario, latency, clock skip, reset, last CaptureMeta. Mock builds only. */
export default function DevPanel() {
  const [open, setOpen] = useState(false);
  const s = useSyncExternalStore(subscribe, getState);
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries();
  const fast = s.settings.checkLatencyMs[1] <= 500;
  const offsetMin = Math.round(s.settings.clockOffsetMs / 60000);
  const skip = (ms: number) => {
    updateSettings({ clockOffsetMs: ms === 0 ? 0 : s.settings.clockOffsetMs + ms });
    refresh();
  };

  return (
    <div className="fixed bottom-7 right-2 z-50 text-xs">
      {open ? (
        <div className="flex max-h-[70dvh] w-72 flex-col gap-2 overflow-y-auto rounded-lg border border-slate-300 bg-white p-3 shadow-xl">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Mock dev panel</span>
            <button className="px-2 text-base" onClick={() => setOpen(false)} aria-label="Đóng">
              ×
            </button>
          </div>
          <label className="flex flex-col gap-1">
            Kịch bản
            <select
              className="rounded border p-1"
              value={s.settings.scenario}
              onChange={(e) => updateSettings({ scenario: e.target.value as Scenario })}
            >
              {SCENARIOS.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={fast} onChange={(e) => updateSettings(e.target.checked ? FAST : NORMAL)} />
            Độ trễ nhanh (chấm 0,3–0,5 s; kết luận 2–3 s)
          </label>
          <div className="flex flex-col gap-1">
            <span>
              Giờ mock: {new Date(mockNow(s)).toLocaleTimeString("vi-VN")} ({offsetMin >= 0 ? "+" : ""}
              {offsetMin} phút)
            </span>
            <div className="flex gap-1">
              <button className="rounded border px-2 py-1" onClick={() => skip(60_000)}>
                +1 phút
              </button>
              <button className="rounded border px-2 py-1" onClick={() => skip(16 * 60_000)}>
                +16 phút
              </button>
              <button className="rounded border px-2 py-1" onClick={() => skip(0)}>
                Đặt lại giờ
              </button>
            </div>
          </div>
          <button
            className="rounded bg-red-600 px-2 py-1 text-white"
            onClick={async () => {
              if (!confirm("Xóa toàn bộ dữ liệu demo trên trình duyệt này?")) return;
              await reset();
              localStorage.removeItem("rg.trackingLinks");
              qc.clear();
              location.assign("/");
            }}
          >
            Đặt lại dữ liệu demo
          </button>
          <details>
            <summary className="cursor-pointer">Last CaptureMeta</summary>
            <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-slate-100 p-1" data-testid="last-capture-meta">
              {s.lastCaptureMeta ? JSON.stringify(s.lastCaptureMeta, null, 1) : "—"}
            </pre>
          </details>
          <span className="text-slate-500">
            {s.requests.length} hồ sơ · {s.frames.length} khung hình
          </span>
        </div>
      ) : (
        <button
          className="h-10 w-10 rounded-full bg-slate-900 text-lg text-white shadow-lg"
          onClick={() => setOpen(true)}
          aria-label="Mở mock dev panel"
        >
          ⚙
        </button>
      )}
    </div>
  );
}
