import type { RequestDetail, RequestItemView } from "@refundguard/contracts/types";
import { X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { GridImage } from "@/components/GridImage";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { composeDecisionEmail, decisionEmailSentByServer, type DecisionEmail } from "@/lib/decisionEmail";
import { formatVnd } from "@/lib/items";
import { LabelBadge } from "@/components/LabelBadge";
import { BEAT_ROLE_VI, DECISION_VI, EXTRA_BEAT_STATUS_VI, LOG_ACTION_VI, REQUEST_STATUS_VI, SIGNAL_VI, slotVi } from "@/lib/sellerLabels";
import { deviceClock, formatMmSs, useRemainingMs } from "@/lib/time";
import { useDecide, useDeleteFrames, useReopen, useRequestDetail, useSellerMe } from "@/queries/seller";
import { DecisionPanel, type DecisionDraft } from "./DecisionPanel";
import { VerdictSummary } from "./VerdictSummary";

const OUTCOME_VI = { pass: "Đạt", fail: "Không đạt", unclear: "Chưa rõ", late: "Quá hạn" } as const;

const NoPhotoBadge = () => <Badge variant="secondary">Không cần chụp</Badge>;

/** Answer of endpoint 15 when the request just went back to assessing for the reassessment (P1). */
const REASSESSING_VI = "Đang thẩm định lại, vui lòng quyết định sau";

/** The email of the last decisions sent, kept after the bar clears so the seller sees what the buyer got. */
interface SentEmail extends DecisionEmail {
  to: string;
  /** false while the real API does not send decision emails: the seller copies it instead. */
  delivered: boolean;
}

function EmailText({ email }: { email: DecisionEmail }) {
  return (
    <div className="mt-2 flex flex-col gap-1 rounded-lg border border-slate-200/80 bg-white/80 p-2.5 text-slate-700 dark:border-slate-700 dark:bg-slate-950/60 dark:text-slate-300">
      <p className="font-semibold text-slate-900 dark:text-slate-100">{email.subject}</p>
      <p className="whitespace-pre-wrap" data-testid="decision-email-body">
        {email.body}
      </p>
    </div>
  );
}

/** After sending: the email went to the buyer (mock), or the seller copies it (real API, until it sends emails). */
function SentEmailNotice({ sent, onClose }: { sent: SentEmail; onClose: () => void }) {
  return (
    <Alert tone={sent.delivered ? "success" : "warning"}>
      <div className="flex flex-col gap-1" data-testid="decision-email-sent">
        <p className="font-medium">
          {sent.delivered
            ? `Đã gửi email kết quả tới ${sent.to}.`
            : `Đã lưu quyết định. Hệ thống chưa tự gửi email: bạn sao chép email dưới đây và gửi tới ${sent.to}.`}
        </p>
        <details open={!sent.delivered}>
          <summary className="cursor-pointer text-xs font-medium">Xem email</summary>
          <EmailText email={sent} />
        </details>
        <span className="flex gap-2">
          {!sent.delivered && <CopyButton text={`${sent.subject}\n\n${sent.body}`}>Sao chép email</CopyButton>}
          <Button variant="ghost" size="sm" onClick={onClose}>
            Đóng
          </Button>
        </span>
      </div>
    </Alert>
  );
}

/**
 * (P1) Banner while the buyer may still photograph an extra beat. The countdown uses the device clock and is for show
 * only: at 0 the page reads endpoint 14 again, which has already moved the request to its final state.
 */
function AwaitingExtraBanner({ deadlineAt, onExpire }: { deadlineAt: string | null; onExpire: () => void }) {
  const ms = useRemainingMs(deadlineAt, deviceClock);
  useEffect(() => {
    if (deadlineAt && ms === 0) onExpire();
  }, [deadlineAt, ms, onExpire]);
  return (
    <Alert tone="warning">
      <span data-testid="awaiting-extra-banner">
        Đang chờ người mua chụp thêm
        {deadlineAt && (
          <>
            {" "}
            · còn lại{" "}
            <span className="font-mono tabular-nums" role="timer">
              {formatMmSs(ms)}
            </span>
          </>
        )}
      </span>
    </Alert>
  );
}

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
          <span className="text-sm font-normal text-slate-500 dark:text-slate-400" data-testid="refund-value">
            Số lượng: {item.quantity} · Giá trị hoàn: {formatVnd(item.line_value_vnd)}
            {item.quantity > 1 && ` (${formatVnd(item.price_vnd)} / chiếc)`}
          </span>
          {item.classification.group === "not_verifiable" && <NoPhotoBadge />}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 lg:grid-cols-[1fr_360px]">
        <div className="flex flex-col gap-3 text-sm">
          <p className="rounded-xl bg-slate-50/80 p-3 text-slate-800 dark:bg-slate-800/50 dark:text-slate-200">
            <span className="font-medium text-slate-500 dark:text-slate-400">Lời khiếu nại:</span> {item.complaint_text}
          </p>
          {item.evidence_images.length > 0 ? (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              {item.evidence_images.map((e) => (
                <figure key={e.slot} className="flex flex-col gap-1">
                  <GridImage url={e.url} alt={slotVi(e.slot)} highlightedCells={cellsFor(e.slot)} className="aspect-[3/4]" />
                  <figcaption className="text-xs font-medium text-slate-600 dark:text-slate-400">{slotVi(e.slot)}</figcaption>
                </figure>
              ))}
            </div>
          ) : (
            item.reference_images.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.reference_images.map((img, n) => (
                  <figure key={img.image_id} className="flex flex-col gap-1">
                    <img src={img.url} alt={`Ảnh gốc ${n + 1}`} className="size-24 rounded-xl border border-slate-200 object-cover dark:border-slate-700" />
                    <figcaption className="text-xs text-slate-600 dark:text-slate-400">Ảnh gốc {n + 1}</figcaption>
                  </figure>
                ))}
              </div>
            )
          )}
        </div>
        <div className="flex flex-col gap-4">
          {item.extra_beat && (
            <p className="rounded-xl border border-amber-200/80 bg-amber-50/80 px-3 py-2 text-sm text-amber-950 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-200" data-testid="extra-beat-line">
              Đã mời chụp thêm để làm rõ: <strong>{SIGNAL_VI[item.extra_beat.target_signal]}</strong> · {EXTRA_BEAT_STATUS_VI[item.extra_beat.status]}
            </p>
          )}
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
  const me = useSellerMe();
  const [drafts, setDrafts] = useState<Record<string, DecisionDraft>>({});
  const [sent, setSent] = useState<SentEmail | null>(null);
  const refetch = q.refetch;
  const reload = useCallback(() => void refetch(), [refetch]);
  if (q.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (q.isError) return <Alert tone="error">{errorMessageVi(q.error)}</Alert>;
  const d = q.data;
  const labelOf = (itemId: string) => d.items.find((i) => i.item_id === itemId)?.product_name ?? itemId;
  const picked = d.items.filter((i) => drafts[i.item_id]);
  const setDraft = (itemId: string, next: DecisionDraft | null) => {
    setSent(null);
    setDrafts((cur) => {
      const out = { ...cur };
      if (next) out[itemId] = next;
      else delete out[itemId];
      return out;
    });
  };
  /** The buyer's email for the picked decisions: one line per product (lib/decisionEmail.ts). */
  const email = composeDecisionEmail({
    shopName: me.data?.shop_name ?? "Shop",
    shopUrl: me.data?.shop_url ?? null,
    buyerName: d.buyer.full_name,
    orderCode: d.order.order_code,
    lines: picked.map((i) => ({ product_name: i.product_name, quantity: i.quantity, line_value_vnd: i.line_value_vnd, decision: drafts[i.item_id]!.decision })),
  });
  /** Endpoint 15: every picked item in one call, in item order. */
  const send = () =>
    decide.mutate(
      { items: picked.map((i) => ({ item_id: i.item_id, decision: drafts[i.item_id]!.decision, note: drafts[i.item_id]!.note.trim() || null })) },
      {
        onSuccess: () => {
          setSent({ ...email, to: d.buyer.email, delivered: decisionEmailSentByServer() });
          setDrafts({});
        },
        // The request may have gone back to assessing (reassessment) just before: read it again, keep the drafts and notes.
        onError: (e) => {
          if (isApiError(e, "invalid_state")) reload();
        },
      },
    );
  return (
    <div className="animate-fade-in flex flex-col gap-4">
      <Link to={`/seller/requests?order=${encodeURIComponent(d.order.order_code)}`} className="w-fit text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400">
        ← Hộp yêu cầu
      </Link>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            Đơn <span className="font-mono">{d.order.order_code}</span>
            <span className="text-sm font-normal text-slate-500 dark:text-slate-400">{formatVnd(d.order.order_value_vnd)}</span>
            {d.is_sample && <Badge variant="outline">Mẫu</Badge>}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2.5 text-sm">
          <p className="text-slate-800 dark:text-slate-200">
            <span className="text-slate-500 dark:text-slate-400">Người mua:</span> {d.buyer.full_name} · {d.buyer.email}
          </p>
          <p className="text-slate-500 dark:text-slate-400">
            Trạng thái: {REQUEST_STATUS_VI[d.status]} · {d.items.length} sản phẩm · gửi lúc {new Date(d.created_at).toLocaleString("vi-VN")}
          </p>
          {d.status === "assessing" && <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>}
          {d.status === "awaiting_extra" && <AwaitingExtraBanner deadlineAt={d.extra_deadline_at ?? null} onExpire={reload} />}
          {d.status === "needs_human" && <Alert tone="warning">Cần người xem: thẩm định tự động không xong, bạn xem ảnh và tự quyết định.</Alert>}
          <div className="flex flex-col gap-1.5">
            <p className="font-medium text-slate-900 dark:text-slate-100">Yêu cầu này gồm {d.items.length} sản phẩm:</p>
            <ul className="flex flex-col divide-y divide-slate-200/70 overflow-hidden rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800" data-testid="item-summary">
              {d.items.map((item) => (
                <li key={item.item_id}>
                  <a href={`#item-${item.item_id}`} className="flex flex-wrap items-center gap-2 px-3 py-2.5 transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <span className="font-medium text-slate-900 dark:text-slate-100">{item.product_name}</span>
                    {item.classification.group === "not_verifiable" && <NoPhotoBadge />}
                    <span className="ml-auto flex items-center gap-2">
                      {item.label && <LabelBadge label={item.label} score={item.trust_score} />}
                      {item.decision && <span className="text-xs text-slate-500 dark:text-slate-400">Đã quyết định: {DECISION_VI[item.decision.decision]}</span>}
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
          title={item.product_name}
          status={d.status}
          draft={drafts[item.item_id] ?? null}
          onDraft={(next) => setDraft(item.item_id, next)}
        />
      ))}
      {sent && <SentEmailNotice sent={sent} onClose={() => setSent(null)} />}
      {picked.length > 0 && (
        <div
          className="animate-pop-in sticky bottom-2 z-10 flex flex-wrap items-center gap-2 rounded-2xl border border-indigo-300/80 bg-white/95 p-3.5 shadow-xl backdrop-blur-md dark:border-indigo-700/70 dark:bg-slate-900/95"
          data-testid="decision-bar"
        >
          <ul className="flex flex-wrap items-center gap-2" aria-label="Quyết định sắp gửi">
            {picked.map((i) => (
              <li
                key={i.item_id}
                data-testid={`decision-chip-${i.item_id}`}
                className="animate-fade-in inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 py-1 pr-1 pl-3 text-sm dark:border-indigo-800/70 dark:bg-indigo-950/50"
              >
                <span className="font-medium text-slate-900 dark:text-slate-100">{i.product_name}</span>
                <span className="text-indigo-700 dark:text-indigo-300">· {DECISION_VI[drafts[i.item_id]!.decision]}</span>
                <button
                  type="button"
                  aria-label={`Bỏ chọn ${i.product_name}`}
                  disabled={decide.isPending}
                  onClick={() => setDraft(i.item_id, null)}
                  className="cursor-pointer rounded-full p-1 text-slate-500 transition-colors hover:bg-indigo-100 hover:text-slate-900 disabled:opacity-50 dark:text-slate-400 dark:hover:bg-indigo-900/60 dark:hover:text-slate-100"
                >
                  <X className="size-3.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          {decide.isError && <Alert tone="error">{isApiError(decide.error, "invalid_state") ? REASSESSING_VI : errorMessageVi(decide.error)}</Alert>}
          <details className="w-full text-sm text-slate-600 dark:text-slate-400" data-testid="decision-email-preview">
            <summary className="cursor-pointer font-medium">Email gửi người mua ({d.buyer.email})</summary>
            <EmailText email={email} />
          </details>
          <span className="ml-auto flex gap-2">
            <Button variant="outline" onClick={() => setDrafts({})} disabled={decide.isPending}>
              Bỏ chọn tất cả
            </Button>
            <Button onClick={send} disabled={decide.isPending || d.status === "assessing"}>
              {decide.isPending ? "Đang lưu…" : `Gửi quyết định cho ${picked.length} sản phẩm`}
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
                  <div key={a.attempt} className="flex flex-col gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 dark:border-slate-800 dark:bg-slate-950/50">
                    <p>
                      Lần {a.attempt}: {a.instruction_vi} <strong>{a.outcome ? OUTCOME_VI[a.outcome] : "Đang chụp"}</strong>
                    </p>
                    {a.hint_vi && <p className="text-xs text-slate-500 dark:text-slate-400">{a.hint_vi}</p>}
                    <div className="flex gap-1.5">
                      {a.frames.map((f) => (
                        <img key={f.frame_index} src={f.url} alt={`Nhịp ${b.index} lần ${a.attempt} khung ${f.frame_index + 1}`} className="size-20 rounded-lg border border-slate-200 object-cover dark:border-slate-700" />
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
            if (window.confirm("Mở lại yêu cầu? Người mua sẽ gửi lại được các sản phẩm này bằng cùng mã đơn.")) reopen.mutate();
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
          <ol className="flex flex-col gap-1.5 text-xs text-slate-600 dark:text-slate-400">
            {d.log.map((l, i) => (
              <li key={i}>
                <span className="tabular-nums">{new Date(l.at).toLocaleString("vi-VN")}</span> · {l.detail_vi ?? LOG_ACTION_VI[l.action]}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  );
}
