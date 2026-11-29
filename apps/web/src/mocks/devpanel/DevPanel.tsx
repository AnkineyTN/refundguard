import { useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { getState, resetStore, subscribe, updateSettings } from "../store";
import { SCENARIO_VI, SCENARIOS, type Scenario } from "../store/state";

/** Mock-only controls: forced scenario, latency, reset. Shown as a ⚙ button. */
export default function DevPanel() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const settings = useSyncExternalStore(subscribe, () => getState().settings);
  return (
    <div className="fixed bottom-8 right-3 z-50 flex flex-col items-end gap-2">
      {open && (
        <div className="w-72 rounded-lg border border-slate-200 bg-white p-3 text-sm shadow-xl">
          <p className="mb-2 font-medium">Bảng thử (chỉ bản mock)</p>
          <label className="flex flex-col gap-1">
            Kịch bản
            <select
              className="rounded border border-slate-300 p-1"
              value={settings.scenario}
              onChange={(e) => updateSettings({ scenario: e.target.value as Scenario })}
            >
              {SCENARIOS.map((s) => (
                <option key={s} value={s}>
                  {SCENARIO_VI[s]}
                </option>
              ))}
            </select>
          </label>
          <label className="mt-2 flex items-center gap-2">
            <input type="checkbox" checked={settings.latency === "fast"} onChange={(e) => updateSettings({ latency: e.target.checked ? "fast" : "normal" })} />
            Phản hồi nhanh (bỏ độ trễ của AI)
          </label>
          <p className="mt-2 text-xs text-slate-500">Kịch bản áp dụng cho yêu cầu gửi sau khi chọn.</p>
          <button
            className="mt-2 w-full rounded bg-slate-900 px-2 py-1 text-white"
            onClick={() => {
              resetStore();
              qc.clear();
              location.reload();
            }}
          >
            Xoá dữ liệu demo
          </button>
        </div>
      )}
      <button aria-label="Bảng thử" className="size-10 rounded-full bg-slate-900 text-lg text-white shadow-lg" onClick={() => setOpen((o) => !o)}>
        ⚙
      </button>
    </div>
  );
}
