// Session token lives in memory only (specs/authentication-design.md):
// never localStorage, sessionStorage, cookies, or URLs. Niraj's auth forms
// set it on login; protected reads use it; a 401 clears it.
import { useSyncExternalStore } from "react";

let accessToken: string | null = null;
const listeners = new Set<() => void>();

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useAccessToken(): string | null {
  return useSyncExternalStore(subscribe, getAccessToken);
}

// Dev-only handle so browser tests can sign in until the auth UI lands.
declare global {
  interface Window {
    __allocatSetToken?: (token: string | null) => void;
  }
}
if (import.meta.env.DEV) {
  window.__allocatSetToken = setAccessToken;
}
