// Screenshot `go tool cover -html` for one PR, scrolled to the first uncovered line.
//
// Usage:
//   go test -coverprofile=c.out ./... && go tool cover -html=c.out -o cover.html   (in the PR's tree)
//   PLAYWRIGHT_CORE=<dir holding node_modules/playwright-core> CHROME=<chromium or headless shell> \
//     node scripts/ai-sdlc-ci-feedback/coverage_shot.mjs cover.html out.png ledger.go
//
// Used for the PR-16 figure of the CI-feedback post: the real coverage page of the
// round-0 tree, showing the unknown-tenant branch of Ledger.Reset in red.
import { createRequire } from 'module';

const [html, png, file] = process.argv.slice(2);
const require = createRequire(process.env.PLAYWRIGHT_CORE + '/node_modules/');
const { chromium } = require('playwright-core');
const b = await chromium.launch({ executablePath: process.env.CHROME });
const p = await b.newPage({ viewport: { width: 1100, height: 700 }, deviceScaleFactor: 1 });
await p.goto('file://' + html);
const value = await p.evaluate((f) => [...document.querySelectorAll('#files option')].find((o) => o.textContent.includes('/' + f + ' ')).value, file);
await p.selectOption('#files', value);
await p.evaluate((v) => document.querySelector('#' + v + ' .cov0').scrollIntoView({ block: 'center' }), value);
await p.waitForTimeout(300);
await p.screenshot({ path: png });
await b.close();
