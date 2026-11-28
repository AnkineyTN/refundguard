import { useParams } from "react-router";
import type { S } from "@/api/client";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { SignalBar } from "@/components/SignalBar";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { REASON_VI } from "@/lib/labels";
import { DEFECT_VI, formatDateTime, OUTCOME_VI, STATUS_VI, STEP_KIND_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useSellerRequest } from "@/queries/seller";
import { DecisionPanel } from "./DecisionPanel";
import { FrameImage } from "./FrameImage";

const OUTCOME_TONE = { pass: "success", fail: "danger", unclear: "warning", late: "secondary" } as const;

function paramsText(p: S<"SellerFrame">["params"]): string {
  if (p.code) return `mã ${p.code}`;
  if (p.fingers) return `${p.fingers} ngón`;
  if (p.side) return `mặt ${p.side}`;
  return "";
}

function scrollToFrame(frameId: string) {
  const el = document.getElementById(`frame-${frameId}`);
  el?.scrollIntoView({ behavior: "smooth", block: "center" });
  el?.classList.add("ring-4", "ring-sky-400");
  setTimeout(() => el?.classList.remove("ring-4", "ring-sky-400"), 1500);
}

/** W-23: verdict (snake_case, unchanged from the contract), frames by frameId, the seller's decision. */
export default function VerdictPage() {
  const { id = "" } = useParams();
  const q = useSellerRequest(id);
  if (q.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (q.isError) return <Alert tone="error">{errorMessageVi(q.error)}</Alert>;
  const d = q.data;
  const v = d.verdict;
  const refetch = () => void q.refetch();
  const challenges = [...d.challenges].reverse(); // latest first

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div className="flex min-w-0 flex-col gap-4">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="font-mono">{d.code}</CardTitle>
              <Badge variant="secondary">{STATUS_VI[d.status]}</Badge>
              {v && <LabelBadge label={v.label} score={v.score} />}
              {v?.low_confidence && <Badge variant="outline">Độ tin cậy thấp</Badge>}
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            {d.batchAlert && (
              <Alert tone="warning">
                Có thể lỗi theo lô · {d.batchAlert.requestCount} hồ sơ/7 ngày ({d.batchAlert.requestCodes.join(", ")})
              </Alert>
            )}
            <div className="grid gap-1 sm:grid-cols-2">
              <p>
                Đơn <span className="font-medium">{d.orderCode}</span> · {d.buyerEmail}{" "}
                {!d.buyerInputVerified && <Badge variant="warning">Chưa xác minh</Badge>}
              </p>
              <p>Tạo lúc {formatDateTime(d.createdAt)}</p>
              <p>
                {d.product.name} ({d.product.sku}) · {REASON_VI[d.reason]}
              </p>
            </div>
            {d.description && <p className="rounded bg-slate-50 p-2 italic">"{d.description}"</p>}
            {v && (
              <>
                <p className="font-medium">{v.summary_vi}</p>
                <p>
                  Lỗi AI thấy: {DEFECT_VI[v.defect.type]}
                  {v.defect.location_vi && ` · ${v.defect.location_vi}`}
                  {v.defect.description_vi && ` — ${v.defect.description_vi}`}
                </p>
                {v.hard_rules.length > 0 && (
                  <ul className="flex flex-col gap-1" data-testid="hard-rules">
                    {v.hard_rules.map((h) => (
                      <li key={h.code} className="rounded border border-red-200 bg-red-50 px-2 py-1 text-red-800">
                        <span className="font-mono text-xs">{h.code}</span> — {h.message_vi}
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
            {!v && d.status === "analyzing" && <Alert tone="info">Đang phân tích ảnh…</Alert>}
            <DecisionPanel detail={d} />
            {(d.status === "accepted" || d.status === "rejected" || d.status === "reshoot_requested") && (
              <Alert tone="success">Đã quyết định: {STATUS_VI[d.status]}.</Alert>
            )}
          </CardContent>
        </Card>

        {v && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">6 tín hiệu (AI gợi ý, bạn quyết định)</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2 sm:grid-cols-2">
              {v.signals.map((s) => (
                <SignalBar key={s.key} signal={s} weakest={s.key === v.weakest_signal} onRef={scrollToFrame} />
              ))}
            </CardContent>
          </Card>
        )}

        {challenges.map((c) => (
          <Card key={c.attemptNo}>
            <CardHeader>
              <CardTitle className="text-base">
                Lượt chụp {c.attemptNo} · {c.status === "completed" ? "hoàn tất" : c.status === "expired" ? "hết hạn" : "đang chụp"}
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {c.steps.map((st) => (
                <div key={st.index} className="flex flex-col gap-1">
                  <p className="text-sm font-medium">
                    Nhịp {st.index + 1}: {STEP_KIND_VI[st.kind]}{" "}
                    <Badge variant={st.status === "passed" ? "success" : st.status === "failed" ? "danger" : "secondary"}>{st.status}</Badge>
                  </p>
                  <div className="flex gap-2 overflow-x-auto pb-1">
                    {st.frames.map((f) => (
                      <figure key={f.frameId} id={`frame-${f.frameId}`} className="w-36 shrink-0 rounded-md transition-shadow">
                        {f.url ? (
                          <FrameImage src={f.url} alt={`Nhịp ${st.index + 1} lần ${f.attemptNo}`} onExpired={refetch} className="aspect-[3/4] w-36 rounded-md object-cover" />
                        ) : (
                          <div className="flex aspect-[3/4] w-36 items-center justify-center rounded-md bg-slate-100 text-xs text-slate-500">Không có ảnh</div>
                        )}
                        <figcaption className="mt-1 flex flex-wrap items-center gap-1 text-xs text-slate-600">
                          <Badge variant={OUTCOME_TONE[f.outcome]}>{OUTCOME_VI[f.outcome]}</Badge>
                          lần {f.attemptNo} {paramsText(f.params)}
                        </figcaption>
                      </figure>
                    ))}
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        ))}
      </div>

      <aside className="lg:sticky lg:top-4 lg:self-start">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ảnh chuẩn</CardTitle>
            {d.product.referenceSource === "post_claim" && <Badge variant="warning">Ảnh chuẩn up sau khiếu nại</Badge>}
          </CardHeader>
          <CardContent>
            {d.product.referenceImages.length === 0 ? (
              <p className="text-sm text-slate-500">Sản phẩm chưa có ảnh chuẩn.</p>
            ) : (
              <div className={cn("grid grid-cols-3 gap-2 lg:grid-cols-2")}>
                {d.product.referenceImages.map((img) => (
                  <FrameImage key={img.url} src={img.url} alt="Ảnh chuẩn" onExpired={refetch} className="aspect-square w-full rounded-md object-cover" />
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </aside>
    </div>
  );
}
