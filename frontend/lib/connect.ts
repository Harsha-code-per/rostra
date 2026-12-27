const KEY = "rostra_connect";

/** Remembers a request to connect an assistant while the person signs in. Only ever leads back to our own page. */
export const rememberConnect = (request: string) => sessionStorage.setItem(KEY, request);

export function takeConnect(): string | null {
  const request = sessionStorage.getItem(KEY);
  sessionStorage.removeItem(KEY);
  return request && `/connect?request=${encodeURIComponent(request)}`;
}
