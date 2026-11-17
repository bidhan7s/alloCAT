import { useEffect, useRef, useState } from "react";
import jsQR from "jsqr";

type CameraSession = { stream?: MediaStream; frame?: number };

/** Decodes locally; the parent owns confirmation and submission. */
export function CameraScanner({ onScan }: { onScan: (text: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const session = useRef<CameraSession | null>(null);
  const [active, setActive] = useState(false);
  const [message, setMessage] = useState("");

  function stop() {
    const current = session.current;
    session.current = null;
    if (current?.frame !== undefined) cancelAnimationFrame(current.frame);
    current?.stream?.getTracks().forEach((track) => track.stop());
    if (video.current) video.current.srcObject = null;
  }

  useEffect(() => {
    // pagehide also covers leaving the document while a permission prompt is open.
    const leave = () => { stop(); setActive(false); setMessage("Camera stopped."); };
    window.addEventListener("pagehide", leave);
    return () => { window.removeEventListener("pagehide", leave); stop(); };
  }, []);

  async function start() {
    if (session.current) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      setMessage("Camera unavailable. Use a supported browser over HTTPS, or enter the QR text manually.");
      return;
    }
    const current: CameraSession = {};
    session.current = current;
    setActive(true);
    setMessage("Starting camera…");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" } } });
      // Permission may resolve after cancellation, navigation, or a newer session.
      if (session.current !== current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      current.stream = stream;
      const preview = video.current!;
      preview.srcObject = stream;
      await preview.play();
      if (session.current !== current) return;
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d", { willReadFrequently: true });
      if (!context) throw new Error("Canvas unavailable");
      setMessage("Point the camera at a room QR code.");
      const scan = () => {
        if (session.current !== current) return;
        let text: string | undefined;
        try {
          if (preview.readyState >= 2 && preview.videoWidth && preview.videoHeight) {
            const scale = Math.min(1, 960 / Math.max(preview.videoWidth, preview.videoHeight));
            canvas.width = Math.round(preview.videoWidth * scale);
            canvas.height = Math.round(preview.videoHeight * scale);
            context.drawImage(preview, 0, 0, canvas.width, canvas.height);
            text = jsQR(context.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height)?.data;
          }
        } catch {
          stop(); setActive(false); setMessage("Unable to read the camera. Try again or enter the QR text manually.");
          return;
        }
        if (text !== undefined) {
          stop();
          setActive(false);
          setMessage("QR code scanned. Review the text before checking in.");
          onScan(text);
          return;
        }
        current.frame = requestAnimationFrame(scan);
      };
      current.frame = requestAnimationFrame(scan);
    } catch (error) {
      if (session.current !== current) return;
      stop();
      setActive(false);
      setMessage(error instanceof DOMException && (error.name === "NotAllowedError" || error.name === "SecurityError")
        ? "Camera permission denied. Allow camera access to try again, or enter the QR text manually."
        : "Camera unavailable. Check that a camera is connected and not in use, or enter the QR text manually.");
    }
  }

  return <section aria-label="QR camera scanner">
    <video ref={video} muted playsInline hidden={!active} aria-label="Camera preview" />
    <button type="button" disabled={active} onClick={() => void start()}>Start camera</button>
    {active && <button type="button" onClick={() => { stop(); setActive(false); setMessage("Camera cancelled."); }}>Cancel camera</button>}
    <p role="status">{message}</p>
  </section>;
}
