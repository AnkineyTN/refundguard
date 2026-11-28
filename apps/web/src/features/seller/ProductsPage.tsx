import { useState, type FormEvent } from "react";
import { ApiError, errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Textarea } from "@/components/ui/form";
import { useCreateProduct, useDeleteReference, usePatchProduct, useSellerProducts, useUploadReference } from "@/queries/seller";

function NewProduct() {
  const create = useCreateProduct();
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate({ sku, name, description, isActive: true }, { onSuccess: () => (setSku(""), setName(""), setDescription("")) });
  };
  const dup = create.error instanceof ApiError && create.error.code === "ALREADY_EXISTS";
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Thêm sản phẩm</CardTitle>
      </CardHeader>
      <CardContent>
        <form className="grid gap-2 sm:grid-cols-2" onSubmit={submit}>
          <div className="flex flex-col gap-1">
            <Label htmlFor="sku">SKU</Label>
            <Input id="sku" required value={sku} onChange={(e) => setSku(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="name">Tên</Label>
            <Input id="name" required value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1 sm:col-span-2">
            <Label htmlFor="pdesc">Mô tả</Label>
            <Textarea id="pdesc" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          {create.isError && <Alert tone="error" className="sm:col-span-2">{dup ? "SKU này đã tồn tại." : errorMessageVi(create.error)}</Alert>}
          <Button type="submit" disabled={create.isPending} className="sm:col-span-2">
            Thêm
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

/** W-24 (seller uploads may use a file input; buyers never do — AGENTS rule 7). */
export default function ProductsPage() {
  const products = useSellerProducts();
  const patch = usePatchProduct();
  const upload = useUploadReference();
  const remove = useDeleteReference();
  return (
    <div className="flex flex-col gap-4">
      <NewProduct />
      {upload.isError && <Alert tone="error">{errorMessageVi(upload.error)} (chỉ nhận JPEG ≤ 5 MB)</Alert>}
      {products.data?.map((p) => (
        <Card key={p.id}>
          <CardContent className="flex flex-col gap-2 pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{p.name}</span>
              <Badge variant="secondary">{p.sku}</Badge>
              {!p.isActive && <Badge variant="outline">Đang ẩn</Badge>}
              {p.referenceSource === "post_claim" && <Badge variant="warning">Ảnh chuẩn up sau khiếu nại</Badge>}
              <label className="ml-auto flex items-center gap-2 text-sm">
                <input type="checkbox" checked={p.isActive} onChange={(e) => patch.mutate({ productId: p.id, body: { isActive: e.target.checked } })} />
                Hiện cho người mua
              </label>
            </div>
            <p className="text-sm text-slate-600">{p.description}</p>
            <div className="flex flex-wrap gap-2">
              {p.images.map((img) => (
                <div key={img.id} className="relative">
                  <img src={img.url} alt="" className="h-20 w-20 rounded object-cover" />
                  <button
                    className="absolute right-0 top-0 rounded-bl bg-black/60 px-1 text-xs text-white"
                    onClick={() => remove.mutate({ productId: p.id, imageId: img.id })}
                    aria-label="Xóa ảnh"
                  >
                    ×
                  </button>
                </div>
              ))}
              <label className="flex h-20 w-20 cursor-pointer items-center justify-center rounded border border-dashed border-slate-300 text-center text-xs text-slate-500">
                + Ảnh chuẩn
                <input
                  type="file"
                  accept="image/jpeg"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) upload.mutate({ productId: p.id, file });
                    e.target.value = "";
                  }}
                />
              </label>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
