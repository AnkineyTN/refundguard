import type { Product } from "@refundguard/contracts/types";
import { useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { NOT_FOUND_VI, SearchBox } from "@/components/SearchBox";
import { formatVnd, validPrice } from "@/lib/items";
import { toReferenceJpeg } from "@/lib/referenceImage";
import { matchProductName } from "@/lib/search";
import { useCreateProduct, useDeleteProduct, useProducts, useUpdateProduct } from "@/queries/seller";

export const PRODUCT_LOCKED_VI = "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được.";

const MAX_IMAGES = 3;
const priceOf = (s: string) => Number(s.replace(/\D/g, ""));

interface FormValues {
  name: string;
  price_vnd: number;
  /** Ids of the existing images kept (edit only). */
  keep: string[];
  /** New photos as JPEG. */
  jpegs: Blob[];
}

/**
 * Name, price and 1–3 reference photos (docs/11-ui-changes.md §3.1). Without `product` it creates; with one it starts
 * from the product's values: its photos can be dropped and new ones added, up to 3 in all.
 * Sellers may pick files; buyers never can (AGENTS rule 8), so this file input stays in this page's chunk.
 */
function ProductForm({
  product,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  product?: Product;
  pending: boolean;
  error: unknown;
  onSubmit: (v: FormValues) => void;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(product?.name ?? "");
  const [price, setPrice] = useState(product ? String(product.price_vnd) : "");
  const [keep, setKeep] = useState<string[]>(() => product?.images.map((i) => i.image_id) ?? []);
  const [files, setFiles] = useState<File[]>([]);
  const [fileKey, setFileKey] = useState(0);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const idp = product?.product_id ?? "new";
  const priceVnd = priceOf(price);
  const imageCount = keep.length + files.length;
  const ok = name.trim().length > 0 && validPrice(priceVnd) && imageCount >= 1 && imageCount <= MAX_IMAGES;
  const changed =
    !product ||
    name.trim() !== product.name ||
    priceVnd !== product.price_vnd ||
    files.length > 0 ||
    keep.length !== product.images.length;

  return (
    <form
      className="flex flex-col gap-2"
      data-testid={product ? "product-edit-form" : "product-form"}
      onSubmit={async (e) => {
        e.preventDefault();
        if (!ok || !changed) return;
        const jpegs = await Promise.all(files.map(toReferenceJpeg)).catch(() => null);
        if (!jpegs) return setFileErr("Không đọc được ảnh. Chọn ảnh JPEG hoặc PNG.");
        setFileErr(null);
        onSubmit({ name: name.trim(), price_vnd: priceVnd, keep, jpegs });
      }}
    >
      <Label htmlFor={`product-name-${idp}`}>Tên sản phẩm</Label>
      <Input id={`product-name-${idp}`} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      <Label htmlFor={`product-price-${idp}`}>Giá (VND)</Label>
      <Input id={`product-price-${idp}`} inputMode="numeric" placeholder="Ví dụ: 250000" value={price} onChange={(e) => setPrice(e.target.value)} />
      {price && !validPrice(priceVnd) && <p className="text-sm text-red-600">Giá từ 1 ₫ tới 1.000.000.000 ₫.</p>}
      {product && product.images.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {product.images.map((img) => {
            const kept = keep.includes(img.image_id);
            return (
              <figure key={img.image_id} className="flex flex-col items-center gap-1">
                <img src={img.url} alt="" className={kept ? "size-20 rounded object-cover" : "size-20 rounded object-cover opacity-30"} />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setKeep(kept ? keep.filter((k) => k !== img.image_id) : [...keep, img.image_id])}
                >
                  {kept ? "Bỏ ảnh" : "Giữ lại"}
                </Button>
              </figure>
            );
          })}
        </div>
      )}
      <Label htmlFor={`product-images-${idp}`}>{product ? "Thêm ảnh gốc (tối đa 3 ảnh cả thảy)" : "Ảnh gốc (1–3 ảnh)"}</Label>
      <input
        key={fileKey}
        id={`product-images-${idp}`}
        type="file"
        accept="image/jpeg,image/png"
        multiple
        className="text-sm text-slate-600 file:mr-3 file:cursor-pointer file:rounded-lg file:border-0 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100 dark:text-slate-300 dark:file:bg-indigo-950/80 dark:file:text-indigo-300 dark:hover:file:bg-indigo-900"
        onChange={(e) => {
          const list = [...(e.target.files ?? [])];
          const room = MAX_IMAGES - keep.length;
          setFileErr(list.length > room ? `Chọn tối đa ${MAX_IMAGES} ảnh cho một sản phẩm.` : null);
          setFiles(list.slice(0, Math.max(room, 0)));
        }}
      />
      {fileErr && <p className="text-sm text-red-600">{fileErr}</p>}
      {imageCount === 0 && product && <p className="text-sm text-red-600">Sản phẩm cần ít nhất 1 ảnh gốc.</p>}
      {imageCount > MAX_IMAGES && <p className="text-sm text-red-600">Chọn tối đa {MAX_IMAGES} ảnh cho một sản phẩm.</p>}
      {error != null && !isApiError(error, "product_in_use") && <Alert tone="error">{errorMessageVi(error)}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" disabled={pending || !ok || !changed}>
          {pending ? "Đang tải ảnh lên…" : product ? "Lưu thay đổi" : "Thêm sản phẩm"}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>
            Hủy
          </Button>
        )}
        {files.length > 0 && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setFiles([]);
              setFileKey(fileKey + 1);
            }}
          >
            Bỏ ảnh đã chọn
          </Button>
        )}
      </div>
    </form>
  );
}

/** One product with Sửa and Xóa; both locked while an order uses it (`in_use`). */
function ProductCard({ product }: { product: Product }) {
  const [editing, setEditing] = useState(false);
  const update = useUpdateProduct();
  const del = useDeleteProduct();
  const locked = product.in_use;
  const error = update.error ?? del.error;
  return (
    <Card data-testid={`product-card-${product.product_id}`}>
      <CardContent className="flex flex-col gap-2 pt-4">
        {editing && !locked ? (
          <ProductForm
            product={product}
            pending={update.isPending}
            error={update.error}
            onCancel={() => setEditing(false)}
            onSubmit={(v) =>
              update.mutate(
                {
                  product_id: product.product_id,
                  name: v.name !== product.name ? v.name : undefined,
                  price_vnd: v.price_vnd !== product.price_vnd ? v.price_vnd : undefined,
                  image_ids: v.jpegs.length > 0 || v.keep.length !== product.images.length ? v.keep : undefined,
                  files: v.jpegs,
                },
                { onSuccess: () => setEditing(false) },
              )
            }
          />
        ) : (
          <>
            <div className="flex items-center gap-2">
              <span className="font-semibold text-slate-900 dark:text-slate-100">{product.name}</span>
              <span className="text-sm font-medium text-indigo-600 dark:text-indigo-400">{formatVnd(product.price_vnd)}</span>
              {product.is_sample && <Badge variant="secondary">Mẫu</Badge>}
            </div>
            <div className="flex flex-wrap gap-2">
              {product.images.map((img) => (
                <img key={img.image_id} src={img.url} alt="" className="size-20 rounded-xl border border-slate-200 object-cover shadow-2xs dark:border-slate-700" />
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={locked || del.isPending}
                onClick={() => {
                  update.reset();
                  setEditing(true);
                }}
              >
                Sửa
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={locked || del.isPending}
                onClick={() => {
                  if (window.confirm("Xóa sản phẩm này? Không hoàn tác được.")) del.mutate(product.product_id);
                }}
              >
                Xóa
              </Button>
              {locked && <span className="text-xs text-slate-500 dark:text-slate-400">{PRODUCT_LOCKED_VI}</span>}
            </div>
          </>
        )}
        {error != null && (isApiError(error, "product_in_use") ? <Alert tone="warning">{PRODUCT_LOCKED_VI}</Alert> : !editing && <Alert tone="error">{errorMessageVi(error)}</Alert>)}
      </CardContent>
    </Card>
  );
}

/** Seller products with 1–3 reference photos. */
export default function ProductsPage() {
  const products = useProducts();
  const create = useCreateProduct();
  const [formKey, setFormKey] = useState(0);
  const [query, setQuery] = useState("");
  const all = products.data?.items ?? [];
  const found = all.filter((p) => matchProductName(p.name, query));
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Thêm sản phẩm</CardTitle>
        </CardHeader>
        <CardContent>
          <ProductForm
            key={formKey}
            pending={create.isPending}
            error={create.error}
            onSubmit={(v) => create.mutate({ name: v.name, price_vnd: v.price_vnd, files: v.jpegs }, { onSuccess: () => setFormKey(formKey + 1) })}
          />
        </CardContent>
      </Card>
      <SearchBox value={query} onChange={setQuery} placeholder="Tìm theo tên sản phẩm" />
      {all.length > 0 && found.length === 0 && <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">{NOT_FOUND_VI}</p>}
      <div className="grid items-start gap-4 md:grid-cols-2">
        {found.map((p) => (
          <ProductCard key={p.product_id} product={p} />
        ))}
      </div>
    </div>
  );
}
