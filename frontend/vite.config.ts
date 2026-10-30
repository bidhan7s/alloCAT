import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { createApiProxy } from "./proxy";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", [
    "RESERVATION_ROUTING_SOURCE", "BACKEND_PROXY_TARGET", "RESERVATION_PROXY_TARGET", "WAITLIST_PROXY_TARGET",
  ]);
  return {
    plugins: [react(), tailwindcss()],
    server: { proxy: createApiProxy(env) },
  };
});
