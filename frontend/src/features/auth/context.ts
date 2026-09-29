import { createContext, useContext } from "react";
import type { Credentials, User } from "./types";

export interface AuthState {
  user: User | null;
  status: "anonymous" | "signingIn" | "loadingUser" | "authenticated";
  message: string;
  signIn: (credentials: Credentials) => Promise<void>;
  retryUser: () => Promise<void>;
  signOut: () => void;
  request: <T>(path: string, options?: RequestInit) => Promise<T>;
}
export const AuthContext = createContext<AuthState | null>(null);
export function useAuth() {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside AuthProvider");
  return auth;
}
