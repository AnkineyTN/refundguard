import { Link, useParams } from "react-router";

/** W-13/W-14 arrive in Slice 2 (B5). */
export default function CapturePage() {
  const { requestCode = "" } = useParams();
  return (
    <p className="p-6 text-center text-sm">
      Màn hình chụp đang được hoàn thiện. <Link className="underline" to={`/r/${requestCode}`}>Quay lại hồ sơ</Link>
    </p>
  );
}
