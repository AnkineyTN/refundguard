import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { api } from "@/api/http";
import { Alert } from "@/components/ui/alert";
import { forgetBuyerSession } from "@/queries/buyer";

/** /h#<token>: the phone side of the QR. The token is dropped from the URL before it is sent anywhere. */
export default function HandoffRedeemPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const once = useRef(false);

  useEffect(() => {
    if (once.current) return;
    once.current = true;
    const token = window.location.hash.slice(1);
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    if (!/^[A-Za-z0-9_-]{43}$/.test(token)) {
      setError("Mã QR không hợp lệ. Quét lại mã trên máy tính.");
      return;
    }
    api("buyer.redeemHandoff", { body: { token } })
      .then(() => {
        forgetBuyerSession(qc);
        navigate("/capture", { replace: true });
      })
      .catch((e: unknown) => setError(errorMessageVi(e)));
  }, [navigate, qc]);

  if (error) return <Alert tone="error">{error}</Alert>;
  return <p className="p-6 text-center text-sm text-slate-500">Đang chuyển phiên chụp sang điện thoại…</p>;
}
