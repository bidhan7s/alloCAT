import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ResourceCatalog } from "./ResourceCatalog";
import type { Resource } from "./types";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const room = {
  id: "room-1", name: "Study room", category: "group-study", capacity: 6,
  features: ["whiteboard"], location: "Library", status: "active",
  isAvailable: null, nextAvailableTime: null,
};

function catalog(items: Resource[], totalPages = 1, category: string | null = null) {
  return new Response(JSON.stringify({
    items,
    filters: {
      category, minCapacity: null, features: [], startTime: null,
      endTime: null, availableOnly: null,
    },
    pagination: { page: 1, pageSize: 20, totalItems: items.length, totalPages },
  }), { headers: { "Content-Type": "application/json" } });
}

it("sends category, capacity, and features together and renders the filtered result", async () => {
  const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(catalog([room])));
  vi.stubGlobal("fetch", fetchMock);
  render(<ResourceCatalog />);
  await screen.findByText("Study room");

  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "group-study" } });
  fireEvent.change(screen.getByLabelText("Minimum capacity"), { target: { value: "4" } });
  fireEvent.click(screen.getByLabelText("Whiteboard"));

  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  const url = new URL(fetchMock.mock.calls[1][0], "http://localhost");
  expect(url.pathname).toBe("/api/v1/resources/availability");
  expect(Object.fromEntries(url.searchParams)).toEqual({
    page: "1", pageSize: "20", category: "group-study",
    minCapacity: "4", features: "whiteboard",
  });
  await screen.findByText("Study room");
});

it("shows an empty filtered result and clears the filters", async () => {
  const camera = {
    ...room, id: "camera-1", name: "Camera kit", category: "cameras",
    capacity: null, features: ["tripod"],
  };
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(catalog([room, camera]))
    .mockResolvedValueOnce(catalog([], 0, "cameras"))
    .mockResolvedValueOnce(catalog([room, camera]));
  vi.stubGlobal("fetch", fetchMock);
  render(<ResourceCatalog />);
  await screen.findByText("Study room");
  expect(screen.getByText("Camera kit")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "cameras" } });
  await screen.findByText("No resources match your filters.");
  expect(screen.queryByText("Study room")).toBeNull();
  expect(screen.queryByText("Camera kit")).toBeNull();

  fireEvent.click(screen.getAllByRole("button", { name: "Clear filters" })[0]);
  await screen.findByText("Study room");
  expect(screen.getByText("Camera kit")).toBeTruthy();
  expect(screen.getByText("2 resources")).toBeTruthy();
  expect((screen.getByLabelText("Category") as HTMLSelectElement).value).toBe("");
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
  const url = new URL(fetchMock.mock.calls[2][0], "http://localhost");
  expect(url.searchParams.has("category")).toBe(false);
});

it("requests the next page and returns to the first page after filtering", async () => {
  const fetchMock = vi.fn().mockImplementation((url: string) => {
    const params = new URL(url, "http://localhost").searchParams;
    return Promise.resolve(catalog([{
      ...room, id: params.get("page") === "2" ? "room-2" : "room-1",
      name: params.get("page") === "2" ? "Second room" : "Study room",
    }], 2));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<ResourceCatalog />);
  await screen.findByText("Study room");

  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByText("Second room");
  expect(screen.getByText("Page 2 of 2")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Category"), { target: { value: "group-study" } });
  await screen.findByText("Study room");
  expect(screen.getByText("Page 1 of 2")).toBeTruthy();
  const lastUrl = new URL(fetchMock.mock.calls.at(-1)![0], "http://localhost");
  expect(lastUrl.searchParams.get("page")).toBe("1");
  expect(lastUrl.searchParams.get("category")).toBe("group-study");
});

it("waits for a valid time window before requesting availability", async () => {
  const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(catalog([room])));
  vi.stubGlobal("fetch", fetchMock);
  render(<ResourceCatalog />);
  await screen.findByText("Study room");

  const start = new Date();
  start.setDate(start.getDate() + 1);
  start.setHours(12, 0, 0, 0);
  const end = new Date(start);
  end.setHours(13);
  const localValue = (date: Date) => new Date(
    date.getTime() - date.getTimezoneOffset() * 60_000,
  ).toISOString().slice(0, 16);

  fireEvent.change(screen.getByLabelText("Start"), { target: { value: localValue(start) } });
  fireEvent.blur(screen.getByLabelText("Start"));
  expect(screen.getByText("Choose both a start and end time.")).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(1);

  fireEvent.change(screen.getByLabelText("End"), { target: { value: localValue(end) } });
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  const url = new URL(fetchMock.mock.calls[1][0], "http://localhost");
  expect(url.searchParams.get("startTime")).toBe(start.toISOString());
  expect(url.searchParams.get("endTime")).toBe(end.toISOString());
  expect(url.searchParams.get("availableOnly")).toBe("true");
});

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
