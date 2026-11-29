import { useRouteError } from "react-router";

export function RouteError() {
  const err = useRouteError();
  console.error(err);
  return (
    <div className="mx-auto max-w-md p-6 text-center">
      <p className="font-medium">Đã có lỗi xảy ra.</p>
      <button className="mt-3 underline" onClick={() => location.reload()}>
        Tải lại trang
      </button>
    </div>
  );
}
