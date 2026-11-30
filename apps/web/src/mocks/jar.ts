/**
 * Stand-in for the tk_buyer / tk_seller cookies while mocking. The buyer cookie lives in sessionStorage so each
 * tab acts as its own device (a handoff opened in a second tab moves the session away from the first); the seller
 * cookie lives in localStorage so a login survives new tabs.
 */
const BUYER = "tk-mock-buyer";
const SELLER = "tk-mock-seller";

export interface BuyerCookie {
  request_id: string;
  dev: string;
}

function read<T>(store: Storage | undefined, key: string): T | null {
  try {
    const raw = store?.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function write(store: Storage | undefined, key: string, value: unknown): void {
  try {
    if (value === null) store?.removeItem(key);
    else store?.setItem(key, JSON.stringify(value));
  } catch {
    /* storage blocked */
  }
}

export const getBuyerCookie = () => read<BuyerCookie>(globalThis.sessionStorage, BUYER);
export const setBuyerCookie = (c: BuyerCookie | null) => write(globalThis.sessionStorage, BUYER, c);
export const getSellerCookie = () => read<{ shop_id: string }>(globalThis.localStorage, SELLER);
export const setSellerCookie = (c: { shop_id: string } | null) => write(globalThis.localStorage, SELLER, c);

export function clearJar(): void {
  setBuyerCookie(null);
  setSellerCookie(null);
}
