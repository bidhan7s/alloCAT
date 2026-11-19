import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth } from "../auth/context";
import { emptyNotificationStatus, NotificationStatusContext } from "./statusContext";

export function NotificationStatusProvider({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  return user && status === "authenticated"
    ? <StatusSession key={user.id}>{children}</StatusSession>
    : <NotificationStatusContext.Provider value={emptyNotificationStatus}>{children}</NotificationStatusContext.Provider>;
}

function StatusSession({ children }: { children: ReactNode }) {
  const [hasUnread, setHasUnread] = useState<boolean | null>(null);
  const updateUnread = useCallback((value: boolean | null) => setHasUnread(value), []);
  const refreshCallback = useRef<(() => void) | null>(null);
  const refreshUnread = useCallback(() => refreshCallback.current?.(), []);
  const registerRefresh = useCallback((refresh: () => void) => {
    refreshCallback.current = refresh;
    return () => {
      if (refreshCallback.current === refresh) refreshCallback.current = null;
    };
  }, []);
  const value = useMemo(() => ({ hasUnread, updateUnread, refreshUnread, registerRefresh }),
    [hasUnread, updateUnread, refreshUnread, registerRefresh]);
  return <NotificationStatusContext.Provider value={value}>{children}</NotificationStatusContext.Provider>;
}
