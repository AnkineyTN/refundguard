import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { usePublicConfig } from "@/queries/public";
import { useDemoLogin, useSellerLogin, useSellerMe } from "@/queries/seller";

/** W-20 */
export default function LoginPage() {
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/seller";
  const me = useSellerMe();
  const config = usePublicConfig();
  const login = useSellerLogin();
  const demo = useDemoLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  if (me.isSuccess) return <Navigate to={from} replace />;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate({ email, password }, { onSuccess: () => navigate(from, { replace: true }) });
  };
  return (
    <Card className="mx-auto max-w-sm">
      <CardHeader>
        <CardTitle>Đăng nhập người bán</CardTitle>
        <CardDescription>Xem và quyết định các yêu cầu hoàn tiền của shop.</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="flex flex-col gap-3" onSubmit={submit}>
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" />
          <Label htmlFor="password">Mật khẩu</Label>
          <Input id="password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          {login.isError && <Alert tone="error">{login.error && "status" in login.error && login.error.status === 401 ? "Sai email hoặc mật khẩu." : errorMessageVi(login.error)}</Alert>}
          <Button type="submit" disabled={login.isPending}>
            {login.isPending ? "Đang đăng nhập…" : "Đăng nhập"}
          </Button>
          {config.data?.demoMode && (
            <Button variant="outline" disabled={demo.isPending} onClick={() => demo.mutate(undefined, { onSuccess: () => navigate(from, { replace: true }) })}>
              Đăng nhập tài khoản demo
            </Button>
          )}
        </form>
      </CardContent>
    </Card>
  );
}
