import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { useAuth } from "../auth/context";

function supported() {
  return window.isSecureContext && typeof Notification !== "undefined";
}

export function BrowserNotifications() {
  const { user, status } = useAuth();
  return user && status === "authenticated" ? <BrowserSession key={user.id} /> : null;
}

function BrowserSession() {
  const { pathname } = useLocation();
  const [permission, setPermission] = useState(() => supported() ? Notification.permission : "unsupported");
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const alerts = new Set<Notification>();
    const update = () => setPermission(supported() ? Notification.permission : "unsupported");
    const show = () => {
      if (document.visibilityState !== "hidden" || !supported() || Notification.permission !== "granted") return;
      try {
        // Keep private booking details off the desktop and lock screen.
        const alert = new Notification("Allocat", {
          body: "You have new booking updates. Open Allocat to view your notifications.",
          tag: "allocat-booking-update",
        });
        alerts.add(alert);
        alert.onclose = () => alerts.delete(alert);
        alert.onclick = () => { window.focus(); alert.close(); };
      } catch {
        // In-app popups continue to work if desktop display is unavailable.
      }
    };
    window.addEventListener("focus", update);
    window.addEventListener("allocat:notification-arrived", show);
    return () => {
      window.removeEventListener("focus", update);
      window.removeEventListener("allocat:notification-arrived", show);
      alerts.forEach(alert => alert.close());
    };
  }, []);

  async function enable() {
    setAsking(true);
    setFailed(false);
    try {
      setPermission(await Notification.requestPermission());
    } catch {
      setFailed(true);
    } finally {
      setAsking(false);
    }
  }

  // Keep listening on every page; show the permission control on Notifications.
  return pathname === "/notifications" ? <div className="mb-6 rounded-md border border-on-surface/20 bg-surface p-4">
    <p>Get browser alerts while Allocat is open, even when you're using another tab.</p>
    {permission === "default" && <button type="button" className="button secondary-button mt-2" disabled={asking} onClick={() => void enable()}>
      {asking ? "Waiting for permission..." : "Enable browser notifications"}
    </button>}
    <p aria-live="polite" className="mt-2 text-sm">
      {permission === "granted" && "Browser notifications are enabled. Your browser and device settings control their display."}
      {permission === "denied" && "Browser notifications are blocked. You can change this in your browser's site settings; in-app popups still work."}
      {permission === "unsupported" && "Browser notifications aren't available here. In-app popups still work."}
      {failed && "We couldn't enable browser notifications. You can try again; in-app popups still work."}
    </p>
  </div> : null;
}
