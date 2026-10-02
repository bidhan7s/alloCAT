import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { setAccessToken, useAccessToken } from "../../lib/session";
import { ApiError, login, request } from "./api";
import { AuthContext, type AuthState } from "./context";
import type { Credentials, User } from "./types";

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const accessToken = useAccessToken();
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthState["status"]>("anonymous");
  const [message, setMessage] = useState("");
  const session = useRef({ token: "", controller: new AbortController(), expiresAt: 0 });
  const [expiresAt, setExpiresAt] = useState(0);

  const clear = useCallback((reason = "") => {
    session.current.controller.abort();
    setAccessToken(null);
    session.current = { token: "", controller: new AbortController(), expiresAt: 0 };
    setUser(null);
    setStatus("anonymous");
    setExpiresAt(0);
    setMessage(reason);
    navigate("/login", { replace: true });
  }, [navigate]);

  // Reservation requests still use the shared token store. When that client
  // invalidates the session on 401, clear the identity used by route guards too.
  useEffect(() => {
    if (accessToken === null && session.current.token) {
      clear("You've been signed out. Please sign in again.");
    }
  }, [accessToken, clear]);

  const protectedRequest = useCallback(async <T,>(path: string, options: RequestInit = {}): Promise<T> => {
    const current = session.current;
    if (!current.token) throw new ApiError(401, "AUTHENTICATION_REQUIRED", "Please sign in to continue.");
    if (Date.now() >= current.expiresAt) {
      clear("Your session has expired. Please sign in again.");
      throw new ApiError(401, "TOKEN_EXPIRED", "Your session has expired. Please sign in again.");
    }
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${current.token}`);
    try {
      const signal = options.signal ? AbortSignal.any([options.signal, current.controller.signal]) : current.controller.signal;
      const data = await request<T>(path, { ...options, headers, signal });
      if (current !== session.current) throw new DOMException("Session ended", "AbortError");
      return data;
    } catch (error) {
      if (current === session.current && error instanceof ApiError && error.status === 401) clear(error.message);
      throw error;
    }
  }, [clear]);

  const loadUser = useCallback(async () => {
    const current = session.current;
    setStatus("loadingUser");
    try {
      const profile = await protectedRequest<User>("/v1/users/me");
      if (current !== session.current) return;
      setUser(profile);
      setStatus("authenticated");
      setMessage("");
    } catch (error) {
      if (current === session.current) setMessage(error instanceof Error ? error.message : "Unable to load your account.");
      throw error;
    }
  }, [protectedRequest]);

  const signIn = useCallback(async (credentials: Credentials) => {
    session.current.controller.abort();
    const current = { token: "", controller: new AbortController(), expiresAt: 0 };
    session.current = current;
    setAccessToken(null);
    setUser(null);
    setExpiresAt(0);
    setStatus("signingIn");
    setMessage("");
    try {
      const startedAt = Date.now();
      const result = await login(credentials, current.controller.signal);
      if (current !== session.current) throw new DOMException("Session ended", "AbortError");
      current.token = result.accessToken;
      setAccessToken(result.accessToken); // ponytail: bridge to lib/session store until SCRUM-51 unifies sessions
      current.expiresAt = startedAt + result.expiresIn * 1000;
      setExpiresAt(current.expiresAt);
      await loadUser();
    } catch (error) {
      if (current === session.current && !current.token) setStatus("anonymous");
      throw error;
    }
  }, [loadUser]);

  useEffect(() => {
    if (!expiresAt) return;
    const expire = () => {
      if (Date.now() >= expiresAt) clear("Your session has expired. Please sign in again.");
    };
    const timer = window.setTimeout(expire, Math.max(0, expiresAt - Date.now()));
    window.addEventListener("focus", expire);
    return () => { window.clearTimeout(timer); window.removeEventListener("focus", expire); };
  }, [expiresAt, clear]);
  useEffect(() => () => { session.current.controller.abort(); }, []);

  return <AuthContext.Provider value={{ user, status, message, signIn, retryUser: loadUser, signOut: () => clear(), request: protectedRequest }}>{children}</AuthContext.Provider>;
}
