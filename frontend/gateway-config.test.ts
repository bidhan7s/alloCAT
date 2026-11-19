// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const root = resolve(import.meta.dirname, "..");

function read(path: string) {
  return readFileSync(resolve(root, path), "utf8");
}

function serviceBlock(compose: string, name: string) {
  const heading = `  ${name}:\n`;
  const start = compose.indexOf(heading);
  expect(start, `Missing ${name} service`).toBeGreaterThanOrEqual(0);
  const remainder = compose.slice(start + heading.length);
  const next = remainder.search(/^ {2}[\w-]+:|^networks:/m);
  return next < 0 ? remainder : remainder.slice(0, next);
}

describe("browser gateway port", () => {
  it("maps the browser port to the Nginx listener used by integration tests", () => {
    const dockerfile = read("frontend/Dockerfile.production");
    const exposed = dockerfile.match(/^EXPOSE (\d+)$/m);
    expect(exposed, "Production frontend must expose one port").not.toBeNull();
    const port = exposed![1];

    expect(read("frontend/nginx.conf")).toMatch(new RegExp(`^\\s*listen ${port};`, "m"));
    const browser = serviceBlock(read("reservation-service/compose.browser.yml"), "frontend-proxy");
    expect(browser).toContain(`127.0.0.1:5183:${port}`);
    expect(browser).toMatch(/waitlist:\s*\{condition: service_healthy\}/);
    const integration = serviceBlock(read("reservation-service/compose.integration.yml"), "live-tests");
    expect(integration).toContain(`LIVE_FRONTEND_API_URL: http://frontend-proxy:${port}`);
  });
});
