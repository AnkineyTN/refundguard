import { useState } from "react";
import { errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { formatVnd, validPrice } from "@/lib/items";
import { toReferenceJpeg } from "@/lib/referenceImage";
import { useCreateProduct, useProducts } from "@/queries/seller";

/** Seller products with 1–3 reference photos. Sellers may pick files; buyers never can (AGENTS rule). */
export default function ProductsPage() {
  const products = useProducts();
  const create = useCreateProduct();
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [fileErr, setFileErr] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Thêm sản phẩm</CardTitle>
        </CardHeader>
        <CardContent>
          <form
            className="flex flex-col gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              const priceVnd = Number(price.replace(/\D/g, ""));
              if (!name.trim() || !validPrice(priceVnd) || files.length === 0) return;
              const jpegs = await Promise.all(files.map(toReferenceJpeg)).catch(() => null);
              if (!jpegs) return setFileErr("Không đọc được ảnh. Chọn ảnh JPEG hoặc PNG.");
              create.mutate({ name: name.trim(), price_vnd: priceVnd, files: jpegs }, { onSuccess: () => (setName(""), setPrice(""), setFiles([])) });
            }}
          >
            <Label htmlFor="product-name">Tên sản phẩm</Label>
            <Input id="product-name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            <Label htmlFor="product-price">Giá (VND)</Label>
            <Input id="product-price" inputMode="numeric" placeholder="Ví dụ: 250000" value={price} onChange={(e) => setPrice(e.target.value)} />
            {price && !validPrice(Number(price.replace(/\D/g, ""))) && <p className="text-sm text-red-600">Giá từ 1 ₫ tới 1.000.000.000 ₫.</p>}
            <Label htmlFor="product-images">Ảnh gốc (1–3 ảnh)</Label>
            <input
              id="product-images"
              type="file"
              accept="image/jpeg,image/png"
              multiple
              className="text-sm"
              onChange={(e) => {
                const list = [...(e.target.files ?? [])];
                setFileErr(list.length > 3 ? "Chọn tối đa 3 ảnh." : null);
                setFiles(list.slice(0, 3));
              }}
            />
            {fileErr && <p className="text-sm text-red-600">{fileErr}</p>}
            {create.isError && <Alert tone="error">{errorMessageVi(create.error)}</Alert>}
            <Button type="submit" disabled={create.isPending || !name.trim() || !validPrice(Number(price.replace(/\D/g, ""))) || files.length === 0}>
              {create.isPending ? "Đang tải ảnh lên…" : "Thêm sản phẩm"}
            </Button>
          </form>
        </CardContent>
      </Card>
      {products.data?.items.map((p) => (
        <Card key={p.product_id}>
          <CardContent className="flex flex-col gap-2 pt-4">
            <div className="flex items-center gap-2">
              <span className="font-medium">{p.name}</span>
              <span className="text-sm text-slate-600">{formatVnd(p.price_vnd)}</span>
              {p.is_sample && <Badge variant="secondary">Mẫu</Badge>}
            </div>
            <div className="flex flex-wrap gap-2">
              {p.images.map((img) => (
                <img key={img.image_id} src={img.url} alt="" className="size-20 rounded object-cover" />
              ))}
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
