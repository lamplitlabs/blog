// Draw the webp images for the "how many runs before a loop believes a speedup" post.
//
//   SHARP_FROM=/path/with/node_modules/sharp node scripts/benchmark-noise-rsi/gen_images.mjs
//
// Reads scripts/data/benchmark-noise-rsi.json and the raw CSVs next to it.
// Every chart is an SVG rendered by sharp (librsvg) and saved as webp.
// Header 1600x840 and charts 1500x788 (40:21, the theme's preview ratio).
import { createRequire } from 'module';
import fs from 'fs';

const require = createRequire((process.env.SHARP_FROM || process.cwd()) + '/package.json');
const sharp = require('sharp');

const D = JSON.parse(fs.readFileSync('scripts/data/benchmark-noise-rsi.json', 'utf8'));
const SLUG = 'ai-native-sdlc-benchmark-noise-rsi-loop-measured';
const OUT_POSTS = 'assets/img/posts/ai';
const OUT_HEADER = 'assets/img/headers/ai';

const BG = '#0d1117', PANEL = '#161b22', BORDER = '#30363d', FG = '#e6edf3', MUTED = '#8b949e';
const BLUE = '#58a6ff', GREEN = '#3fb950', ORANGE = '#f0883e', RED = '#f85149', YELLOW = '#d29922', PURPLE = '#bc8cff';
const FONT = "DejaVu Sans, Arial, sans-serif";
const MONO = "DejaVu Sans Mono, Menlo, monospace";

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const text = (x, y, s, o = {}) =>
  `<text x="${x}" y="${y}" font-family="${o.mono ? MONO : FONT}" font-size="${o.size || 22}" fill="${o.fill || FG}"` +
  ` font-weight="${o.bold ? 'bold' : 'normal'}" text-anchor="${o.anchor || 'start'}">${esc(s)}</text>`;
const pct = (v, d = 0) => (100 * v).toFixed(d) + '%';

function csv(name) {
  const lines = fs.readFileSync(`scripts/data/benchmark-noise-rsi/${name}.csv`, 'utf8').trim().split('\n');
  const head = lines[0].split(',');
  return lines.slice(1).map((l) => Object.fromEntries(l.split(',').map((v, i) => [head[i], v])));
}

async function save(svg, path) {
  await sharp(Buffer.from(svg)).webp({ quality: 85, effort: 6 }).toFile(path);
  const m = await sharp(path).metadata();
  console.log(path, m.width + 'x' + m.height, fs.statSync(path).size, 'bytes');
}

const frame = (w, h, body) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
  `<rect width="${w}" height="${h}" fill="${BG}"/>${body}</svg>`;

// ---------- 1. Timeline: A and A2 wall time per round, shared machine ----------
async function timeline() {
  const W = 1500, H = 788;
  const rows = csv('shared');
  const A = rows.filter((r) => r.arm === 'A').map((r) => +r.ns / 1e6);
  const A2 = rows.filter((r) => r.arm === 'A2').map((r) => +r.ns / 1e6);
  const x0 = 110, x1 = 1450, y0 = 640, y1 = 150, ymax = 250;
  const X = (i) => x0 + (i / (A.length - 1)) * (x1 - x0);
  const Y = (v) => y0 - (Math.min(v, ymax) / ymax) * (y0 - y1);
  let b = '';
  b += text(60, 62, 'The same binary, the same input, 300 rounds: what an A/A check sees', { size: 32, bold: true });
  b += text(60, 102, 'Wall time of work.c at scale 1000, run twice per round (A and A2) on a 2-vCPU VM shared with other agent jobs', { size: 21, fill: MUTED });
  for (let v = 0; v <= ymax; v += 50) {
    b += `<line x1="${x0}" x2="${x1}" y1="${Y(v)}" y2="${Y(v)}" stroke="${BORDER}" stroke-width="1"/>`;
    b += text(x0 - 14, Y(v) + 7, v + ' ms', { size: 18, fill: MUTED, anchor: 'end' });
  }
  for (let r = 0; r <= 300; r += 50) b += text(X(Math.min(r, 299)), y0 + 32, 'round ' + r, { size: 18, fill: MUTED, anchor: 'middle' });
  A.forEach((v, i) => { b += `<circle cx="${X(i).toFixed(1)}" cy="${Y(v).toFixed(1)}" r="4" fill="${BLUE}" fill-opacity="0.85"/>`; });
  A2.forEach((v, i) => { b += `<circle cx="${X(i).toFixed(1)}" cy="${Y(v).toFixed(1)}" r="4" fill="${ORANGE}" fill-opacity="0.7"/>`; });
  const d = D.conditions['shared/wall'].describe;
  b += `<circle cx="80" cy="712" r="7" fill="${BLUE}"/>` + text(96, 719, 'A', { size: 21 });
  b += `<circle cx="150" cy="712" r="7" fill="${ORANGE}"/>` + text(166, 719, 'A2 (identical)', { size: 21 });
  b += text(360, 719, `fastest ${d.A.min_ms.toFixed(1)} ms, median ${d.A.median_ms.toFixed(1)} ms, p95 ${d.A.p95_ms.toFixed(1)} ms.` +
    ` A2/A in the same round: p5 ${pct(d.aa_paired_delta.p5)} to p95 +${pct(d.aa_paired_delta.p95)}`, { size: 20, fill: MUTED });
  b += text(360, 752, `${pct(d.aa_paired_delta.share_beyond_3pct)} of rounds show A2 more than 3% away from A. Points above ${ymax} ms are drawn at the top edge.`, { size: 20, fill: MUTED });
  await save(frame(W, H, b), `${OUT_POSTS}/${SLUG}-aa-timeline.webp`);
}

// ---------- 2. Keep-rate matrix: rule x candidate ----------
const RULE_LABEL = {
  'once/n=1': 'one run each, keep if faster',
  'mean1/n=10': '10 runs, mean >1% faster',
  'min/n=10': '10 runs, fastest >0.5% faster',
  'mwu/n=10': '10 runs, U-test p<0.05 (benchstat)',
  'paired/n=10': '10 rounds, paired sign test',
  'confirm/n=10': '10 + 10 runs, U-test must repeat',
  'mwu/n=40': '40 runs, U-test p<0.05',
  'confirm/n=40': '40 + 40 runs, U-test must repeat',
};
const CANDS = [['A2', 'identical (A/A)'], ['F1', '1% less work'], ['F3', '3% less work'], ['S3', '3% more work']];

function cell(cand, v) {
  // A2 and S3 keeps are wrong (red scale), F1/F3 keeps are right (green scale).
  const bad = cand === 'A2' || cand === 'S3';
  const a = Math.min(1, v / 0.6);
  const col = bad ? `rgba(248,81,73,${(0.12 + 0.88 * a).toFixed(2)})` : `rgba(63,185,80,${(0.12 + 0.88 * a).toFixed(2)})`;
  return col;
}

async function matrix() {
  const W = 1500, H = 788;
  const rules = Object.keys(RULE_LABEL);
  let b = '';
  b += text(60, 60, 'How often each rule would keep the change', { size: 32, bold: true });
  b += text(60, 98, 'Share of 2,000 resampled windows of the 300 rounds. Red cells are wrong keeps, green cells are right keeps.', { size: 21, fill: MUTED });
  const panels = [['shared/wall', 'Wall time'], ['shared/cpu', 'Thread CPU time']];
  const lx = 60, cw = 108, top = 175, rh = 62;
  panels.forEach(([key, title], p) => {
    const px = 520 + p * (4 * cw + 50);
    b += text(px + 2 * cw, 140, title, { size: 23, bold: true, anchor: 'middle' });
    CANDS.forEach(([c, lab], j) => {
      b += text(px + j * cw + cw / 2, 168, c, { size: 19, fill: MUTED, anchor: 'middle', mono: true });
    });
    rules.forEach((r, i) => {
      const y = top + i * rh;
      CANDS.forEach(([c], j) => {
        const v = D.conditions[key].decisions[r][c].keep_rate;
        b += `<rect x="${px + j * cw + 3}" y="${y + 3}" width="${cw - 6}" height="${rh - 6}" rx="6" fill="${cell(c, v)}" stroke="${BORDER}"/>`;
        b += text(px + j * cw + cw / 2, y + rh / 2 + 8, pct(v, v > 0 && v < 0.1 ? 1 : 0), { size: 21, anchor: 'middle', bold: true });
      });
    });
  });
  rules.forEach((r, i) => { b += text(lx, top + i * rh + rh / 2 + 8, RULE_LABEL[r], { size: 21 }); });
  const ly = top + rules.length * rh + 34;
  b += text(lx, ly, 'A2 = the same binary again (any keep is a false win).  F1, F3 = 1% and 3% less work (a keep is right).', { size: 19, fill: MUTED });
  b += text(lx, ly + 28, 'S3 = 3% more work (a keep merges a regression as a speedup).  Machine: 2 shared vCPUs, other agent jobs running.', { size: 19, fill: MUTED });
  await save(frame(W, H, b), `${OUT_POSTS}/${SLUG}-rule-matrix.webp`);
}

// ---------- 3. The no-op ratchet ----------
async function ratchet() {
  const W = 1500, H = 788;
  const R = D.conditions['shared/wall'].noop_ratchet;
  const keys = ['once/n=1', 'mean1/n=10', 'min/n=10', 'mwu/n=10', 'confirm/n=10'];
  const labels = { 'once/n=1': 'one run each', 'mean1/n=10': '10 runs, mean >1%', 'min/n=10': '10 runs, fastest >0.5%', 'mwu/n=10': '10 runs, U-test', 'confirm/n=10': 'U-test, then repeat' };
  const colors = [RED, ORANGE, YELLOW, BLUE, GREEN];
  let b = '';
  b += text(60, 60, 'Feed a self-improvement loop 50 changes that do nothing', { size: 32, bold: true });
  b += text(60, 98, 'Median of 1,000 simulated runs on the measured A/A wall times. Every kept change is a false win.', { size: 21, fill: MUTED });
  const x0 = 470, x1 = 1120, top = 160, rh = 100;
  b += text(x0, 145, 'no-op changes kept (of 50)', { size: 20, fill: MUTED });
  b += text(1170, 145, 'speedup it believes in', { size: 20, fill: MUTED });
  keys.forEach((k, i) => {
    const y = top + i * rh;
    const r = R[k];
    const w = (r.kept_median / 50) * (x1 - x0);
    b += text(60, y + 52, labels[k], { size: 23 });
    b += `<rect x="${x0}" y="${y + 18}" width="${x1 - x0}" height="50" rx="6" fill="${PANEL}" stroke="${BORDER}"/>`;
    if (w > 0) b += `<rect x="${x0}" y="${y + 18}" width="${w.toFixed(1)}" height="50" rx="6" fill="${colors[i]}"/>`;
    b += text(x0 + Math.max(w, 0) + 12, y + 52, `${r.kept_median}  (p90 ${r.kept_p90})`, { size: 22, bold: true });
    b += text(1170, y + 52, pct(r.claimed_speedup_median), { size: 30, bold: true, fill: colors[i] });
  });
  b += text(60, 712, 'The loop multiplies the gains it measured on each kept change. Real gain: 0%. One-run comparisons "find" a 98% speedup.', { size: 20, fill: MUTED });
  b += text(60, 744, 'Requiring the U-test to pass twice on fresh runs kept none of the 50.', { size: 20, fill: MUTED });
  await save(frame(W, H, b), `${OUT_POSTS}/${SLUG}-noop-ratchet.webp`);
}

// ---------- 4. Power: how often a real 3% gain is kept, by n ----------
async function power() {
  const W = 1500, H = 788;
  const ns = [3, 5, 10, 20, 40, 80];
  const series = [
    ['shared/cpu', 'mwu', BLUE, 'CPU time, U-test'],
    ['shared/cpu', 'confirm', GREEN, 'CPU time, U-test that must repeat'],
    ['shared/wall', 'mwu', ORANGE, 'wall time, U-test'],
    ['shared/wall', 'confirm', YELLOW, 'wall time, U-test that must repeat'],
  ];
  const x0 = 130, x1 = 1060, y0 = 650, y1 = 150;
  const X = (i) => x0 + (i / (ns.length - 1)) * (x1 - x0);
  const Y = (v) => y0 - v * (y0 - y1);
  let b = '';
  b += text(60, 60, 'A real 3% speedup is kept only with many runs, and only on CPU time', { size: 32, bold: true });
  b += text(60, 98, 'Share of windows where each rule keeps F3 (3% less work), against runs per side. False keeps of A2 stayed at or below 1.5%.', { size: 21, fill: MUTED });
  for (let v = 0; v <= 1.001; v += 0.25) {
    b += `<line x1="${x0}" x2="${x1}" y1="${Y(v)}" y2="${Y(v)}" stroke="${BORDER}"/>`;
    b += text(x0 - 14, Y(v) + 7, pct(v), { size: 18, fill: MUTED, anchor: 'end' });
  }
  ns.forEach((n, i) => { b += text(X(i), y0 + 34, 'n = ' + n, { size: 19, fill: MUTED, anchor: 'middle' }); });
  b += text((x0 + x1) / 2, y0 + 70, 'runs per side (per measurement)', { size: 19, fill: MUTED, anchor: 'middle' });
  series.forEach(([cond, rule, col, lab], s) => {
    const pts = ns.map((n, i) => [X(i), Y(D.conditions[cond].decisions[`${rule}/n=${n}`].F3.keep_rate)]);
    b += `<polyline fill="none" stroke="${col}" stroke-width="5" points="${pts.map((p) => p.map((v) => v.toFixed(1)).join(',')).join(' ')}"/>`;
    pts.forEach(([x, y]) => { b += `<circle cx="${x}" cy="${y}" r="7" fill="${col}"/>`; });
    const ly = 200 + s * 60;
    b += `<rect x="1100" y="${ly - 18}" width="34" height="10" fill="${col}"/>`;
    b += text(1146, ly - 6, lab, { size: 20 });
    const last = D.conditions[cond].decisions[`${rule}/n=80`].F3.keep_rate;
    b += text(1146, ly + 22, `n = 80: ${pct(last)}`, { size: 18, fill: MUTED });
  });
  b += text(1100, 480, 'With 2 extra CPU spinners on', { size: 19, fill: MUTED });
  b += text(1100, 506, 'the box, wall time never kept', { size: 19, fill: MUTED });
  const spinMax = Math.max(...ns.map((n) => D.conditions['spinners/wall'].decisions[`mwu/n=${n}`].F3.keep_rate));
  b += text(1100, 532, `F3 more than ${pct(spinMax)} of the time.`, { size: 19, fill: MUTED });
  await save(frame(W, H, b), `${OUT_POSTS}/${SLUG}-power.webp`);
}

// ---------- 0. Header ----------
async function header() {
  const W = 1600, H = 840;
  const R = D.conditions['shared/wall'].noop_ratchet;
  let b = '';
  b += `<rect x="0" y="0" width="${W}" height="8" fill="${BLUE}"/>`;
  b += text(80, 120, 'AI-NATIVE SDLC, MEASURED', { size: 28, fill: BLUE, bold: true });
  b += text(80, 205, 'How many runs before an', { size: 68, bold: true });
  b += text(80, 285, 'automated loop believes', { size: 68, bold: true });
  b += text(80, 365, 'a speedup?', { size: 68, bold: true });
  b += text(80, 430, '50 changes that do nothing, timed on a shared 2-vCPU agent box', { size: 28, fill: MUTED });
  const rows = [['one run each', R['once/n=1'], RED], ['10 runs, mean', R['mean1/n=10'], ORANGE], ['10 runs, U-test', R['mwu/n=10'], BLUE], ['U-test, then repeat', R['confirm/n=10'], GREEN]];
  const x0 = 80, top = 500;
  b += text(x0, top, 'no-op changes kept', { size: 22, fill: MUTED });
  b += text(1270, top, 'claimed speedup', { size: 22, fill: MUTED });
  rows.forEach(([lab, r, col], i) => {
    const y = top + 20 + i * 72;
    b += text(x0, y + 40, lab, { size: 28 });
    b += `<rect x="440" y="${y + 8}" width="760" height="46" rx="6" fill="${PANEL}" stroke="${BORDER}"/>`;
    const w = (r.kept_median / 50) * 760;
    if (w > 0) b += `<rect x="440" y="${y + 8}" width="${w.toFixed(1)}" height="46" rx="6" fill="${col}"/>`;
    b += text(440 + w + 14, y + 41, `${r.kept_median} of 50`, { size: 26, bold: true });
    b += text(1270, y + 42, pct(r.claimed_speedup_median), { size: 34, bold: true, fill: col });
  });
  await save(frame(W, H, b), `${OUT_HEADER}/${SLUG}.webp`);
}

await header();
await timeline();
await matrix();
await ratchet();
await power();
