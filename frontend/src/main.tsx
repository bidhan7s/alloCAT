import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { AuthProvider } from "./features/auth/AuthProvider";
import { NotificationAlerts } from "./features/notifications/NotificationAlerts";
import { NotificationStatusProvider } from "./features/notifications/NotificationStatus";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode><BrowserRouter><AuthProvider><NotificationStatusProvider><App /><NotificationAlerts /></NotificationStatusProvider></AuthProvider></BrowserRouter></StrictMode>,
);
