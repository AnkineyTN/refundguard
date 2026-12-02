import type { OrderLookupResult } from "@refundguard/contracts/types";
import { PackageSearch, ShoppingBag } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { formatVnd } from "@/lib/items";
import { forgetBuyerSession, useCreateRequest, useLookupMutation, useShop } from "@/queries/buyer";
import type { ClaimedState } from "./claimed";
import { ItemPicker, pickedItems } from "./ItemPicker";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const normalizeCode = (raw: string) => raw.replace(/\s+/g, "").toUpperCase();

/**
 * Shop link /s/:shopId (docs/10-web-guide.md §5.1–5.2): the order code, then the lines to claim with a complaint
 * each, the buyer's name and email, and consent, on the same route. The order code and the picked lines stay in
 * component state, never in the URL.
 */
export default function ShopPage() {
  const { shopId = "" } = useParams();
  const shop = useShop(shopId);
  const [order, setOrder] = useState<OrderLookupResult | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (shop.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (shop.isError) return <Alert tone="error">{isApiError(shop.error, "shop_not_found") ? "Không tìm thấy shop." : errorMessageVi(shop.error)}</Alert>;

  return order ? (
    <ClaimStep
      key={order.items.map((i) => `${i.item_id}${i.has_active_request ? "x" : ""}`).join()}
      shopId={shopId}
      shopName={shop.data.shop_name}
      order={order}
      notice={notice}
      onOrder={(o, msg) => (setOrder(o), setNotice(msg))}
    />
  ) : (
    <CodeStep shopId={shopId} shopName={shop.data.shop_name} notice={notice} onFound={(o) => (setOrder(o), setNotice(null))} />
  );
}

function CodeStep({ shopId, shopName, notice, onFound }: { shopId: string; shopName: string; notice: string | null; onFound: (o: OrderLookupResult) => void }) {
  const lookup = useLookupMutation(shopId);
  const [code, setCode] = useState("");
  const err = lookup.error;
  const locked = isApiError(err, "lookup_locked");
  const minutes = locked ? Math.ceil((err.details.retry_after_s ?? 60) / 60) : 0;
  const message = (e: unknown) =>
    isApiError(e, "order_not_found")
      ? "Không tìm thấy mã đơn này. Kiểm tra lại mã trên gói hàng hoặc tin nhắn của shop."
      : isApiError(e, "request_exists")
        ? "Mọi sản phẩm trong đơn này đã được gửi yêu cầu hoàn hàng."
        : locked
          ? `Bạn đã nhập sai nhiều lần. Thử lại sau ${minutes} phút.`
          : errorMessageVi(e);
  return (
    <Card className="animate-fade-in mx-auto max-w-md overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <PackageSearch className="size-3.5" aria-hidden />
          Tra cứu đơn hàng
        </div>
        <CardTitle>Yêu cầu hoàn hàng · {shopName}</CardTitle>
        <CardDescription>Nhập mã đơn hàng shop đã gửi bạn (in trên gói hàng hoặc trong tin nhắn).</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={async (e) => {
            e.preventDefault();
            const c = normalizeCode(code);
            if (!c) return;
            const res = await lookup.mutateAsync(c).catch(() => null);
            if (res) onFound(res);
          }}
        >
          {notice && <Alert tone="warning">{notice}</Alert>}
          <Label htmlFor="order-code">Mã đơn hàng</Label>
          <Input
            id="order-code"
            autoComplete="off"
            autoCapitalize="characters"
            placeholder="Ví dụ: DH-7K2Q9M"
            className="font-mono tracking-wider uppercase"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          {err && <Alert tone="error">{message(err)}</Alert>}
          <Button type="submit" size="lg" disabled={lookup.isPending || !code.trim() || locked}>
            {lookup.isPending ? "Đang tra mã đơn…" : "Xác nhận"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function ClaimStep({
  shopId,
  shopName,
  order,
  notice,
  onOrder,
}: {
  shopId: string;
  shopName: string;
  order: OrderLookupResult;
  notice: string | null;
  onOrder: (o: OrderLookupResult | null, notice: string | null) => void;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const create = useCreateRequest(shopId);
  const relookup = useLookupMutation(shopId);
  const [picked, setPicked] = useState<Record<string, string>>(() => {
    const open = order.items.filter((i) => !i.has_active_request);
    return open.length === 1 ? { [open[0]!.item_id]: "" } : {};
  });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [consent, setConsent] = useState(false);
  const items = pickedItems(order.items, picked);
  const emailOk = EMAIL_RE.test(email.trim());
  // Stored prices are net of every discount: each refund value comes straight from them.
  const refundTotal = order.items.filter((i) => i.item_id in picked).reduce((sum, item) => sum + item.price_vnd * item.quantity, 0);
  const fieldErr = (f: string) =>
    isApiError(create.error, "validation_failed") ? create.error.details.fields?.find((x) => x.field === f)?.message_vi : undefined;

  const submit = async () => {
    if (!items || !name.trim() || !emailOk || !consent) return;
    try {
      const res = await create.mutateAsync({
        order_code: order.order_code,
        buyer_name: name.trim(),
        buyer_email: email.trim().toLowerCase(),
        consent: true,
        items,
      });
      forgetBuyerSession(qc); // a new session replaces the old cookie: nothing of the old one may reach /capture
      const state: ClaimedState = {
        claimed: order.items.filter((i) => i.item_id in picked).map((i) => ({ product_name: i.product_name, quantity: i.quantity })),
      };
      navigate(res.capture_required ? "/capture" : "/done", { replace: true, state });
    } catch (e) {
      if (isApiError(e, "request_exists")) {
        // Someone sent a request for one of these lines first: refresh the lines and ask the buyer to pick again.
        const fresh = await relookup.mutateAsync(order.order_code).catch(() => null);
        onOrder(fresh, "Có sản phẩm vừa được gửi yêu cầu. Danh sách sản phẩm đã cập nhật, bạn chọn lại nhé.");
      } else if (isApiError(e, "item_not_in_order") || isApiError(e, "order_not_found")) {
        onOrder(null, "Đơn hàng đã thay đổi. Bạn tra lại mã đơn.");
      }
    }
  };

  return (
    <Card className="animate-fade-in mx-auto max-w-md overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <ShoppingBag className="size-3.5" aria-hidden />
          {shopName}
        </div>
        <CardTitle>Gửi yêu cầu hoàn hàng</CardTitle>
        <CardDescription>
          {shopName} · Đơn {order.order_code} · {order.items.length} sản phẩm
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          {notice && <Alert tone="warning">{notice}</Alert>}
          <ItemPicker items={order.items} value={picked} onChange={setPicked} />
          <div className="flex flex-col gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 text-sm dark:border-slate-800 dark:bg-slate-900/60" data-testid="buyer-order-summary">
            <div className="flex justify-between font-semibold text-slate-900 dark:text-slate-100">
              <span>Tổng giá trị hoàn trả</span>
              <span className="text-indigo-600 dark:text-indigo-400" data-testid="buyer-refund-total">
                {formatVnd(refundTotal)}
              </span>
            </div>
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="buyer-name">Họ tên</Label>
            <Input id="buyer-name" autoComplete="name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
            {fieldErr("buyer_name") && <p className="text-sm text-red-600">{fieldErr("buyer_name")}</p>}
            <Label htmlFor="buyer-email">Email</Label>
            <Input id="buyer-email" type="email" inputMode="email" autoComplete="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
            {email.trim() && !emailOk && <p className="text-sm text-red-600">Email chưa đúng định dạng.</p>}
            {fieldErr("buyer_email") && <p className="text-sm text-red-600">{fieldErr("buyer_email")}</p>}
          </div>
          <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-sm text-slate-700 transition-colors hover:border-indigo-300 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-300">
            <input type="checkbox" className="mt-0.5 size-4 accent-indigo-600" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>Tôi đồng ý cho shop dùng camera và lưu ảnh chụp để xử lý yêu cầu. Ảnh tự xóa sau 7 ngày.</span>
          </label>
          {create.error != null && !isApiError(create.error, "validation_failed") && !isApiError(create.error, "request_exists") && (
            <Alert tone="error">
              {isApiError(create.error, "daily_cap_reached")
                ? "Hệ thống đã nhận đủ yêu cầu hôm nay. Vui lòng thử lại vào ngày mai."
                : isApiError(create.error, "ai_unavailable")
                  ? "Hệ thống đang bận, vui lòng gửi lại."
                  : errorMessageVi(create.error)}
            </Alert>
          )}
          <Button type="submit" size="lg" disabled={create.isPending || !items || !consent || !emailOk || !name.trim()}>
            {create.isPending ? "Đang gửi…" : "Gửi yêu cầu"}
          </Button>
          <button
            type="button"
            className="text-center text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400"
            onClick={() => onOrder(null, null)}
          >
            Nhập mã đơn khác
          </button>
        </form>
      </CardContent>
    </Card>
  );
}
