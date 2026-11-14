// Frame-accurate renderer: seeks the page's timeline, screenshots every frame that can differ from the previous
// one, and pipes PNGs to ffmpeg.   node render.js build/video.html build/silent.mp4      (full video, 30 fps)
//                                  node render.js build/video.html --shots DIR t1 t2 ...  (stills for review)
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
const FPS = 30;
(async () => {
  const [html, out, ...rest] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  page.on('pageerror', e => { console.error('PAGE ERROR', e.message); process.exitCode = 1; });
  await page.goto('file://' + path.resolve(html));
  await page.evaluate(() => document.fonts.ready);
  const total = await page.evaluate(() => window.TOTAL);
  const spans = await page.evaluate(() => window.SPANS);
  if (out === '--shots') {
    const dir = rest[0];
    for (const t of rest.slice(1).map(Number)) {
      await page.evaluate(t => window.seek(t), t);
      await page.screenshot({ path: path.join(dir, `t${t.toFixed(1).padStart(6, '0')}.png`) });
    }
    await browser.close(); return;
  }
  const nframes = Math.ceil(total * FPS);
  const dyn = new Uint8Array(nframes + 1), pad = 2 / FPS;
  for (const [a, b] of spans)
    for (let f = Math.max(0, Math.floor((a - pad) * FPS)); f <= Math.min(nframes, Math.ceil((b + pad) * FPS)); f++) dyn[f] = 1;
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'png', '-i', '-',
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
  let last = null, shots = 0; const t0 = Date.now();
  for (let f = 0; f < nframes; f++) {
    if (dyn[f] || !last) { await page.evaluate(t => window.seek(t), f / FPS); last = await page.screenshot({ type: 'png' }); shots++; }
    if (!ff.stdin.write(last)) await new Promise(r => ff.stdin.once('drain', r));
    if (f % 900 === 0) console.error(`frame ${f}/${nframes}, ${shots} rendered, ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  ff.stdin.end();
  await new Promise(r => ff.on('close', r));
  console.error(`done: ${nframes} frames, ${shots} rendered, ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  await browser.close();
})();
