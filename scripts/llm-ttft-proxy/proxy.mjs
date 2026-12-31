// Streaming proxy, Node side. node proxy.mjs PORT UPSTREAM SECRET MODE [WORKERS]
import cluster from "node:cluster";
import { createHmac, timingSafeEqual } from "node:crypto";
import http from "node:http";

const [port, upstream, secret, relay, workers] = process.argv.slice(2);

// HS256 by hand, so that both proxies do the same work and need no package.
function authorized(header = "") {
  if (!header.startsWith("Bearer ")) return false;
  const token = header.slice(7);
  const dot = token.lastIndexOf(".");
  const expected = createHmac("sha256", secret).update(token.slice(0, dot)).digest();
  const given = Buffer.from(token.slice(dot + 1), "base64url");
  if (given.length !== expected.length || !timingSafeEqual(given, expected)) return false;
  return JSON.parse(Buffer.from(token.split(".")[1], "base64url")).exp > Date.now() / 1000;
}

const agent = new http.Agent({ keepAlive: true, maxFreeSockets: 4096 });
const headers = { "content-type": "application/json" };

const relays = {
  // Built-in fetch, chunk by chunk.
  async fetch(body, res) {
    const answer = await fetch(upstream, { method: "POST", headers, body });
    res.writeHead(200, { "content-type": "text/event-stream" });
    for await (const chunk of answer.body) res.write(chunk);
    res.end();
  },
  // node:http and pipe: the same relay without web streams.
  http(body, res) {
    return new Promise((resolve, reject) => {
      const req = http.request(upstream, { method: "POST", headers, agent }, (answer) => {
        res.writeHead(200, { "content-type": "text/event-stream" });
        answer.pipe(res);
        answer.on("end", resolve).on("error", reject);
      });
      req.on("error", reject).end(body);
    });
  },
  // The mistake: wait for the whole answer.
  async "whole-body"(body, res) {
    const answer = await fetch(upstream, { method: "POST", headers, body });
    const text = await answer.text();
    res.writeHead(200, { "content-type": "text/event-stream" });
    res.end(text);
  },
};

if (workers && cluster.isPrimary) {
  for (let i = 0; i < Number(workers); i++) cluster.fork();
  process.on("SIGTERM", () => { for (const w of Object.values(cluster.workers)) w.kill(); process.exit(); });
} else {
  http.createServer(async (req, res) => {
    try {
      if (!authorized(req.headers.authorization)) return res.writeHead(401).end();
      const parts = [];
      for await (const part of req) parts.push(part);
      const body = Buffer.concat(parts);
      if (!JSON.parse(body).stream) return res.writeHead(400).end();
      await relays[relay](body, res);
    } catch (e) {
      if (res.headersSent) res.destroy(); else res.writeHead(502).end(String(e));
    }
  }).listen(Number(port), "127.0.0.1");
}
