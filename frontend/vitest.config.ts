import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    clearMocks: true,
    // Bound DOM-test resource use so parallel files don't cause interaction timeouts.
    maxWorkers: 2,
  },
});
