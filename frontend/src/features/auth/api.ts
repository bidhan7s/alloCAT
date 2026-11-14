import { apiBaseUrl } from "../../api";
import type { Credentials, LoginResponse, Registration, User } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public fieldErrors: Record<string, string> = {},
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  // Callers use API-relative paths only; never forward a bearer token to arbitrary URLs.
  if (!path.startsWith("/") || path.startsWith("//") || path.includes(":") || path.includes("..")) {
    throw new Error("Use an API-relative path.");
  }
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { ...options, cache: "no-store", redirect: "error" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "NETWORK_ERROR", "Unable to connect. Please try again.");
  }
  if (response.ok && response.headers.get("Content-Type")?.split(";")[0].trim() === "image/svg+xml") {
    return await response.blob() as T;
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const fields: Record<string, string> = {};
    for (const entry of Array.isArray(detail?.fieldErrors) ? detail.fieldErrors : []) {
      if (entry && typeof entry.field === "string" && typeof entry.message === "string") {
        fields[entry.field] = entry.message;
      }
    }
    const details = detail?.details && typeof detail.details === "object" && !Array.isArray(detail.details)
      ? detail.details : {};
    const fallback = response.status === 401 ? "Please sign in again." : response.status === 403
      ? "You do not have permission to perform this action." : "Something went wrong. Please try again.";
    const code = typeof detail?.code === "string" && detail.code.trim() ? detail.code : "REQUEST_FAILED";
    const message = typeof detail === "string" ? detail : detail?.message;
    throw new ApiError(response.status, code,
      response.status >= 500 || typeof message !== "string" || !message.trim() ? fallback : message, fields, details);
  }
  if (response.status === 204) return undefined as T;
  if (body === null) throw new ApiError(0, "INVALID_RESPONSE", "Something went wrong. Please try again.");
  return body as T;
}

function post<T>(path: string, body: unknown, signal: AbortSignal) {
  return request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
}

export const login = (data: Credentials, signal: AbortSignal) => post<LoginResponse>("/v1/auth/login", data, signal);
export const register = (data: Registration, signal: AbortSignal) => post<User>("/v1/auth/register", data, signal);
