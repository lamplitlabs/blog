// Screenshot the build-cache rows of Hive's settings table on hivefleet.dev.
//   PLAYWRIGHT_CORE_DIR=<node_modules with playwright-core> BROWSER_PATH=<chromium> \
//     node scripts/agent-build-cache/hivefleet_shot.mjs <out.png>
// Hides every other row of that table, so the picture shows the three
// settings the post discusses as the live docs print them.
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_CORE_DIR || process.cwd() + '/node_modules') + '/');
const { chromium } = require('playwright-core');
const out = process.argv[2];
const keep = ['daemon.build_cache', 'daemon.build_cache_keep_days', 'daemon.build_jobs'];
const b = await chromium.launch({ executablePath: process.env.BROWSER_PATH });
const p = await b.newPage({ viewport: { width: 1500, height: 900 }, deviceScaleFactor: 1, colorScheme: 'dark' });
await p.goto('https://hivefleet.dev/docs/settings/', { waitUntil: 'networkidle' });
await p.addStyleTag({ content: 'header, .sticky{position:static!important} table{width:100%!important}' });
const n = await p.evaluate((keep) => {
  const code = [...document.querySelectorAll('td code')].find((c) => c.innerText.trim() === keep[0]);
  const table = code.closest('table');
  let shown = 0;
  for (const tr of table.querySelectorAll('tbody tr')) {
    const name = tr.querySelector('td code')?.innerText.trim();
    if (keep.includes(name)) shown++; else tr.style.display = 'none';
  }
  table.id = 'shot';
  let w = table.parentElement; while (w && w !== document.body) { w.style.overflow = 'visible'; w = w.parentElement; }
  return shown;
}, keep);
console.log('rows shown', n);
await p.locator('#shot').screenshot({ path: out });
await b.close();
