import type { RequestDetail, RequestItemView } from "@refundguard/contracts/types";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { GridImage } from "@/components/GridImage";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatVnd, lineLabel } from "@/lib/items";
import { LabelBadge } from "@/components/LabelBadge";
import { BEAT_ROLE_VI, DECISION_VI, REQUEST_STATUS_VI, slotVi } from "@/lib/sellerLabels";
import { useDecide, useDeleteFrames, useReopen, useRequestDetail } from "@/queries/seller";
import { DecisionPanel, type DecisionDraft } from "./DecisionPanel";
import { VerdictSummary } from "./VerdictSummary";

const OUTCOME_VI = { pass: "Đạt", fail: "Không đạt", unclear: "Chưa rõ", late: "Quá hạn" } as const;

const NoPhotoBadge = () => <Badge variant="secondary">Không cần chụp</Badge>;

/** One card per item: reference photos, complaint, verdict with the 4×4 grid on its evidence, decision. */
function ItemCard({
  item,
  title,
  status,
  draft,
  onDraft,
}: {
  item: RequestItemView;
  title: string;
  status: RequestDetail["status"];
  draft: DecisionDraft | null;
  onDraft: (d: DecisionDraft | null) => void;
}) {
  const [focus, setFocus] = useState<{ image: string; cell: string } | null>(null);
  const cellsFor = (slot: string) =>
    focus ? (focus.image === slot ? [focus.cell] : []) : (item.verdict?.signals.flatMap((s) => s.grid_refs.filter((g) => g.image === slot).map((g) => g.cell)) ?? []);
  return (
    <Card data-testid={`item-card-${item.item_id}`} id={`item-${item.item_id}`} className="scroll-mt-4">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {title}
          <span className="text-sm font-normal text-slate-500" data-testid="refund-value">
            Giá trị hoàn: {formatVnd(item.line_value_vnd)}
            {item.quantity > 1 && ` (${formatVnd(item.price_vnd)} x ${item.quantity})`}
          </span>
          {item.classification.group === "not_verifiable" && <NoPhotoBadge />}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 lg:grid-cols-[1fr_360px]">
        <div className="flex flex-col gap-3 text-sm">
          <p>
            <span className="text-slate-500">Lời khiếu nại:</span> {item.complaint_text}
          </p>
          {item.evidence_images.length > 0 ? (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {item.evidence_images.map((e) => (
                <figure key={e.slot} className="flex flex-col gap-1">
                  <GridImage url={e.url} alt={slotVi(e.slot)} highlightedCells={cellsFor(e.slot)} className="aspect-[3/4]" />
                  <figcaption className="text-xs text-slate-600">{slotVi(e.slot)}</figcaption>
                </figure>
              ))}
            </div>
          ) : (
            item.reference_images.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.reference_images.map((img, n) => (
                  <figure key={img.image_id} className="flex flex-col gap-1">
                    <img src={img.url} alt={`Ảnh gốc ${n + 1}`} className="size-24 rounded object-cover" />
                    <figcaption className="text-xs text-slate-600">Ảnh gốc {n + 1}</figcaption>
                  </figure>
                ))}
              </div>
            )
          )}
        </div>
        <div className="flex flex-col gap-4">
          <VerdictSummary item={item} onRef={(image, cell) => setFocus(focus?.image === image && focus.cell === cell ? null : { image, cell })} />
          <DecisionPanel item={item} status={status} value={draft} onChange={onDraft} />
        </div>
      </CardContent>
    </Card>
  );
}

/** Verdict page (docs/10-web-guide.md §4.4): header, one card per item, beats, reopen, delete frames, log. */
export default function VerdictPage() {
  const { id = "" } = useParams();
  const q = useRequestDetail(id);
  const decide = useDecide(id);
  const reopen = useReopen(id);
  const del = useDeleteFrames(id);
  const [drafts, setDrafts] = useState<Record<string, DecisionDraft>>({});
  if (q.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (q.isError) return <Alert tone="error">{errorMessageVi(q.error)}</Alert>;
  const d = q.data;
  const labelOf = (itemId: string) => d.items.find((i) => i.item_id === itemId)?.product_name ?? itemId;
  const picked = d.items.filter((i) => drafts[i.item_id]);
  const setDraft = (itemId: string, next: DecisionDraft | null) =>
    setDrafts((cur) => {
      const out = { ...cur };
      if (next) out[itemId] = next;
      else delete out[itemId];
      return out;
    });
  /** Endpoint 15: every picked item in one call, in item order. */
  const send = () =>
    decide.mutate(
      { items: picked.map((i) => ({ item_id: i.item_id, decision: drafts[i.item_id]!.decision, note: drafts[i.item_id]!.note.trim() || null })) },
      { onSuccess: () => setDrafts({}) },
    );
  return (
    <div className="flex flex-col gap-4">
      <Link to={`/seller/requests?order=${encodeURIComponent(d.order.order_code)}`} className="text-sm underline">
        ← Hộp yêu cầu
      </Link>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            Đơn {d.order.order_code}
            <span className="text-sm font-normal text-slate-500">{formatVnd(d.order.order_value_vnd)}</span>
            {d.is_sample && <Badge variant="outline">Mẫu</Badge>}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2 text-sm">
          <p>
            <span className="text-slate-500">Người mua:</span> {d.buyer.full_name} · {d.buyer.email}
          </p>
          <p className="text-slate-500">
            Trạng thái: {REQUEST_STATUS_VI[d.status]} · {d.items.length} món · gửi lúc {new Date(d.created_at).toLocaleString("vi-VN")}
          </p>
          {(d.status === "assessing" || d.status === "awaiting_extra") && <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>}
          {d.status === "needs_human" && <Alert tone="warning">Cần người xem: thẩm định tự động không xong, bạn xem ảnh và tự quyết định.</Alert>}
          <div className="flex flex-col gap-1">
            <p className="font-medium">Yêu cầu gồm {d.items.length} món:</p>
            <ul className="flex flex-col divide-y divide-slate-100 rounded-md border border-slate-200" data-testid="item-summary">
              {d.items.map((item) => (
                <li key={item.item_id}>
                  <a href={`#item-${item.item_id}`} className="flex flex-wrap items-center gap-2 px-3 py-2 hover:bg-slate-50">
                    <span className="font-medium">{lineLabel(item)}</span>
                    <span className="text-slate-500">{formatVnd(item.line_value_vnd)}</span>
                    {item.classification.group === "not_verifiable" && <NoPhotoBadge />}
                    <span className="ml-auto flex items-center gap-2">
                      {item.label && <LabelBadge label={item.label} score={item.trust_score} />}
                      {item.decision && <span className="text-xs text-slate-500">Đã quyết định: {DECISION_VI[item.decision.decision]}</span>}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        </CardContent>
      </Card>
      {d.items.map((item) => (
        <ItemCard
          key={item.item_id}
          item={item}
          title={lineLabel(item)}
          status={d.status}
          draft={drafts[item.item_id] ?? null}
          onDraft={(next) => setDraft(item.item_id, next)}
        />
      ))}
      {picked.length > 0 && (
        <div className="sticky bottom-0 z-10 flex flex-wrap items-center gap-2 rounded-lg border border-slate-300 bg-white p-3 shadow-lg" data-testid="decision-bar">
          <span className="text-sm">
            {picked.map((i) => `${labelOf(i.item_id)}: ${DECISION_VI[drafts[i.item_id]!.decision]}`).join(" · ")}
          </span>
          {decide.isError && <Alert tone="error">{errorMessageVi(decide.error)}</Alert>}
          <span className="ml-auto flex gap-2">
            <Button variant="outline" onClick={() => setDrafts({})} disabled={decide.isPending}>
              Bỏ chọn
            </Button>
            <Button onClick={send} disabled={decide.isPending}>
              {decide.isPending ? "Đang lưu…" : `Gửi quyết định cho ${picked.length} món`}
            </Button>
          </span>
        </div>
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
                <p className="font-medium">
                  Nhịp {b.index} · {BEAT_ROLE_VI[b.role]} · {b.item_ids.map(labelOf).join(", ")}
                </p>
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
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          disabled={d.status === "reopened" || reopen.isPending}
          onClick={() => {
            if (window.confirm("Mở lại yêu cầu? Người mua sẽ gửi lại được các món này bằng cùng mã đơn.")) reopen.mutate();
          }}
        >
          Mở lại yêu cầu
        </Button>
        <Button
          variant="outline"
          disabled={d.frames_deleted || del.isPending}
          onClick={() => {
            if (window.confirm("Xoá ngay mọi khung hình người mua đã chụp? Không khôi phục được.")) del.mutate();
          }}
        >
          Xoá ảnh ngay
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
                <span className="tabular-nums">{new Date(l.at).toLocaleString("vi-VN")}</span> · {l.detail_vi}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  );
}
