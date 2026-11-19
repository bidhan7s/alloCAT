import { createContext, useContext } from "react";

interface NotificationStatus {
  hasUnread: boolean | null;
  updateUnread: (value: boolean | null) => void;
  refreshUnread: () => void;
  registerRefresh: (refresh: () => void) => () => void;
}

export const emptyNotificationStatus: NotificationStatus = {
  hasUnread: null, updateUnread: () => {}, refreshUnread: () => {}, registerRefresh: () => () => {},
};
export const NotificationStatusContext = createContext<NotificationStatus>(emptyNotificationStatus);

export function useNotificationStatus() {
  return useContext(NotificationStatusContext);
}
