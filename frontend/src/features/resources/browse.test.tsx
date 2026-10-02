import { StrictMode } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../../App";
import { AuthProvider } from "../auth/AuthProvider";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import type { BrowseResource, BrowseResponse } from "./browseTypes";

const room: BrowseResource = {
  id: "1", name: "Library Study Room", kind: "ROOM", category: "group-study",
  equipmentType: null, location: "Library, floor 2", capacity: 6, features: ["whiteboard"],
  status: "ACTIVE", createdAt: "2026-10-01T00:00:00Z", updatedAt: "2026-10-01T00:00:00Z",
};
const camera: BrowseResource = { ...room, id: "2", name: "Camera kit", kind: "EQUIPMENT",
  category: "cameras", equipmentType: "camera", capacity: null, features: [] };
const profile = { id: "7", name: "Alex", email: "alex@example.com", role: "student" as const };
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { "Content-Type": "application/json" },
});
function listing(items = [room, camera]): BrowseResponse {
  return { items: items.map(item => ({ ...item, isAvailable: null, nextAvailableTime: null })),
    filters: { category: null, minCapacity: null, features: [], equipmentType: null,
      startTime: null, endTime: null, availableOnly: null },
    pagination: { page: 1, pageSize: 20, totalItems: items.length, totalPages: items.length ? 1 : 0 } };
}
function mount(request: AuthState["request"], path = "/resources") {
  const auth: AuthState = { user: profile, status: "authenticated", message: "", request,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn() };
  return render(<MemoryRouter initialEntries={[path]}><AuthContext.Provider value={auth}><App /></AuthContext.Provider></MemoryRouter>);
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads the catalog, opens details, preserves filters and reuses the cached list", async () => {
  const request = vi.fn().mockImplementation((path: string) => Promise.resolve(
    path.startsWith("/v1/resources/1") ? room : listing([room]),
  ));
  mount(request, "/resources?category=group-study");
  expect(screen.getByText("Loading resources...")).toBeTruthy();
  await screen.findByRole("heading", { name: room.name });
  expect(screen.getByText("6 people")).toBeTruthy();
  await userEvent.click(screen.getByRole("link", { name: `View details for ${room.name}` }));
  await screen.findByRole("link", { name: "Reserve Room" });
  expect(request.mock.calls[1][0]).toBe("/v1/resources/1");
  expect(screen.getByRole("link", { name: /Back to Resources/ }).getAttribute("href")).toBe("/resources?category=group-study");
  const booking = new URL(screen.getByRole("link", { name: "Reserve Room" }).getAttribute("href")!, "http://localhost");
  expect(booking.pathname).toBe("/reserve");
  expect(booking.searchParams.get("resourceId")).toBe("1");
  expect(booking.searchParams.get("name")).toBe(room.name);
  await userEvent.click(screen.getByRole("link", { name: /Back to Resources/ }));
  await screen.findByRole("link", { name: `View details for ${room.name}` });
  expect(request).toHaveBeenCalledTimes(2);
});

it("omits capacity for equipment and disables booking for maintenance", async () => {
  mount(vi.fn().mockResolvedValue({ ...camera, status: "MAINTENANCE" }), "/resources/2");
  await screen.findByRole("heading", { name: camera.name });
  expect(screen.queryByText("Capacity")).toBeNull();
  expect(screen.getByText("No features listed.")).toBeTruthy();
  expect(screen.getByText("Maintenance")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Reserve Equipment" }) as HTMLButtonElement).disabled).toBe(true);
});

it("preserves bigint IDs without linking to a booking page that cannot accept them", async () => {
  const large = { ...room, id: "9007199254740993" };
  const request = vi.fn().mockResolvedValue(large);
  mount(request, `/resources/${large.id}`);
  await screen.findByRole("heading", { name: room.name });
  expect(request.mock.calls[0][0]).toBe(`/v1/resources/${large.id}`);
  expect((screen.getByRole("button", { name: "Reserve Room" }) as HTMLButtonElement).disabled).toBe(true);
});

it("shows catalog failures and retries successfully", async () => {
  const request = vi.fn().mockRejectedValueOnce(new Error("Unable to connect."))
    .mockResolvedValueOnce(listing());
  mount(request);
  await screen.findByRole("alert");
  await userEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByRole("heading", { name: camera.name });
  expect(request).toHaveBeenCalledTimes(2);
});

it.each(["/resources", "/resources?category=group-study"])("explains empty results at %s", async path => {
  mount(vi.fn().mockResolvedValue(listing([])), path);
  await screen.findByText(path.includes("?") ? "No resources match your filters." : "No resources are listed yet.");
});

it.each(["/resources/no-such-id", "/resources/9223372036854775808"])("rejects invalid detail IDs at %s without requesting", path => {
  const request = vi.fn();
  mount(request, path);
  expect(screen.getByText("Resource not found.")).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

it("distinguishes missing resources from retryable detail failures", async () => {
  const request = vi.fn().mockRejectedValueOnce(new Error("Offline"))
    .mockRejectedValueOnce(new ApiError(404, "RESOURCE_NOT_FOUND", "Resource not found."));
  mount(request, "/resources/3");
  await screen.findByText("Resource could not load.");
  await userEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("Resource not found.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("applies combined filters, resets pagination and clears unsaved inputs", async () => {
  const request = vi.fn().mockResolvedValue(listing());
  mount(request, "/resources?page=2");
  await screen.findByRole("heading", { name: camera.name });
  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "cameras" } });
  fireEvent.change(screen.getByLabelText("Equipment type"), { target: { value: "camera" } });
  await userEvent.click(screen.getByRole("checkbox", { name: "Tripod" }));
  await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(request.mock.calls[1][0]).toBe("/v1/resources?category=cameras&equipmentType=camera&features=tripod");
  await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
  expect(request.mock.calls[2][0]).toBe("/v1/resources");
  fireEvent.change(screen.getByLabelText("Equipment type"), { target: { value: "unsaved" } });
  await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect((screen.getByLabelText("Equipment type") as HTMLInputElement).value).toBe("");
});

it("validates paired times and sends timezone-aware availability parameters", async () => {
  const request = vi.fn().mockResolvedValue(listing());
  mount(request);
  await screen.findByRole("heading", { name: room.name });
  const start = new Date(Date.now() + 86400000); start.setHours(14, 0, 0, 0);
  const local = `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, "0")}-${String(start.getDate()).padStart(2, "0")}`;
  fireEvent.change(screen.getByLabelText("Start"), { target: { value: `${local}T14:00` } });
  await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(screen.getByRole("alert").textContent).toContain("both a start and end");
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByLabelText("End"), { target: { value: `${local}T15:00` } });
  await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  const params = new URLSearchParams(request.mock.calls[1][0].split("?")[1]);
  expect(params.get("startTime")).toBe(start.toISOString());
  expect(params.get("availableOnly")).toBe("true");
});

it("requests the next page while preserving category filters", async () => {
  const data = listing([room]);
  data.pagination = { page: 1, pageSize: 1, totalItems: 2, totalPages: 2 };
  const request = vi.fn().mockResolvedValue(data);
  mount(request, "/resources?category=group-study&pageSize=1");
  await screen.findByRole("button", { name: "Next" });
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(request.mock.calls[1][0]).toBe("/v1/resources?category=group-study&pageSize=1&page=2");
});

it("clears cached private data across sign-out and a new sign-in", async () => {
  let catalogCalls = 0;
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    const path = String(input);
    if (path.endsWith("/auth/login")) return Promise.resolve(json({ accessToken: "test", expiresIn: 1800 }));
    if (path.endsWith("/users/me")) return Promise.resolve(json(profile));
    catalogCalls += 1;
    return Promise.resolve(json(listing(catalogCalls === 1 ? [room] : [camera])));
  }));
  render(<MemoryRouter initialEntries={["/login"]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
  async function login() {
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: profile.email } });
    fireEvent.change(screen.getByLabelText("Password", { exact: true }), { target: { value: "password" } });
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  }
  await login(); await screen.findByRole("heading", { name: room.name });
  await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(screen.queryByText(room.name)).toBeNull();
  await login(); await screen.findByRole("heading", { name: camera.name });
  expect(catalogCalls).toBe(2); expect(screen.queryByText(room.name)).toBeNull();
});

it("ignores a late response from a filter that is no longer selected", async () => {
  let resolve!: (data: BrowseResponse) => void;
  const request = vi.fn().mockImplementationOnce(() => new Promise<BrowseResponse>(done => { resolve = done; }))
    .mockResolvedValueOnce(listing([camera]));
  mount(request);
  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "cameras" } });
  await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await screen.findByRole("heading", { name: camera.name });
  await act(async () => resolve(listing([room])));
  expect(screen.queryByText(room.name)).toBeNull();
});

it("loads protected catalog data under React StrictMode", async () => {
  const auth: AuthState = { user: profile, status: "authenticated", message: "",
    request: vi.fn().mockResolvedValue(listing([room])), signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn() };
  render(<StrictMode><MemoryRouter initialEntries={["/resources"]}><AuthContext.Provider value={auth}><App /></AuthContext.Provider></MemoryRouter></StrictMode>);
  await screen.findByRole("heading", { name: room.name });
});
