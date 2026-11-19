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

  async function upstream(name: string) {
    const server = createHttpServer(async (request, response) => {
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      received.push(name);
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
    "/api/v1/reservations", "/api/v1/reservations?page=2",
    "/api/v1/reservations/42/cancel", "/api/v1/reservations/availability",
    "/api/v1/reservations/booking-rules", "/api/v1/reservations/42/check-in",
  ])("routes %s to Reservation and preserves the request", async (path) => {
    await start("reservation_service");
    const response = await fetch(`${base}${path}`, {
      method: "POST", headers: { Authorization: "Bearer example", "Content-Type": "application/json" },
      body: JSON.stringify({ resourceId: 12 }),
    });
    expect(await response.json()).toEqual({
      service: "reservation", path, method: "POST", authorization: "Bearer example",
      body: '{"resourceId":12}',
    });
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
