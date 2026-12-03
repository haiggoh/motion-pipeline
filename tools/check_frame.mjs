#!/usr/bin/env node
// check_frame.mjs — measured frame gate (motion-pipeline 0.8.16): load a staged scene in the
// pinned chrome-headless-shell, measure every word span and section-card text AT REST (the style's
// hidden transform / opacity neutralised) and fail when one leaves the safe area (--margin of W/H).
//
// usage: check_frame.mjs --site DIR --width W --height H [--margin 0.05] [--bleed]
//                        [--chrome PATH] [--modules NODE_MODULES_DIR] [--name SCENE] [--help]
//   --site     staged site directory holding index.html (render_scene.sh's work_<scene>/site)
//   --chrome   browser binary (default: $HYPERFRAMES_BROWSER_PATH)
//   --modules  node_modules dir that holds puppeteer-core (default: next to `hyperframes`)
//   --bleed    the style deliberately lets words leave the safe area: report OK, check nothing
//   --name     scene name for messages (default: the site's parent dir without "work_")
// exit: 0 inside ("frame gate: OK"), 1 offenders on stdout as
//       'frame: <scene> word|card "<text>" box x,y,w,h outside safe x,y,w,h by <px>px',
//       2 bad args (usage on stderr), 3 setup (no chrome / no puppeteer-core / page error).
import { createRequire } from 'node:module';
import { existsSync, realpathSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const USAGE = 'usage: check_frame.mjs --site DIR --width W --height H [--margin 0.05] [--bleed] '
  + '[--chrome PATH] [--modules DIR] [--name SCENE] [--help]';
const VALUE_FLAGS = new Set(['--site', '--width', '--height', '--margin', '--chrome', '--modules', '--name']);

function die(code, msg) { process.stderr.write(msg + '\n'); process.exit(code); }

const opt = { margin: '0.05', bleed: false };
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--help' || a === '-h') {
    // the header comment IS the help text
    const src = (await import('node:fs')).readFileSync(new URL(import.meta.url), 'utf8');
    process.stdout.write(src.split('\n').slice(1, 15).map(l => l.replace(/^\/\/ ?/, '')).join('\n') + '\n');
    process.exit(0);
  } else if (a === '--bleed') {
    opt.bleed = true;
  } else if (VALUE_FLAGS.has(a)) {
    if (i + 1 >= argv.length) die(2, `${USAGE}\n(missing value for ${a})`);
    opt[a.slice(2)] = argv[++i];
  } else {
    die(2, `${USAGE}\n(unknown argument: ${a})`);
  }
}
if (!opt.site || !opt.width || !opt.height) die(2, `${USAGE}\n(missing --site/--width/--height)`);
const W = Number(opt.width), H = Number(opt.height), M = Number(opt.margin);
if (!(W > 0 && H > 0 && M >= 0 && M < 0.5)) die(2, `${USAGE}\n(bad --width/--height/--margin)`);
const index = path.join(opt.site, 'index.html');
if (!existsSync(index)) die(2, `${USAGE}\n(no index.html in --site ${opt.site})`);
const scene = opt.name || path.basename(path.dirname(path.resolve(opt.site))).replace(/^work_/, '');

if (opt.bleed) { console.log(`frame gate: OK (${scene}: style bleeds by design, not checked)`); process.exit(0); }

// same rounding as generate.safe_rect
const sx = Math.round(W * M), sy = Math.round(H * M), sw = W - 2 * sx, sh = H - 2 * sy;

const chrome = opt.chrome || process.env.HYPERFRAMES_BROWSER_PATH;
if (!chrome || !existsSync(chrome)) die(3, `frame gate: chrome not found (${chrome || 'no --chrome and HYPERFRAMES_BROWSER_PATH unset'})`);
let modules = opt.modules;
if (!modules) {
  try {   // puppeteer-core ships with hyperframes: <node_modules>/.bin/hyperframes -> <node_modules>
    const hf = execFileSync('/bin/sh', ['-c', 'command -v hyperframes'], { encoding: 'utf8' }).trim();
    modules = path.dirname(path.dirname(hf));
    if (!existsSync(path.join(modules, 'puppeteer-core'))) modules = path.dirname(path.dirname(realpathSync(hf)));
  } catch { modules = ''; }
}
let puppeteer;
try {
  puppeteer = createRequire(path.join(path.resolve(modules), 'noop.js'))('puppeteer-core');   // must be absolute
} catch (e) {
  die(3, `frame gate: puppeteer-core not found under ${modules || '(no node_modules)'}: ${e.message}`);
}

let browser;
try {
  browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: ['--no-sandbox'] });
  const page = await browser.newPage();
  await page.setViewport({ width: W, height: H });
  await page.goto(pathToFileURL(path.resolve(index)).href, { waitUntil: 'load', timeout: 60000 });
  await page.evaluate(() => document.fonts.ready);
  // at rest: whatever the style's hidden initial state, measure the word as it is SHOWN
  await page.addStyleTag({ content: '.line, .line span, .card { transform: none !important; opacity: 1 !important; }' });
  const boxes = await page.evaluate(() => [
    ...[...document.querySelectorAll('.line span')].map(el => {
      const r = el.getBoundingClientRect();
      return { kind: 'word', text: el.textContent, x: r.left, y: r.top, w: r.width, h: r.height };
    }),
    // section cards fill the frame (inset:0): measure their TEXT, not the element (0.8.16 review)
    ...[...document.querySelectorAll('.card')].map(el => {
      const rg = document.createRange(); rg.selectNodeContents(el);
      const r = rg.getBoundingClientRect();
      return { kind: 'card', text: el.textContent.trim(), x: r.left, y: r.top, w: r.width, h: r.height };
    }),
  ]);
  const bad = [];
  for (const b of boxes) {
    if (b.w <= 0 || b.h <= 0) continue;
    const over = Math.max(sx - b.x, sy - b.y, (b.x + b.w) - (sx + sw), (b.y + b.h) - (sy + sh));
    if (over > 0.5) bad.push({ ...b, over });
  }
  if (bad.length) {
    for (const b of bad.slice(0, 20)) {
      console.log(`frame: ${scene} ${b.kind} "${b.text}" box ${Math.round(b.x)},${Math.round(b.y)},${Math.round(b.w)},${Math.round(b.h)} `
        + `outside safe ${sx},${sy},${sw},${sh} by ${Math.ceil(b.over)}px`);
    }
    if (bad.length > 20) console.log(`frame: ${scene} … ${bad.length - 20} more word(s) outside the safe area`);
    process.exitCode = 1;
  } else {
    console.log(`frame gate: OK (${scene}: ${boxes.length} word box(es) inside safe ${sx},${sy},${sw},${sh})`);
  }
} catch (e) {
  process.stderr.write(`frame gate: could not measure ${index}: ${e.message}\n`);
  process.exitCode = 3;
} finally {
  if (browser) await browser.close();
}
