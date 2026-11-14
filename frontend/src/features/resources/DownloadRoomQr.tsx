import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/context";

export function DownloadRoomQr({ roomId }: { roomId: string }) {
  const { request } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloaded, setDownloaded] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; pending.current?.abort(); };
  }, []);

  async function download() {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setError("");
    setDownloaded(false);
    try {
      const svg = await request<Blob>(`/v1/reservations/rooms/${encodeURIComponent(roomId)}/qr`, {
        headers: { Accept: "image/svg+xml" }, signal: controller.signal,
      });
      if (!mounted.current || controller.signal.aborted) return;
      if (svg.type !== "image/svg+xml") throw new Error("The room QR response was not an SVG file.");
      const url = URL.createObjectURL(svg);
      const link = document.createElement("a");
      try {
        link.href = url;
        link.download = `room-${roomId}-qr.svg`;
        document.body.append(link);
        link.click();
      } finally {
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 0);
      }
      setDownloaded(true);
    } catch (failure) {
      if (mounted.current && !controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "Please try again.");
      }
    } finally {
      pending.current = null;
      if (mounted.current) setLoading(false);
    }
  }

  return <div>
    <button type="button" className="button secondary-button" disabled={loading} onClick={() => void download()}>
      {loading ? "Downloading room QR…" : "Download room QR"}
    </button>
    <p role="status">{loading ? "Preparing room QR download…" : downloaded ? "Room QR downloaded." : ""}</p>
    {error && <p role="alert">Could not download room QR. {error}</p>}
  </div>;
}
