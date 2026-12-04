#!/usr/bin/env node
// Export the post slides (explorer/slides.html):
//   shopify-fake-reviews-slides.html  the slides in one file, nothing else needed: open it, send it, host it
//   slide-01.png …             2160×2700 (the 1080×1350 slides at 2×), for X
//   slides.pdf                 one slide per page, for a LinkedIn document (carousel) post
//
//   node explorer/slides.mjs [output dir] [--credit "@handle"]     (default: explorer/slides/)
//
// --credit puts a name or handle in the footer of every slide.
// Needs Google Chrome or Chromium (set CHROME=/path/to/chrome if it isn't found) and Node 22 or
// newer. No packages.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const ci = args.indexOf('--credit');
const credit = ci >= 0 ? args.splice(ci, 2)[1] || '' : '';
const out = resolve(args[0] || join(here, 'slides'));
const chrome = [
  process.env.CHROME,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/Applications/Chromium.app/Contents/MacOS/Chromium',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
].find(p => p && existsSync(p));
if (!chrome) {
  console.error('Chrome not found. Set CHROME=/path/to/chrome.');
  process.exit(1);
}
if (typeof WebSocket === 'undefined') {
  console.error('This needs Node 22 or newer (for the built-in WebSocket).');
  process.exit(1);
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
const port = 9300 + Math.floor(Math.random() * 600);
const profile = mkdtempSync(join(tmpdir(), 'shopify-fake-reviews-slides-'));
const proc = spawn(chrome, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });

let ws;
let seq = 0;
const pending = new Map();
const errors = [];
try {
  for (let k = 0; k < 80 && !ws; k++) {
    try {
      const page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(t => t.type === 'page');
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((ok, fail) => ((ws.onopen = ok), (ws.onerror = fail)));
      }
    } catch {
      ws = undefined;
    }
    if (!ws) await sleep(150);
  }
  if (!ws) throw new Error('could not connect to Chrome');
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      pending.get(m.id)(m);
      pending.delete(m.id);
    }
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  };
  const send = (method, params = {}) =>
    new Promise((ok, fail) => {
      const id = ++seq;
      pending.set(id, m => (m.error ? fail(new Error(`${method}: ${m.error.message}`)) : ok(m.result)));
      ws.send(JSON.stringify({ id, method, params }));
    });
  const evaluate = async expression => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result.value;

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1200, height: 1500, deviceScaleFactor: 2, mobile: false });
  const url = pathToFileURL(join(here, 'slides.html'));
  url.search = '?export' + (credit ? '&credit=' + encodeURIComponent(credit) : ''); // stacked at full size, no viewer
  await send('Page.navigate', { url: url.href });
  for (let k = 0; k < 100; k++) {
    if (await evaluate("document.body && document.body.classList.contains('ready')")) break;
    await sleep(100);
  }
  if (errors.length) throw new Error('the slides page failed: ' + errors.join(' | '));
  await evaluate('document.fonts.ready.then(() => true)');
  const rects = await evaluate(`[...document.querySelectorAll('.slide')].map(s => {
    const r = s.getBoundingClientRect();
    return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height };
  })`);
  if (!rects || !rects.length) throw new Error('no slides found in slides.html');

  mkdirSync(out, { recursive: true });
  for (const f of readdirSync(out)) if (/^slide-\d+\.png$/.test(f)) rmSync(join(out, f)); // no leftovers from a longer deck
  for (const [k, r] of rects.entries()) {
    const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...r, scale: 1 } });
    writeFileSync(join(out, `slide-${String(k + 1).padStart(2, '0')}.png`), Buffer.from(shot.data, 'base64'));
  }
  const pdf = await send('Page.printToPDF', { printBackground: true, preferCSSPageSize: true, marginTop: 0, marginBottom: 0, marginLeft: 0, marginRight: 0 });
  writeFileSync(join(out, 'slides.pdf'), Buffer.from(pdf.data, 'base64'));

  // One HTML file: the slides as drawn (no data.js needed), the stylesheet and the viewer, inlined.
  const markup = await evaluate("document.getElementById('deck').innerHTML");
  const inline = (file, tag) => {
    const text = readFileSync(join(here, file), 'utf8');
    if (text.includes(`</${tag}`)) throw new Error(`${file} contains </${tag}> and can't be inlined`);
    return text;
  };
  writeFileSync(
    join(out, 'shopify-fake-reviews-slides.html'),
    `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fake review networks on the Shopify App Store</title>
<!-- Written by explorer/slides.mjs from explorer/slides.html. → ← or click to move, G for all slides, F for full screen. -->
<style>
${inline('slides.css', 'style')}
</style>
</head>
<body>
<main id="deck" class="deck">${markup}</main>
<script>
${inline('slides-viewer.js', 'script')}
</script>
</body>
</html>
`
  );
  const n = String(rects.length).padStart(2, '0');
  console.log(`Wrote ${rects.length} slides to ${out}:\n  shopify-fake-reviews-slides.html  (open it: one file, nothing else needed)\n  slide-01.png … slide-${n}.png  (2160×2700, for X)\n  slides.pdf  (for a LinkedIn document post)`);
} catch (e) {
  console.error(e.message || e);
  process.exitCode = 1;
} finally {
  try {
    ws?.close();
  } catch {}
  proc.kill();
  await sleep(200);
  rmSync(profile, { recursive: true, force: true });
}
