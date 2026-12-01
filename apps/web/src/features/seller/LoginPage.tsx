import { Store } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { mockedGroups } from "@/api/mode";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { normalizePhone } from "@/lib/phone";
import { useLogin } from "@/queries/seller";

const DEMO = { phone: "0912345678", password: "demo1234" };

export default function LoginPage() {
  const login = useLogin();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/seller/requests";
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const go = (p: string, pw: string) =>
    login.mutate({ phone: normalizePhone(p) ?? p, password: pw }, { onSuccess: () => navigate(from, { replace: true }) });
  const err = login.error;
  return (
    <Card className="animate-fade-in mx-auto max-w-sm overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <Store className="size-3.5" aria-hidden />
          Kênh người bán
        </div>
        <CardTitle>Đăng nhập người bán</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            go(phone, password);
          }}
        >
          <Label htmlFor="phone">Số điện thoại</Label>
          <Input id="phone" type="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
          <Label htmlFor="password">Mật khẩu</Label>
          <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          {err && (
            <Alert tone="error">
              {isApiError(err, "login_locked") ? `Bạn nhập sai quá nhiều lần. Thử lại sau ${Math.ceil((err.details.retry_after_s ?? 60) / 60)} phút.` : errorMessageVi(err)}
            </Alert>
          )}
          <Button type="submit" disabled={login.isPending}>
            Đăng nhập
          </Button>
          {mockedGroups().includes("seller") && (
            <Button type="button" variant="outline" onClick={() => go(DEMO.phone, DEMO.password)}>
              Dùng tài khoản dùng thử
            </Button>
          )}
          <Link to="/seller/register" className="text-center text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400">
            Chưa có tài khoản? Đăng ký
          </Link>
        </form>
      </CardContent>
    </Card>
  );
}
