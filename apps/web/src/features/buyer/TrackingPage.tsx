import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import type { S } from "@/api/client";
import { ApiError, errorMessageVi } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { BUYER_STATUS_VI, REASON_VI } from "@/lib/labels";
import { getTrackingUrl } from "@/lib/trackingLinks";
import { useBuyerRequest, useRotateTrackingLink, useTrackExchange } from "@/queries/buyer";

function TrackingLink({ requestCode, justCreated }: { requestCode: string; justCreated: boolean }) {
  const rotate = useRotateTrackingLink(requestCode);
  const [url, setUrl] = useState(() => getTrackingUrl(requestCode));
  return (
    <div className="flex flex-col gap-2 rounded-md border border-dashed border-slate-300 p-3">
      <p className="text-sm font-medium">Link theo dõi hồ sơ</p>
      {justCreated && <p className="text-xs text-slate-500">Lưu link này để quay lại hồ sơ trên thiết bị khác.</p>}
      {url ? (
        <div className="flex items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded bg-slate-100 px-2 py-1 text-xs">{url}</code>
          <CopyButton text={url} />
        </div>
      ) : (
        <p className="text-xs text-slate-500">Chưa có link trên trình duyệt này.</p>
      )}
      <Button
        variant="link"
        size="sm"
        className="self-start px-0"
        disabled={rotate.isPending}
        onClick={() => rotate.mutate(undefined, { onSuccess: (res) => setUrl(res.trackingUrl) })}
      >
        {rotate.isPending ? "Đang tạo…" : "Lấy lại link theo dõi"}
      </Button>
      {rotate.isSuccess && <p className="text-xs text-slate-500">Đã tạo link mới; link cũ không còn dùng được.</p>}
      {rotate.isError && <Alert tone="error">{errorMessageVi(rotate.error)}</Alert>}
    </div>
  );
}

/** Buyer-visible copy only: never score, signals or label (docs/04 §1.3). */
export function BuyerRequestCard({ data, justCreated }: { data: S<"BuyerRequest">; justCreated: boolean }) {
  const copy = BUYER_STATUS_VI[data.buyerStatus];
  const canCapture = data.buyerStatus === "in_progress" || data.buyerStatus === "reshoot_requested";
  const attemptsLeft = data.challengesMax - data.challengesUsed;
  const resuming = data.activeChallengeId !== null;
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle>Hồ sơ {data.requestCode}</CardTitle>
          <Badge variant="secondary">{data.product.sku}</Badge>
        </div>
        <CardDescription>
          {data.product.name} · {REASON_VI[data.reason]}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {justCreated && <Alert tone="success">Đã tạo hồ sơ. Giờ hãy chụp ảnh bằng chứng.</Alert>}
        <div>
          <p className="font-medium" data-testid="buyer-status">
            {copy.title}
          </p>
          <p className="text-sm text-slate-600">{copy.body}</p>
        </div>
        {data.sellerMessage && (
          <blockquote className="border-l-4 border-slate-300 pl-3 text-sm italic text-slate-700">Shop nhắn: {data.sellerMessage}</blockquote>
        )}
        {canCapture && (
          <div className="flex flex-col gap-2">
            {data.lastChallengeStatus === "expired" && !resuming && (
              <Alert tone="warning">Phiên chụp đã hết hạn, còn {attemptsLeft} lượt.</Alert>
            )}
            {(resuming || attemptsLeft > 0) && (
              <Link className={buttonVariants({ size: "lg" })} to={`/r/${data.requestCode}/capture`}>
                {resuming ? "Tiếp tục chụp" : "Bắt đầu chụp"}
              </Link>
            )}
            {!resuming && attemptsLeft <= 0 && <Alert tone="error">Đã hết lượt chụp cho hồ sơ này.</Alert>}
          </div>
        )}
        <TrackingLink requestCode={data.requestCode} justCreated={justCreated} />
      </CardContent>
    </Card>
  );
}

/** W-15 */
export default function TrackingPage() {
  const { requestCode = "" } = useParams();
  const [search] = useSearchParams();
  const token = search.get("t");
  const navigate = useNavigate();
  const location = useLocation();
  const justCreated = Boolean((location.state as { justCreated?: boolean } | null)?.justCreated);
  const exchange = useTrackExchange();
  const started = useRef(false);

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    exchange.mutate(
      { requestCode, token },
      { onSettled: () => navigate(`/r/${requestCode}`, { replace: true }) }, // strip ?t= from the URL
    );
  }, [token, requestCode, exchange, navigate]);

  const request = useBuyerRequest(requestCode, { enabled: !token });

  if (token || exchange.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang mở hồ sơ…</p>;
  if (exchange.isError) return <Alert tone="error">{errorMessageVi(exchange.error)}</Alert>;
  if (request.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (request.isError) {
    const e = request.error;
    const noSession = e instanceof ApiError && (e.status === 401 || e.status === 403);
    return (
      <Alert tone="error" className="mx-auto max-w-lg">
        {noSession ? "Hãy mở hồ sơ bằng link theo dõi trong email hoặc tin nhắn." : errorMessageVi(e)}
      </Alert>
    );
  }
  return <BuyerRequestCard data={request.data} justCreated={justCreated} />;
}
