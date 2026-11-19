/** Keep booking writes and catalog reads on the same side of the cutover. */
export function createApiProxy(env: Record<string, string | undefined>): Record<string, string> {
  const source = env.RESERVATION_ROUTING_SOURCE || "backend";
  if (source !== "backend" && source !== "reservation_service") {
    throw new Error("RESERVATION_ROUTING_SOURCE must be backend or reservation_service");
  }

  const backend = env.BACKEND_PROXY_TARGET || "http://localhost:8000";
  const reservation = env.RESERVATION_PROXY_TARGET || "http://localhost:8002";
  const waitlist = env.WAITLIST_PROXY_TARGET || "http://localhost:8001";

  return {
    // Match the collection, query strings, and subpaths, but not similar names.
    "^/api/v1/reservations(?:/|\\?|$)": source === "reservation_service" ? reservation : backend,
    "^/api/v1/waitlists(?:/|\\?|$)": waitlist,
    "^/api/v1/notifications(?:/|\\?|$)": reservation,
    "/api": backend,
  };
}
