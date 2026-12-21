// Lets the UI run in a normal browser during development: the dev server starts
// the same Python sidecar the desktop app uses and passes messages along.
import { spawn } from "node:child_process";
import { createReadStream, existsSync, realpathSync, statSync } from "node:fs";
import { extname, resolve } from "node:path";
import { createInterface } from "node:readline";

const TYPES = { ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".flac": "audio/flac",
  ".aif": "audio/aiff", ".aiff": "audio/aiff", ".ogg": "audio/ogg" };

export function engineBridge() {
  return {
    name: "drum2midi-engine",
    apply: "serve",
    configureServer(server) {
      const listeners = new Set();
      const playable = new Set(); // only audio the engine opened is served
      let engine;
      const start = () => {
        engine = spawn(resolve("../.venv/bin/drum2midi-sidecar"), { stdio: ["pipe", "pipe", "inherit"] });
        createInterface({ input: engine.stdout }).on("line", (line) => {
          const audio = JSON.parse(line).result?.audio;
          if (audio) playable.add(realpathSync(audio));
          for (const res of listeners) res.write(`data: ${line}\n\n`);
        });
        const stopped = (why) => {
          if (!engine) return;
          engine = null;
          console.error(`engine stopped: ${why}`);
          for (const res of listeners) res.write("event: stopped\ndata:\n\n");
        };
        engine.on("error", (err) => stopped(err.message));
        engine.on("exit", (code) => stopped(`exit code ${code}`));
        engine.stdin.on("error", () => {});
      };
      server.httpServer?.on("close", () => engine?.kill());

      server.middlewares.use("/engine", (req, res) => {
        // Other websites open in the same browser must not reach the engine.
        const site = req.headers["sec-fetch-site"];
        if (site && site !== "same-origin") return res.writeHead(403).end();
        const url = new URL(req.url, "http://localhost");
        if (url.pathname === "/events") {
          res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" });
          res.write(": connected\n\n");
          listeners.add(res);
          req.on("close", () => listeners.delete(res));
        } else if (url.pathname === "/send" && req.method === "POST") {
          let body = "";
          req.on("data", (d) => (body += d)).on("end", () => {
            if (!engine) start();
            engine.stdin.write(body + "\n");
            res.writeHead(204).end();
          });
        } else if (url.pathname === "/audio") {
          const path = url.searchParams.get("path") ?? "";
          if (!existsSync(path) || !playable.has(realpathSync(path))) return res.writeHead(404).end();
          const { size } = statSync(path);
          const range = /bytes=(\d+)-(\d*)/.exec(req.headers.range ?? "");
          const from = range ? +range[1] : 0;
          const to = range?.[2] ? Math.min(+range[2], size - 1) : size - 1;
          res.writeHead(range ? 206 : 200, {
            "Content-Type": TYPES[extname(path).toLowerCase()] ?? "application/octet-stream",
            "Accept-Ranges": "bytes", "Content-Length": to - from + 1,
            ...(range && { "Content-Range": `bytes ${from}-${to}/${size}` }),
          });
          createReadStream(path, { start: from, end: to }).pipe(res);
        } else res.writeHead(404).end();
      });
    },
  };
}
