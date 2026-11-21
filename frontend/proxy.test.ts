// @vitest-environment node
import { Buffer } from "node:buffer";
import { createServer as createHttpServer, type Server } from "node:http";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createServer, type ViteDevServer } from "vite";
import { createApiProxy } from "./proxy";

describe("actual Vite API forwarding", () => {
  const upstreams: Server[] = [];
  let vite: ViteDevServer | undefined;
  let backend: string;
  let reservation: string;
  let waitlist: string;
  let base: string;
  const received: string[] = [];
  const responses = new Map<string, { status: number; body: unknown; headers?: Record<string, string> }>();

  async function upstream(name: string) {
    const server = createHttpServer(async (request, response) => {
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      received.push(name);
      const scripted = responses.get(`${name}:${request.method}:${request.url}`);
      if (scripted) {
        response.writeHead(scripted.status, {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
          ...scripted.headers,
        });
        response.end(JSON.stringify(scripted.body));
        return;
      }
      response.writeHead(request.url?.endsWith("/unavailable") ? 503 : 200, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      });
      response.end(JSON.stringify({
        service: name, path: request.url, method: request.method,
        authorization: request.headers.authorization,
        body: Buffer.concat(chunks).toString(),
      }));
    });
    upstreams.push(server);
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("Missing upstream address");
    return `http://127.0.0.1:${address.port}`;
  }

  async function start(source?: string) {
    vite = await createServer({
      configFile: false, envFile: false,
      // These tests only use the proxy; scanning the app adds unrelated work.
      optimizeDeps: { noDiscovery: true, include: [] },
      server: {
        host: "127.0.0.1", port: 0, watch: null,
        proxy: createApiProxy({
          RESERVATION_ROUTING_SOURCE: source,
          BACKEND_PROXY_TARGET: backend, RESERVATION_PROXY_TARGET: reservation,
          WAITLIST_PROXY_TARGET: waitlist,
        }),
      },
    });
    await vite.listen();
    const address = vite.httpServer?.address();
    if (!address || typeof address === "string") throw new Error("Missing proxy address");
    base = `http://127.0.0.1:${address.port}`;
  }

  beforeEach(async () => {
    received.length = 0;
    responses.clear();
    backend = await upstream("backend");
    reservation = await upstream("reservation");
    waitlist = await upstream("waitlist");
  });

  afterEach(async () => {
    await vite?.close();
    vite = undefined;
    await Promise.all(upstreams.splice(0).map((server) => new Promise<void>((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
      server.closeAllConnections();
    })));
  });

  it("keeps legacy booking requests on backend until cutover is selected", async () => {
    await start();
    const response = await fetch(`${base}/api/v1/reservations`, { method: "POST" });
    expect(await response.json()).toMatchObject({ service: "backend" });
  });

  it.each([
    ["/api/v1/reservations", "POST"],
    ["/api/v1/reservations?limit=20&offset=20", "GET"],
    ["/api/v1/reservations/42/cancel", "POST"],
    ["/api/v1/reservations/availability", "GET"],
    ["/api/v1/reservations/booking-rules", "GET"],
    ["/api/v1/reservations/42/check-in", "POST"],
    ["/api/v1/reservations/offers", "GET"],
    ["/api/v1/reservations/offers/9223372036854775807", "GET"],
    ["/api/v1/reservations/offers/9223372036854775807/claim", "POST"],
    ["/api/v1/reservations/offers/9223372036854775807/decline", "POST"],
  ])("routes %s %s to Reservation and preserves the request", async (path, method) => {
    await start("reservation_service");
    const body = method === "POST" ? JSON.stringify({ resourceId: 12 }) : undefined;
    const response = await fetch(`${base}${path}`, {
      method, headers: { Authorization: "Bearer example", "Content-Type": "application/json" }, body,
    });
    expect(await response.json()).toEqual({
      service: "reservation", path, method, authorization: "Bearer example", body: body ?? "",
    });
    expect(received).toEqual(["reservation"]);
  });

  it.each([
    "/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/users/me",
    "/api/v1/resources", "/api/v1/resources/12", "/api/v1/resources/availability?availableOnly=true",
    "/api/health/live", "/api/v1/reservations-other", "/api/v1/waitlists-other", "/api/v1/notifications-other",
  ])("keeps %s on backend after cutover", async (path) => {
    await start("reservation_service");
    expect(await (await fetch(`${base}${path}`)).json()).toMatchObject({ service: "backend" });
  });

  it("preserves service failures without retrying against legacy storage", async () => {
    await start("reservation_service");
    const response = await fetch(`${base}/api/v1/reservations/unavailable`);
    expect(response.status).toBe(503);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(await response.json()).toMatchObject({ service: "reservation" });
    expect(received).toEqual(["reservation"]);
  });

  // Exercise the real gateway with controlled upstream errors. Service tests
  // separately verify when each error is produced by the booking rules.
  it.each<{
    path: string;
    method: string;
    status: number;
    code: string;
    message: string;
    headers?: Record<string, string>;
    details?: Record<string, string>;
    fieldErrors?: { field: string; code: string; message: string }[];
    retryable?: boolean;
  }>([
    { path: "/api/v1/reservations", method: "GET", status: 401,
      code: "INVALID_OR_INACTIVE_ACCOUNT", message: "Please sign in again.",
      headers: { "WWW-Authenticate": "Bearer" } },
    { path: "/api/v1/reservations", method: "POST", status: 403,
      code: "STUDENT_ROLE_REQUIRED", message: "A student account is required." },
    { path: "/api/v1/reservations/offers/42", method: "GET", status: 404,
      code: "OFFER_NOT_FOUND", message: "That offer could not be found." },
    { path: "/api/v1/reservations", method: "POST", status: 409,
      code: "RESERVATION_CONFLICT", message: "That time slot is already booked.",
      details: { conflictingStart: "2026-11-21T10:00:00Z", conflictingEnd: "2026-11-21T11:00:00Z" } },
    { path: "/api/v1/reservations", method: "POST", status: 422,
      code: "VALIDATION_ERROR", message: "Check the highlighted fields.",
      fieldErrors: [{ field: "resourceId", code: "GREATER_THAN", message: "Input should be greater than 0" }] },
    { path: "/api/v1/notifications?limit=20&offset=0", method: "GET", status: 503,
      code: "ACCOUNT_CHECK_UNAVAILABLE", message: "Your account could not be verified. Please try again.",
      retryable: true, headers: { "Retry-After": "5" } },
  ])("preserves $status $code through the gateway without fallback", async (scenario) => {
    const body = { detail: {
      code: scenario.code, message: scenario.message, fieldErrors: scenario.fieldErrors ?? [],
      ...(scenario.details ? { details: scenario.details } : {}),
      ...(scenario.retryable ? { retryable: true } : {}),
    } };
    responses.set(`reservation:${scenario.method}:${scenario.path}`, {
      status: scenario.status, body, headers: scenario.headers,
    });
    await start("reservation_service");

    const response = await fetch(`${base}${scenario.path}`, {
      method: scenario.method, headers: { Authorization: "Bearer example" },
    });

    expect(response.status).toBe(scenario.status);
    expect(response.headers.get("Content-Type")).toBe("application/json");
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    for (const [name, value] of Object.entries(scenario.headers ?? {})) {
      expect(response.headers.get(name)).toBe(value);
    }
    expect(await response.json()).toEqual(body);
    expect(received).toEqual(["reservation"]);
  });

  it.each([
    ["/api/v1/waitlists", "GET"],
    ["/api/v1/waitlists?refresh=1", "GET"],
    ["/api/v1/waitlists", "POST"],
    ["/api/v1/waitlists/9007199254740993", "DELETE"],
  ])("routes waitlist %s %s independently of booking cutover", async (path, method) => {
    await start();
    const body = method === "POST" ? JSON.stringify({ resourceId: 12,
      desiredStart: "2026-11-01T10:00:00Z", desiredEnd: "2026-11-01T11:00:00Z" }) : undefined;
    const response = await fetch(`${base}${path}`, {
      method, headers: { Authorization: "Bearer example", "Content-Type": "application/json" }, body,
    });
    expect(await response.json()).toEqual({ service: "waitlist", path, method,
      authorization: "Bearer example", body: body ?? "" });
    expect(received).toEqual(["waitlist"]);
  });

  it("preserves a waitlist outage without trying another service", async () => {
    await start("reservation_service");
    const response = await fetch(`${base}/api/v1/waitlists/unavailable`);
    expect(response.status).toBe(503);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(received).toEqual(["waitlist"]);
  });

  it.each([
    ["/api/v1/notifications", "GET"],
    ["/api/v1/notifications?limit=20&offset=20", "GET"],
    ["/api/v1/notifications/9223372036854775807/read", "PATCH"],
  ])("routes notification %s %s to Reservation independently of booking cutover", async (path, method) => {
    await start();
    const response = await fetch(`${base}${path}`, {
      method, headers: { Authorization: "Bearer example" },
    });
    expect(await response.json()).toEqual({
      service: "reservation", path, method, authorization: "Bearer example", body: "",
    });
    expect(received).toEqual(["reservation"]);
  });

  it("preserves a notification outage without trying another service", async () => {
    await start();
    const response = await fetch(`${base}/api/v1/notifications/unavailable`);
    expect(response.status).toBe(503);
    expect(received).toEqual(["reservation"]);
  });

  it("rejects a misspelled source instead of silently routing to another database", () => {
    expect(() => createApiProxy({ RESERVATION_ROUTING_SOURCE: "reservaton_service" })).toThrow(
      "RESERVATION_ROUTING_SOURCE",
    );
  });
});
