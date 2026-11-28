import type { RefundReason } from "@refundguard/contracts/types";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select, Textarea } from "@/components/ui/form";
import { REASON_VI } from "@/lib/labels";
import { useCreateRequest } from "@/queries/buyer";
import { useShop, useShopProducts } from "@/queries/public";
import { cn } from "@/lib/utils";
import { CameraGate } from "./CameraGate";

const FIELD_VI: Record<string, string> = {
  orderCode: "Mã đơn cần 3–40 ký tự.",
  email: "Email chưa đúng định dạng.",
  productId: "Hãy chọn sản phẩm.",
  description: "Mô tả tối đa 500 ký tự.",
};

function CreateError({ error }: { error: unknown }) {
  if (!(error instanceof ApiError)) return <Alert tone="error">{errorMessageVi(error)}</Alert>;
  if (error.code === "REQUEST_ALREADY_OPEN") {
    const code = String(error.details.requestCode ?? "");
    return (
      <Alert tone="warning">
        Đơn này đã có hồ sơ đang mở ({code}).{" "}
        <Link className="font-medium underline" to={`/r/${code}`}>
          Mở hồ sơ {code}
        </Link>
      </Alert>
    );
  }
  if (error.code === "RATE_LIMITED") {
    const minutes = Math.max(1, Math.ceil(Number(error.details.retryAfterS ?? 60) / 60));
    return <Alert tone="warning">Bạn đã tạo quá nhiều hồ sơ. Thử lại sau khoảng {minutes} phút.</Alert>;
  }
  if (error.code === "VALIDATION_FAILED") {
    const fields = Object.keys((error.details.fields as Record<string, unknown>) ?? {});
    return <Alert tone="error">{fields.map((f) => FIELD_VI[f] ?? `Trường ${f} chưa hợp lệ.`).join(" ") || errorMessageVi(error)}</Alert>;
  }
  return <Alert tone="error">{errorMessageVi(error)}</Alert>;
}

function RequestForm({ shopSlug }: { shopSlug: string }) {
  const navigate = useNavigate();
  const shop = useShop(shopSlug);
  const [q, setQ] = useState("");
  const products = useShopProducts(shopSlug, q);
  const create = useCreateRequest();
  const [orderCode, setOrderCode] = useState("");
  const [email, setEmail] = useState("");
  const [productId, setProductId] = useState("");
  const [reason, setReason] = useState<RefundReason>("damaged");
  const [description, setDescription] = useState("");

  if (shop.isError) return <Alert tone="error">Không tìm thấy shop "{shopSlug}".</Alert>;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (create.isPending) return;
    create.mutate(
      { shopSlug, orderCode, email, productId, reason, description },
      { onSuccess: (res) => navigate(`/r/${res.requestCode}`, { state: { justCreated: true } }) },
    );
  };

  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>Yêu cầu hoàn tiền / trả hàng</CardTitle>
        <CardDescription>{shop.data ? `Shop: ${shop.data.shopName}` : "…"}</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="flex flex-col gap-4" onSubmit={submit}>
          <div className="flex flex-col gap-1">
            <Label htmlFor="orderCode">Mã đơn hàng</Label>
            <Input id="orderCode" required minLength={3} maxLength={40} value={orderCode} onChange={(e) => setOrderCode(e.target.value)} placeholder="VD: DEMO-001" autoCapitalize="characters" />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@gmail.com" autoComplete="email" />
          </div>
          <fieldset className="flex flex-col gap-2">
            <Label htmlFor="productSearch">Sản phẩm</Label>
            <Input id="productSearch" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm theo tên hoặc mã SKU" />
            <div className="flex max-h-64 flex-col gap-2 overflow-y-auto" role="radiogroup" aria-label="Sản phẩm">
              {products.data?.map((p) => (
                <button
                  type="button"
                  role="radio"
                  aria-checked={productId === p.productId}
                  key={p.productId}
                  onClick={() => setProductId(p.productId)}
                  className={cn(
                    "flex items-center gap-3 rounded-md border p-2 text-left",
                    productId === p.productId ? "border-slate-900 ring-2 ring-slate-200" : "border-slate-200",
                  )}
                >
                  {p.thumbnailUrl ? (
                    <img src={p.thumbnailUrl} alt="" className="h-12 w-12 rounded object-cover" />
                  ) : (
                    <div className="h-12 w-12 rounded bg-slate-100" />
                  )}
                  <span className="flex flex-col">
                    <span className="font-medium">{p.name}</span>
                    <span className="text-xs text-slate-500">{p.sku}</span>
                  </span>
                </button>
              ))}
              {products.data?.length === 0 && <p className="text-sm text-slate-500">Không có sản phẩm phù hợp.</p>}
            </div>
          </fieldset>
          <div className="flex flex-col gap-1">
            <Label htmlFor="reason">Lý do</Label>
            <Select id="reason" value={reason} onChange={(e) => setReason(e.target.value as RefundReason)}>
              {(Object.keys(REASON_VI) as RefundReason[]).map((r) => (
                <option key={r} value={r}>
                  {REASON_VI[r]}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="description">Mô tả</Label>
            <Textarea id="description" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="VD: Cốc bị nứt ở quai khi mở hộp." />
            <span className="self-end text-xs text-slate-500">{description.length}/500</span>
          </div>
          {create.isError && <CreateError error={create.error} />}
          <Button type="submit" size="lg" disabled={create.isPending || !productId}>
            {create.isPending ? "Đang gửi…" : "Tạo hồ sơ"}
          </Button>
          <p className="text-xs text-slate-500">Sau khi tạo, bạn sẽ chụp ảnh bằng chứng theo hướng dẫn ngay trên điện thoại.</p>
        </form>
      </CardContent>
    </Card>
  );
}

/** W-10 (with W-16 before the form when there is no camera). */
export default function RequestFormPage() {
  const { shopSlug = "" } = useParams();
  return (
    <CameraGate>
      <RequestForm shopSlug={shopSlug} />
    </CameraGate>
  );
}
