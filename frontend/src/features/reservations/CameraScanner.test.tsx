import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import jsQR from "jsqr";
import { CameraScanner } from "./CameraScanner";

vi.mock("jsqr", () => ({ default: vi.fn() }));
let stop: ReturnType<typeof vi.fn>;
let getUserMedia: ReturnType<typeof vi.fn>;
let frame: FrameRequestCallback;
let onScan: ReturnType<typeof vi.fn>;

beforeEach(() => {
  stop = vi.fn();
  getUserMedia = vi.fn().mockResolvedValue({ getTracks: () => [{ stop }] });
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
  vi.stubGlobal("requestAnimationFrame", vi.fn((callback: FrameRequestCallback) => { frame = callback; return 1; }));
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(), getImageData: () => ({ data: new Uint8ClampedArray(16) }),
  } as unknown as CanvasRenderingContext2D);
  vi.mocked(jsQR).mockReturnValue(null);
  onScan = vi.fn();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.clearAllMocks(); });
async function start() {
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Start camera" })); });
}
function tick() { act(() => frame(0)); }

it("requests camera only after a click, without audio, and stops on cancellation", async () => {
  render(<CameraScanner onScan={onScan} />);
  expect(getUserMedia).not.toHaveBeenCalled();
  await start();
  expect(getUserMedia).toHaveBeenCalledExactlyOnceWith({ audio: false, video: { facingMode: { ideal: "environment" } } });
  fireEvent.click(screen.getByRole("button", { name: "Cancel camera" }));
  expect(stop).toHaveBeenCalledOnce();
  expect(cancelAnimationFrame).toHaveBeenCalledWith(1);
  expect((screen.getByLabelText("Camera preview") as HTMLVideoElement).srcObject).toBeNull();
  tick();
  expect(onScan).not.toHaveBeenCalled();
});

it("retries frames and passes the full decoded text exactly once after stopping", async () => {
  render(<CameraScanner onScan={onScan} />);
  const preview = screen.getByLabelText("Camera preview");
  Object.defineProperties(preview, { readyState: { value: 2 }, videoWidth: { value: 2 }, videoHeight: { value: 2 } });
  await start();
  tick();
  expect(onScan).not.toHaveBeenCalled();
  const text = "  room:123/full text beyond twenty-four characters\n";
  vi.mocked(jsQR).mockReturnValue({ data: text } as ReturnType<typeof jsQR>);
  onScan.mockImplementation(() => expect(stop).toHaveBeenCalledOnce());
  tick();
  tick();
  expect(onScan).toHaveBeenCalledExactlyOnceWith(text);
  expect((preview as HTMLVideoElement).srcObject).toBeNull();
});

it.each(["NotAllowedError", "SecurityError", "NotFoundError", "NotReadableError"])("explains %s and allows retry", async (name) => {
  getUserMedia.mockRejectedValueOnce(new DOMException("failure", name));
  render(<CameraScanner onScan={onScan} />);
  await start();
  expect(screen.getByRole("status").textContent).toContain(name === "NotAllowedError" || name === "SecurityError" ? "permission denied" : "Camera unavailable");
  await start();
  expect(getUserMedia).toHaveBeenCalledTimes(2);
});

it("explains unsupported camera APIs", async () => {
  vi.stubGlobal("navigator", {});
  render(<CameraScanner onScan={onScan} />);
  await start();
  expect(screen.getByRole("status").textContent).toContain("Camera unavailable");
});

it.each(["cancel", "unmount"])("releases a stream arriving after %s", async (action) => {
  let resolve!: (stream: unknown) => void;
  getUserMedia.mockReturnValueOnce(new Promise(done => { resolve = done; }));
  const view = render(<CameraScanner onScan={onScan} />);
  await start();
  if (action === "cancel") fireEvent.click(screen.getByRole("button", { name: "Cancel camera" }));
  else view.unmount();
  await act(async () => { resolve({ getTracks: () => [{ stop }] }); });
  expect(stop).toHaveBeenCalledOnce();
  expect(onScan).not.toHaveBeenCalled();
});

it("stops an active stream and frame loop on navigation unmount", async () => {
  const view = render(<CameraScanner onScan={onScan} />);
  await start();
  view.unmount();
  expect(stop).toHaveBeenCalledOnce();
  expect(cancelAnimationFrame).toHaveBeenCalledWith(1);
  tick();
  expect(onScan).not.toHaveBeenCalled();
});

it("stops on document navigation and permits restart after returning", async () => {
  render(<CameraScanner onScan={onScan} />);
  await start();
  fireEvent(window, new Event("pagehide"));
  expect(stop).toHaveBeenCalledOnce();
  tick();
  expect(onScan).not.toHaveBeenCalled();
  await start();
  expect(getUserMedia).toHaveBeenCalledTimes(2);
});

it("releases the stream if video playback fails", async () => {
  vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValueOnce(new Error("Playback failed"));
  render(<CameraScanner onScan={onScan} />);
  await start();
  expect(stop).toHaveBeenCalledOnce();
  expect(screen.getByRole("status").textContent).toContain("Camera unavailable");
});
