import { Store } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { normalizePhone } from "@/lib/phone";
import { useRegister } from "@/queries/seller";

export default function RegisterPage() {
  const reg = useRegister();
  const navigate = useNavigate();
  const [f, setF] = useState({ full_name: "", phone: "", email: "", shop_name: "", password: "" });
  const [phoneErr, setPhoneErr] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Card className="animate-fade-in mx-auto max-w-sm overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <Store className="size-3.5" aria-hidden />
          Tạo gian hàng
        </div>
        <CardTitle>Đăng ký shop</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const phone = normalizePhone(f.phone);
            setPhoneErr(!phone);
            if (!phone) return;
            reg.mutate(
              { ...f, phone, email: f.email.trim().toLowerCase(), full_name: f.full_name.trim(), shop_name: f.shop_name.trim() },
              { onSuccess: () => navigate("/seller/products") },
            );
          }}
        >
          <Label htmlFor="full-name">Họ tên</Label>
          <Input id="full-name" required maxLength={100} value={f.full_name} onChange={set("full_name")} />
          <Label htmlFor="shop-name">Tên shop</Label>
          <Input id="shop-name" required maxLength={80} value={f.shop_name} onChange={set("shop_name")} />
          <Label htmlFor="reg-phone">Số điện thoại</Label>
          <Input id="reg-phone" type="tel" required value={f.phone} onChange={set("phone")} />
          {phoneErr && <p className="text-sm text-rose-600 dark:text-rose-400">Số điện thoại gồm 10 chữ số, bắt đầu bằng 0.</p>}
          <Label htmlFor="reg-email">Email</Label>
          <Input id="reg-email" type="email" required maxLength={254} autoComplete="email" value={f.email} onChange={set("email")} />
          <Label htmlFor="reg-password">Mật khẩu (ít nhất 8 ký tự)</Label>
          <Input id="reg-password" type="password" required minLength={8} maxLength={72} value={f.password} onChange={set("password")} />
          {reg.isError && <Alert tone="error">{isApiError(reg.error, "phone_taken") ? "Số điện thoại này đã đăng ký." : errorMessageVi(reg.error)}</Alert>}
          <Button type="submit" disabled={reg.isPending}>
            Đăng ký
          </Button>
          <Link to="/seller/login" className="text-center text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400">
            Đã có tài khoản? Đăng nhập
          </Link>
        </form>
      </CardContent>
    </Card>
  );
}
