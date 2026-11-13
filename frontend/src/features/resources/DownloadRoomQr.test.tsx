import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../../App";
import { AuthContext, type AuthState } from "../auth/context";
import type { BrowseResource } from "./browseTypes";

const room: BrowseResource = {
  id: "9007199254740993", name: "Library room", kind: "ROOM", category: "group-study",
  equipmentType: null, location: "Library", capacity: 6, features: [], status: "ACTIVE",
  createdAt: "2026-10-01T00:00:00Z", updatedAt: "2026-10-01T00:00:00Z",
};

function mount(request: AuthState["request"], role: "student" | "administrator" = "administrator") {
  const auth: AuthState = {
    user: { id: "7", name: "Alex", email: "alex@example.com", role },
    status: "authenticated", message: "", request,
    signIn: vi.fn(), retryUser: vi.fn(), signOut: vi.fn(),
  };
  return render(<MemoryRouter initialEntries={[`/resources/${room.id}`]}>
    <AuthContext.Provider value={auth}><App /></AuthContext.Provider>
  </MemoryRouter>);
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("downloads a printable SVG using the room's exact string ID with loading feedback", async () => {
  const createObjectURL = vi.fn().mockReturnValue("blob:room-qr");
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = revokeObjectURL;
  });
  const downloads: { href: string; filename: string }[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push({ href: this.href, filename: this.download });
  });
  const svg = new Blob(['<svg xmlns="http://www.w3.org/2000/svg"/>'], { type: "image/svg+xml" });
  let resolve!: (value: Blob) => void;
  const pending = new Promise<Blob>((done) => { resolve = done; });
  const request = vi.fn().mockResolvedValueOnce(room).mockReturnValueOnce(pending);
  mount(request);
  const button = await screen.findByRole("button", { name: "Download room QR" });
  fireEvent.click(button);
  fireEvent.click(button);
  expect((screen.getByRole("button", { name: "Downloading room QR…" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByRole("status").textContent).toContain("Preparing room QR");
  expect(request).toHaveBeenNthCalledWith(2, "/v1/reservations/rooms/9007199254740993/qr", {
    headers: { Accept: "image/svg+xml" }, signal: expect.any(AbortSignal),
  });
  await act(async () => resolve(svg));
  expect(createObjectURL).toHaveBeenCalledExactlyOnceWith(svg);
  expect(downloads).toEqual([{ href: "blob:room-qr", filename: "room-9007199254740993-qr.svg" }]);
  expect(screen.getByRole("status").textContent).toBe("Room QR downloaded.");
  await waitFor(() => expect(revokeObjectURL).toHaveBeenCalledWith("blob:room-qr"));
  expect(document.querySelector("a[download]")).toBeNull();
  expect(request).toHaveBeenCalledTimes(2);
});

it("shows a failed request and allows retry", async () => {
  const request = vi.fn().mockResolvedValueOnce(room).mockRejectedValue(new Error("Service unavailable"));
  mount(request);
  fireEvent.click(await screen.findByRole("button", { name: "Download room QR" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Could not download room QR. Service unavailable");
  const button = screen.getByRole("button", { name: "Download room QR" });
  expect((button as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
});

it("excludes equipment from the download action", async () => {
  const request = vi.fn().mockResolvedValue({ ...room, kind: "EQUIPMENT", capacity: null, equipmentType: "camera" });
  mount(request);
  await screen.findByRole("heading", { name: room.name });
  expect(screen.queryByRole("button", { name: "Download room QR" })).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it("offers the management action only to administrators", async () => {
  const request = vi.fn().mockResolvedValue(room);
  mount(request, "student");
  await screen.findByRole("heading", { name: room.name });
  expect(screen.queryByRole("button", { name: "Download room QR" })).toBeNull();
});
