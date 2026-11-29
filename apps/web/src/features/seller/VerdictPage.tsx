import type { ImageSlot } from "@refundguard/contracts/types";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { GridImage } from "@/components/GridImage";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { useDecide, useDeleteFrames, useReopen, useRequestDetail } from "@/queries/seller";
import { DecisionPanel } from "./DecisionPanel";
import { VerdictSummary } from "./VerdictSummary";

const SLOT_VI = (s: string) => s.replace("beat_", "Nhịp ").replace("reference_", "Ảnh gốc ");
const OUTCOME_VI = { pass: "Đạt", fail: "Không đạt", unclear: "Chưa rõ", late: "Quá hạn" } as const;

/** Verdict page: evidence with a 4×4 grid next to reference photos, 6 signals, decision, reopen, delete frames, log. */
export default function VerdictPage() {
  const { id = "" } = useParams();
  const q = useRequestDetail(id);
  const decide = useDecide(id);
  const reopen = useReopen(id);
  const del = useDeleteFrames(id);
  const [focus, setFocus] = useState<{ image: string; cell: string } | null>(null);
  if (q.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (q.isError) return <Alert tone="error">{errorMessageVi(q.error)}</Alert>;
  const d = q.data;
  const cellsFor = (slot: ImageSlot) =>
    focus ? (focus.image === slot ? [focus.cell] : []) : (d.verdict?.signals.flatMap((s) => s.grid_refs.filter((g) => g.image === slot).map((g) => g.cell)) ?? []);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
      <div className="flex flex-col gap-4">
        <Link to="/seller/requests" className="text-sm underline">
          ← Hộp yêu cầu
        </Link>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Đơn {d.order.order_code} · {d.product.name}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            <p>
              <span className="text-slate-500">Người mua:</span> {d.buyer.full_name} · {d.buyer.phone}
            </p>
            <p>
              <span className="text-slate-500">Lời khiếu nại:</span> {d.complaint_text}
            </p>
            <p className="text-slate-500">Trạng thái: {REQUEST_STATUS_VI[d.status]}</p>
          </CardContent>
        </Card>
        {d.evidence_images.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Ảnh căn cứ</CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {d.evidence_images.map((e) => (
                <figure key={e.slot} className="flex flex-col gap-1">
                  <GridImage url={e.url} alt={SLOT_VI(e.slot)} highlightedCells={cellsFor(e.slot)} className="aspect-[3/4]" />
                  <figcaption className="text-xs text-slate-600">{SLOT_VI(e.slot)}</figcaption>
                </figure>
              ))}
            </CardContent>
          </Card>
        )}
        {d.capture.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Các nhịp đã chụp</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              {d.frames_deleted && <Alert tone="info">Khung hình đã được xoá.</Alert>}
              {d.capture.map((b) => (
                <div key={b.index} className="flex flex-col gap-1">
                  <p className="font-medium">Nhịp {b.index}</p>
                  {b.attempts.map((a) => (
                    <div key={a.attempt} className="flex flex-col gap-1 rounded border border-slate-100 p-2">
                      <p>
                        Lần {a.attempt}: {a.instruction_vi} <strong>{a.outcome ? OUTCOME_VI[a.outcome] : "Đang chụp"}</strong>
                      </p>
                      {a.hint_vi && <p className="text-xs text-slate-500">{a.hint_vi}</p>}
                      <div className="flex gap-1">
                        {a.frames.map((f) => (
                          <img key={f.frame_index} src={f.url} alt={`Nhịp ${b.index} lần ${a.attempt} khung ${f.frame_index + 1}`} className="size-20 rounded object-cover" />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </CardContent>
          </Card>
        )}
      </div>
      <div className="flex flex-col gap-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Kết luận của AI (gợi ý)</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <VerdictSummary detail={d} onRef={(image, cell) => setFocus(focus?.image === image && focus.cell === cell ? null : { image, cell })} />
            <DecisionPanel key={d.decision?.decided_at ?? "none"} detail={d} onDecide={(b) => decide.mutate(b)} pending={decide.isPending} error={decide.error} />
          </CardContent>
        </Card>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" disabled={d.status === "reopened" || reopen.isPending} onClick={() => reopen.mutate()}>
            Mở lại yêu cầu
          </Button>
          <Button variant="outline" disabled={d.frames_deleted || del.isPending} onClick={() => del.mutate()}>
            Xoá khung hình
          </Button>
        </div>
        {(reopen.isError || del.isError) && <Alert tone="error">{errorMessageVi(reopen.error ?? del.error)}</Alert>}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Nhật ký</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="flex flex-col gap-1 text-xs text-slate-600">
              {d.log.map((l, i) => (
                <li key={i}>
                  <span className="tabular-nums">{new Date(l.at).toLocaleTimeString("vi-VN")}</span> · {l.detail_vi}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
