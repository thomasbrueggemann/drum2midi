import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";
import { engineBridge } from "./dev-bridge.js";

export default defineConfig({
  plugins: [svelte(), engineBridge()],
  clearScreen: false,
  server: { port: 5183, strictPort: true, host: "127.0.0.1", watch: { ignored: ["**/src-tauri/**"] } },
  build: { target: "safari16" },
});
