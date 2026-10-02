/** Accept only local paths; reject protocol-relative URLs and auth loops. */
export function getReturnTo(state: unknown): string {
  const fallback = "/resources";
  if (!state || typeof state !== "object" || !("returnTo" in state)) return fallback;
  const target = state.returnTo;
  if (typeof target !== "string" || !target.startsWith("/") || target.startsWith("//") || target.includes("\\") ||
    [...target].some(character => character.charCodeAt(0) <= 32 || character.charCodeAt(0) === 127)) return fallback;
  try {
    const url = new URL(target, "https://allocat.invalid");
    if (url.origin !== "https://allocat.invalid" || /^\/(login|register|forbidden)\/*$/i.test(url.pathname)) return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}
