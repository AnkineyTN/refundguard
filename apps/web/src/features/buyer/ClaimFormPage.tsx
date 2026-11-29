import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Textarea } from "@/components/ui/form";
import { normalizePhone } from "@/lib/phone";
import { useCreateRequest, useOrderLookup } from "@/queries/buyer";

/** Name, phone, complaint and consent for the picked product. Personal data never goes into the URL. */
export default function ClaimFormPage() {
  const { shopId = "", orderCode = "", productId = "" } = useParams();
  const navigate = useNavigate();
  const lookup = useOrderLookup(shopId, orderCode);
  const create = useCreateRequest(shopId);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [text, setText] = useState("");
  const [consent, setConsent] = useState(false);
  const [phoneError, setPhoneError] = useState<string | null>(null);

  if (lookup.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (lookup.isError) return <Alert tone="error">{errorMessageVi(lookup.error)}</Alert>;
  const product = lookup.data.items.find((p) => p.product_id === productId);
  if (!product)
    return (
      <div className="mx-auto flex max-w-md flex-col gap-3">
        <Alert tone="error">Món này không thuộc đơn {lookup.data.order_code}.</Alert>
        <Link to={`/s/${shopId}/o/${encodeURIComponent(orderCode)}`} className="text-center text-sm underline">
          Chọn lại món
        </Link>
      </div>
    );

  const fieldErr = (f: string) =>
    isApiError(create.error, "validation_failed") ? create.error.details.fields?.find((x) => x.field === f)?.message_vi : undefined;
  const textOk = text.trim().length >= 5;

  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Gửi yêu cầu hoàn hàng</CardTitle>
        <CardDescription>
          Đơn {lookup.data.order_code} · {product.product_name}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={async (e) => {
            e.preventDefault();
            const p = normalizePhone(phone);
            setPhoneError(p ? null : "Số điện thoại gồm 10 chữ số, bắt đầu bằng 0.");
            if (!p || !name.trim() || !textOk || !consent) return;
            const res = await create
              .mutateAsync({
                order_code: lookup.data.order_code,
                product_id: product.product_id,
                buyer_name: name.trim(),
                buyer_phone: p,
                complaint_text: text.trim(),
                consent: true,
              })
              .catch(() => null);
            if (res) navigate(res.capture_required ? "/capture" : "/done", { replace: true });
          }}
        >
          <Label htmlFor="buyer-name">Họ tên</Label>
          <Input id="buyer-name" autoComplete="name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
          {fieldErr("buyer_name") && <p className="text-sm text-red-600">{fieldErr("buyer_name")}</p>}
          <Label htmlFor="buyer-phone">Số điện thoại</Label>
          <Input id="buyer-phone" type="tel" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
          {(phoneError ?? fieldErr("buyer_phone")) && <p className="text-sm text-red-600">{phoneError ?? fieldErr("buyer_phone")}</p>}
          <Label htmlFor="complaint">Món hàng gặp vấn đề gì?</Label>
          <Textarea
            id="complaint"
            maxLength={1000}
            placeholder="Ví dụ: Bình bị mẻ một miếng ở miệng bình."
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" className="mt-1 size-4" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>
              Tôi đồng ý cho shop dùng camera của điện thoại để chụp món hàng theo hướng dẫn. Ảnh chỉ dùng để xử lý yêu cầu này và tự xoá sau 7
              ngày.
            </span>
          </label>
          {create.error && !isApiError(create.error, "validation_failed") && <Alert tone="error">{errorMessageVi(create.error)}</Alert>}
          {(isApiError(create.error, "product_not_in_order") || isApiError(create.error, "request_exists")) && (
            <Link to={`/s/${shopId}/o/${encodeURIComponent(orderCode)}`} className="text-center text-sm underline">
              Chọn lại món
            </Link>
          )}
          <Button type="submit" size="lg" disabled={create.isPending || !consent || !textOk || !name.trim()}>
            {create.isPending ? "Đang gửi…" : "Gửi yêu cầu"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
