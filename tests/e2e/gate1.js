// Whole Gate 1 session on a phone-sized screen with a fake microphone.
// Run: node tests/e2e/gate1.js [folder for screenshots]
const {chromium, devices} = require('playwright'), {spawn} = require('child_process'), path = require('path');
const PORT = 8123, BASE = `http://localhost:${PORT}`, shots = process.argv[2];
const assert = (ok, why) => { if (!ok) throw new Error('FAILED: ' + why); console.log('ok  ', why); };
(async () => {
  const py = process.env.PYTHON || path.join(__dirname, '../../.venv/bin/python');
  const server = spawn(py, [path.join(__dirname, 'serve.py'), PORT], {stdio: ['ignore', 'pipe', 'inherit']});
  let browser;
  try {
    const info = JSON.parse(await new Promise((r, j) => { let b = ''; server.on('exit', c => j(new Error('server exited ' + c))); server.stdout.on('data', d => { b += d; if (b.includes('\n')) r(b); }); }));
    for (let i = 0; ; i++) { try { await fetch(BASE + '/healthz'); break; } catch (e) { if (i > 50) throw e; await new Promise(r => setTimeout(r, 100)); } }
    browser = await chromium.launch({args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required']});
    const {deviceScaleFactor, ...phone} = devices['Galaxy S9+'];
    const open = async p => {
      const ctx = await browser.newContext({...phone, viewport: {width: 360, height: 740}, permissions: ['microphone']});
      const page = await ctx.newPage(); page.setDefaultTimeout(15000);
      page.on('pageerror', e => { console.log('page error:', e.message); process.exitCode = 1; });
      await page.goto(`${BASE}/p/${p.token}`); return page;
    };
    const shot = (page, name) => shots && page.screenshot({path: path.join(shots, name + '.png'), fullPage: true});
    const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

    const speakers = info.people.filter(p => p.role === 'speaker'), listeners = info.people.filter(p => p.role === 'listener');
    await Promise.all(speakers.map(async (p, n) => {
      const page = await open(p);
      await page.click('#go');
      await page.waitForSelector('#note:not([hidden])');
      if (n === 0) { assert(/18 or over/.test(await page.textContent('#note')), 'no consent, no recording'); await shot(page, '1-consent'); assert(await page.isChecked('[name=demo][value="0"]'), 'public use starts at No'); }
      await page.check('#adult'); await page.check('#testing'); await page.click('#go');
      await page.waitForSelector('#rec');
      if (n === 0) {
        assert(await page.locator('.pic.target').count() === 1 && await fits(page), 'one glowing picture, page fits a phone'); await shot(page, '2-speak');
        await page.click('#rec'); await page.waitForTimeout(1500); await page.click('#stop');
        await page.waitForSelector('#note:not([hidden])'); assert(/too short/.test(await page.textContent('#note')), 'short recording is refused');
        let dropped = 0; await page.route('**/clip/**', r => dropped++ ? r.continue() : r.abort());
        page.dropped = () => dropped;
      }
      await page.click('#rec'); await page.waitForTimeout(6200); await page.click('#stop');
      await page.waitForSelector('#send'); if (n === 0) await shot(page, '3-review');
      await page.click('#send'); await page.waitForSelector('text=You\'re finished');
      if (n === 0) assert(page.dropped() === 2, 'upload survives a dropped connection');
    }));
    assert(true, 'every speaker recorded and sent');
    await Promise.all(listeners.map(async (p, n) => {
      const page = await open(p);
      await page.check('#adult'); await page.check('#testing'); await page.check('[value=ego]'); await page.check('[value=hau]'); await page.click('#go');
      for (let i = 0; i < 5; i++) {
        await page.waitForSelector(`text=${i} finished`);
        if (n === 0 && i === 0) { await page.click('.pic >> nth=0'); assert(/play the recording/.test(await page.textContent('#note')), 'must listen before choosing'); assert(await page.locator('.pic.target').count() === 0, 'listener sees no glowing picture'); }
        await page.evaluate(() => document.querySelector('audio').play());
        await (i === 1 ? page.click('#cant') : page.click(`.pic >> nth=${i}`));
        await page.click(i === 2 ? '[data-l=mixed]' : '[data-l=yes]');
        if (n === 0 && i === 0) { assert(await fits(page), 'listening page fits a phone'); await shot(page, '4-listen'); }
        await page.click('#send');
      }
      await page.waitForSelector('text=You\'re finished');
    }));
    const op = await (await fetch(`${BASE}/op/${info.op}`)).text();
    assert(/4 of 4 clips, 12 of 12 listens/.test(op) && /1 of 1 clips, 3 of 3 listens/.test(op), 'operator page shows a complete session');
    const page = await open(speakers[0]);
    await page.click('#del'); await page.click('#yes'); await page.waitForSelector('text=Deleted');
    assert(/3 of 4 clips, 9 of 9 listens, 1 dropped/.test(await (await fetch(`${BASE}/op/${info.op}`)).text()), 'one-tap delete removes the clip');
    console.log('PASS');
  } catch (e) { console.error(e.message); process.exitCode = 1; }
  finally { if (browser) await browser.close(); server.kill(); }
})();
