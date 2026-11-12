import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { setAccessToken } from "../../lib/session";
import { AuthContext, type AuthState } from "../auth/context";
import { ApiError } from "../auth/api";
import { ReservationPage } from "./ReservationPage";

const rules = { minimumDurationMinutes: 15, maximumDurationMinutes: 90, advanceDays: 3 };
const tomorrow = new Date();
tomorrow.setDate(tomorrow.getDate() + 1);
const localDate = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

function mount(request: AuthState["request"]) {
  setAccessToken("student-token");
  const auth: AuthState = {
    user: { id: "1", name: "Alex", email: "alex@example.com", role: "student" },
    status: "authenticated", message: "", request,
    signIn: vi.fn(), signOut: vi.fn(), retryUser: vi.fn(),
  };
  return render(<MemoryRouter initialEntries={["/reserve?resourceId=4&name=Study+room"]}>
    <AuthContext.Provider value={auth}><ReservationPage /></AuthContext.Provider>
  </MemoryRouter>);
}

function selectTime(endTime = "11:30", date = localDate(tomorrow)) {
  fireEvent.change(screen.getByLabelText("Reservation date"), { target: { value: date } });
  fireEvent.change(screen.getByLabelText("Start time"), { target: { value: "10:00" } });
  fireEvent.change(screen.getByLabelText("End time"), { target: { value: endTime } });
}

afterEach(() => { cleanup(); setAccessToken(null); vi.unstubAllGlobals(); });

it("uses 90-minute rules for validation, presets, help text and the submitted interval", async () => {
  const fetchMock = vi.fn().mockImplementation(async (_url, options) => new Response(JSON.stringify({
    ...JSON.parse(options.body), id: "21", status: "CONFIRMED",
  }), { status: 201 }));
  vi.stubGlobal("fetch", fetchMock);
  mount(vi.fn().mockResolvedValue(rules));
  await screen.findByRole("form");
  expect(screen.getByText("Allowed duration: 15–90 minutes.")).toBeTruthy();
  expect(screen.getByText(/Reservations run from 15 to 90 minutes/)).toBeTruthy();
  expect(screen.getByText(/You can reserve up to 3 days in advance/)).toBeTruthy();
  selectTime("12:00");
  expect(screen.queryByRole("button", { name: "2 hours" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  expect(screen.getByText("Reservations are at most 90 minutes.")).toBeTruthy();
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "1.5 hours" }));
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  await screen.findByRole("heading", { name: "Reservation confirmed" });
  const body = JSON.parse(fetchMock.mock.calls[0][1].body);
  expect(new Date(body.endTime).getTime() - new Date(body.startTime).getTime()).toBe(90 * 60000);
});

it("accepts wider limits, filters presets below the minimum and enforces the advance window", async () => {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  mount(vi.fn().mockResolvedValue({ minimumDurationMinutes: 45, maximumDurationMinutes: 180, advanceDays: 14 }));
  await screen.findByRole("form");
  selectTime("13:00");
  expect(screen.queryByRole("button", { name: "30 min" })).toBeNull();
  expect(screen.getByRole("button", { name: "2 hours" })).toBeTruthy();
  fireEvent.blur(screen.getByLabelText("End time"));
  expect(screen.queryByText(/Reservations are at most/)).toBeNull();
  const tooLate = new Date();
  tooLate.setDate(tooLate.getDate() + 15);
  selectTime("13:00", localDate(tooLate));
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  expect(screen.getByText("You can reserve up to 14 days ahead.")).toBeTruthy();
  expect(fetchMock).not.toHaveBeenCalled();
});

it.each([new ApiError(503, "ACCOUNT_CHECK_UNAVAILABLE", "Retry."), {}])(
  "withholds booking for unavailable or malformed rules and recovers on retry: %j", async (failure) => {
    const request = failure instanceof Error
      ? vi.fn().mockRejectedValueOnce(failure).mockResolvedValue(rules)
      : vi.fn().mockResolvedValueOnce(failure).mockResolvedValue(rules);
    mount(request);
    expect(screen.getByText("Loading booking rules...")).toBeTruthy();
    expect(screen.queryByRole("form")).toBeNull();
    await screen.findByRole("alert");
    expect(screen.queryByRole("button", { name: "Reserve" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry booking rules" }));
    await screen.findByRole("form");
    expect(request).toHaveBeenCalledTimes(2);
  },
);

it("aborts old rules on a session change and ignores their late response", async () => {
  let resolve!: (value: unknown) => void;
  const request = vi.fn().mockImplementationOnce(() => new Promise(done => { resolve = done; }))
    .mockResolvedValue({ ...rules, maximumDurationMinutes: 60 });
  mount(request);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  const oldSignal = request.mock.calls[0][1].signal as AbortSignal;
  act(() => setAccessToken("another-student-token"));
  await screen.findByText("Allowed duration: 15–60 minutes.");
  expect(oldSignal.aborted).toBe(true);
  await act(async () => resolve(rules));
  expect(screen.queryByText("Allowed duration: 15–90 minutes.")).toBeNull();
});

it("keeps the server's rejection when limits change after the rules were loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: {
    code: "DURATION_OUT_OF_RANGE", message: "Bookings run 15 to 60 minutes.", fieldErrors: [],
  } }), { status: 422 })));
  mount(vi.fn().mockResolvedValue(rules));
  await screen.findByRole("form");
  selectTime();
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Bookings run 15 to 60 minutes.");
  expect(screen.queryByRole("heading", { name: "Reservation confirmed" })).toBeNull();
});

it("ignores a booking confirmation from a previous session", async () => {
  let resolve!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(() => new Promise(done => { resolve = done; })));
  mount(vi.fn().mockResolvedValue(rules));
  await screen.findByRole("form");
  selectTime();
  fireEvent.click(screen.getByRole("button", { name: "Reserve" }));
  act(() => setAccessToken("another-student-token"));
  await screen.findByRole("button", { name: "Reserve" });
  await act(async () => resolve(new Response(JSON.stringify({ id: "21", startTime: tomorrow.toISOString(), endTime: tomorrow.toISOString() }), { status: 201 })));
  expect(screen.queryByRole("heading", { name: "Reservation confirmed" })).toBeNull();
  expect((screen.getByLabelText("Reservation date") as HTMLInputElement).value).toBe("");
});
