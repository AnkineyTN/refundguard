import { useSyncExternalStore } from "react";

/** Width from which the chat is a column beside the page (Tailwind `xl`); below it the chat is a drawer. */
export const WIDE_QUERY = "(min-width: 1280px)";

const subscribe = (notify: () => void) => {
  const mq = globalThis.matchMedia?.(WIDE_QUERY);
  mq?.addEventListener("change", notify);
  return () => mq?.removeEventListener("change", notify);
};
const snapshot = () => globalThis.matchMedia?.(WIDE_QUERY).matches ?? false;

/** True on a wide screen. Without matchMedia (tests, old browsers) it is false: the drawer is the safe layout. */
export function useWide(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}
