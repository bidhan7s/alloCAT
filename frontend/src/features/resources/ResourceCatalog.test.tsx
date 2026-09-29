import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ResourceCatalog } from "./ResourceCatalog";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("clears previous availability results when a new search fails and can retry", async () => {
  const resource = {
    id: "room-1",
    name: "Old search room",
    category: "individual-study",
    capacity: 1,
    features: [],
    location: "Library",
    status: "active",
    isAvailable: true,
    nextAvailableTime: null,
  };
  const result = (items: typeof resource[]) => new Response(JSON.stringify({
    items,
    filters: { category: null, minCapacity: null, features: [], startTime: null, endTime: null, availableOnly: null },
    pagination: { page: 1, pageSize: 20, totalItems: items.length, totalPages: 1 },
  }), { headers: { "Content-Type": "application/json" } });
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(result([resource]))
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(result([])));

  render(<ResourceCatalog />);
  await screen.findByText("Old search room");

  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "group-study" } });
  await screen.findByRole("alert");
  expect(screen.queryByText("Old search room")).toBeNull();
  expect(screen.getByText("Resources unavailable")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("0 resources");
  expect(screen.queryByRole("alert")).toBeNull();
});
