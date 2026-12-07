import { createRequire } from 'module';
// PLAYWRIGHT_CORE_DIR: a node_modules folder that holds playwright-core; BROWSER_PATH: a Chromium binary.
const require = createRequire((process.env.PLAYWRIGHT_CORE_DIR || process.cwd() + '/node_modules') + '/');
const { chromium } = require('playwright-core');
const out = process.argv[2];
const b = await chromium.launch({ executablePath: process.env.BROWSER_PATH });
const p = await b.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
await p.goto('http://localhost:8765/project/?slug=blog&tab=evolution', { waitUntil: 'load' }); await p.waitForTimeout(7000);
await p.addStyleTag({ content: `aside{display:none!important} header.sticky{position:static!important} .sticky{position:static!important}` });
// hide local machine paths and the long judge note column in the experiments table; keep 10 rows
await p.evaluate(() => {
  const h = [...document.querySelectorAll('h2')].find(x => x.innerText.trim()==='Experiments so far');
  const t = h.closest('div.rounded-xl, section, div[class*="rounded"]').querySelector('table') || document.querySelector('table');
  const ths=[...t.querySelectorAll('thead th')]; const drop=ths.map((th,i)=>['Where it ran','Note'].includes(th.innerText.trim())?i:-1).filter(i=>i>=0);
  for (const tr of t.querySelectorAll('tr')) { const cells=[...tr.children]; drop.forEach(i=>cells[i]&&(cells[i].style.display='none')); }
  [...t.querySelectorAll('tbody tr')].slice(10).forEach(tr=>tr.style.display='none');
  const cardEl=t.closest('[class*="group/card "]'); [...cardEl.querySelectorAll('*')].filter(e=>/\d+ of \d+ shown|Show more|Load more/i.test(e.innerText||'')&&e.children.length<3&&!e.querySelector('table')).forEach(e=>e.style.display='none');
});
await p.waitForTimeout(500);
const card = async (title) => p.locator('h2', { hasText: new RegExp('^'+title+'$') }).first().locator('xpath=ancestor::div[contains(@class,"group/card ") or starts-with(@class,"group/card ")][1]');
for (const [title, name] of [['From suggestion to change','funnel'],['Self-improvement','loop'],['Experiments so far','experiments']]) {
  const c = await card(title); await c.scrollIntoViewIfNeeded(); 
  const bb = await c.boundingBox(); console.log(name, JSON.stringify(bb));
  await c.screenshot({ path: `${out}/${name}.png` }); const tx=await c.innerText(); console.log(name,'paths:',(tx.match(/\/Users\/|fritz|\.local/g)||[]).length);
}
await b.close();
