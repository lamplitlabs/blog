// Node side of the URL parser differential bench (run by bench.py).
//
//   node node_side.mjs parse < urls.json                       host/port as WHATWG URL and url.parse see it
//   node node_side.mjs fetch <fetch|http|axios> lab.json < urls.json
//
// The lab resolver: dns.lookup is wrapped (fetch/undici, http.get and axios all
// call it) so docs.example.test answers ::1 and localhost answers 127.0.0.1;
// any other .test name fails at once. axios is optional: it is loaded from
// NODE_PATH and the client is reported as missing when it is not there.
import dns from 'node:dns';
import http from 'node:http';
import fs from 'node:fs';
import url from 'node:url';
import { createRequire } from 'node:module';

const TIMEOUT = 2000;
const [mode, client, labPath] = process.argv.slice(2);
const urls = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = (o) => process.stdout.write(JSON.stringify(o) + '\n');
const err = (e) => {
  const c = e && e.cause;
  let s = `${e?.code || e?.name || 'Error'}: ${e?.message || e}`;
  if (c) s += ` (cause ${c.code || c.name}: ${c.message})`;
  return s.slice(0, 200);
};

function views(u) {
  const one = (fn) => { try { return fn(); } catch (e) { return { error: err(e) }; } };
  return {
    'node-URL': one(() => { const x = new URL(u); return { host: x.hostname, port: x.port ? Number(x.port) : null, href: x.href }; }),
    'node-url.parse': one(() => {
      const x = url.parse(u);
      return { host: x.hostname, port: x.port ? Number(x.port) : null };
    }),
  };
}

if (mode === 'parse') {
  process.removeAllListeners('warning');
  process.on('warning', () => {});
  for (const u of urls) out({ url: u, views: views(u) });
  process.exit(0);
}

const lab = mode === 'versions' ? { dns: {} } : JSON.parse(fs.readFileSync(labPath, 'utf8'));
const realLookup = dns.lookup;
dns.lookup = function lookup(host, opts, cb) {
  if (typeof opts === 'function') { cb = opts; opts = {}; }
  if (typeof opts === 'number') opts = { family: opts };
  const key = String(host).toLowerCase().replace(/\.$/, '');
  const addr = lab.dns[key];
  if (addr) {
    const family = addr.includes(':') ? 6 : 4;
    return process.nextTick(() => (opts && opts.all) ? cb(null, [{ address: addr, family }]) : cb(null, addr, family));
  }
  if (key.endsWith('.test')) {
    const e = new Error(`lab: no such .test name ${host}`); e.code = 'ENOTFOUND';
    return process.nextTick(() => cb(e));
  }
  return realLookup.call(dns, host, opts, cb);
};

async function viaFetch(u) {
  const r = await fetch(u, { redirect: 'manual', signal: AbortSignal.timeout(TIMEOUT) });
  return [r.status, await r.text()];
}
function viaHttp(u) {
  return new Promise((resolve, reject) => {
    const req = http.get(u, { timeout: TIMEOUT }, (res) => {
      let b = ''; res.setEncoding('utf8');
      res.on('data', (d) => { b += d; }); res.on('end', () => resolve([res.statusCode, b]));
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
  });
}
let axios = null;
let axiosVersion = null;
try {
  const require = createRequire(import.meta.url);
  const p = require.resolve('axios', { paths: (process.env.NODE_PATH || '').split(':').filter(Boolean) });
  axios = require(p);
  axiosVersion = require(p.replace(/dist\/node\/axios\.cjs$|index\.js$/, '') + 'package.json').version;
} catch { /* optional */ }
async function viaAxios(u) {
  const r = await axios.get(u, { timeout: TIMEOUT, maxRedirects: 0, proxy: false, responseType: 'text',
    transformResponse: (x) => x, validateStatus: () => true });
  return [r.status, String(r.data)];
}

if (mode === 'versions') {
  out({ node: process.versions.node, undici: process.versions.undici, axios: axiosVersion });
  process.exit(0);
}
const fn = { fetch: viaFetch, http: viaHttp, axios: viaAxios }[client];
if (client === 'axios' && !axios) { for (const u of urls) out({ url: u, error: 'missing: axios not found on NODE_PATH' }); process.exit(0); }
for (const u of urls) {
  try {
    const [status, body] = await fn(u);
    out({ url: u, status, body: body.slice(0, 2000) });
  } catch (e) {
    out({ url: u, error: err(e) });
  }
}
