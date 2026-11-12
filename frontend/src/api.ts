import { getAccessToken, setAccessToken } from "./lib/session";

export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "/api";

export type ApiRequest = <T>(path: string, options?: RequestInit) => Promise<T>;

export const request: ApiRequest = async <T>(
  path: string,
  options: RequestInit = {},
): Promise<T> => {
  let response: Response;

  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...options,
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "NETWORK_ERROR", "Unable to connect. Check your connection and try again.");
  }

  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = isRecord(body) && isRecord(body.detail) ? body.detail : {};
    const fieldErrors = Array.isArray(detail.fieldErrors)
      ? detail.fieldErrors.filter((entry): entry is FieldError =>
        isRecord(entry) && typeof entry.field === "string"
        && typeof entry.code === "string" && typeof entry.message === "string")
      : [];
    const details = isRecord(detail.details)
      ? Object.fromEntries(Object.entries(detail.details).filter((entry): entry is [string, string] =>
        typeof entry[1] === "string"))
      : {};
    throw new ApiError(
      response.status,
      typeof detail.code === "string" ? detail.code : `HTTP_${response.status}`,
      readErrorMessage(response.status, body),
      fieldErrors,
      details,
    );
  }

  return body as T;
};

export async function getLiveness(): Promise<{ status: string }> {
  const response = await fetch(`${apiBaseUrl}/health/live`);
  if (!response.ok) throw new Error(`Backend returned ${response.status}`);
  return response.json() as Promise<{ status: string }>;
}

export interface FieldError {
  field: string;
  code: string;
  message: string;
}

/** The shared error envelope: { detail: { code, message, fieldErrors, details? } }. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly fieldErrors: FieldError[] = [],
    public readonly details: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface ApiFetchOptions {
  method?: string;
  body?: unknown;
  token?: string | null;
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { method = "GET", body, token = getAccessToken() } = options;

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      method,
      headers: {
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Unable to connect. Check your connection and try again.");
  }

  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON body: fall through to the generic error below.
  }

  if (response.ok) return data as T;

  // An old request must not sign out a session established while it was pending.
  if (response.status === 401 && token && token === getAccessToken()) setAccessToken(null);

  const detail =
    data !== null && typeof data === "object" && "detail" in data
      ? (data as { detail: unknown }).detail
      : null;

  if (detail !== null && typeof detail === "object" && !Array.isArray(detail)) {
    const envelope = detail as {
      code?: unknown;
      message?: unknown;
      fieldErrors?: unknown;
      details?: unknown;
    };
    throw new ApiError(
      response.status,
      typeof envelope.code === "string" ? envelope.code : `HTTP_${response.status}`,
      typeof envelope.message === "string"
        ? envelope.message
        : "Something went wrong. Please try again.",
      Array.isArray(envelope.fieldErrors) ? (envelope.fieldErrors as FieldError[]) : [],
      envelope.details !== null &&
        typeof envelope.details === "object" &&
        !Array.isArray(envelope.details)
        ? (envelope.details as Record<string, string>)
        : {},
    );
  }

  // Endpoints outside the shared envelope return detail as a plain string.
  throw new ApiError(
    response.status,
    `HTTP_${response.status}`,
    typeof detail === "string" ? detail : "Something went wrong. Please try again.",
  );
}

function readErrorMessage(status: number, body: unknown): string {
  if (status === 401) return "You've been signed out. Please sign in again.";
  if (status === 403) return "You don't have access to this page.";

  if (isRecord(body)) {
    const { detail } = body;
    if (typeof detail === "string") return detail;
    if (isRecord(detail) && typeof detail.message === "string") {
      return detail.message;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((entry) => (isRecord(entry) && typeof entry.msg === "string" ? entry.msg : null))
        .filter((message): message is string => message !== null);
      if (messages.length) return messages.join(" ");
    }
  }

  return "Something went wrong. Please try again.";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
