// Two strangers use the app with no invitation: one speaks, the other listens. From the home page to "found your picture".
// Every voice here is a fake microphone's beep. Build web/ first. Run: node tests/e2e/open.js [folder for screenshots]
const {chromium, devices} = require('playwright'), {spawn} = require('child_process'), path = require('path');
const PORT = 8126, BASE = `http://localhost:${PORT}`, shots = process.argv[2];
const assert = (ok, why) => { if (!ok) throw new Error('FAILED: ' + why); console.log('ok  ', why); };
(async () => {
  const py = process.env.PYTHON || path.join(__dirname, '../../.venv/bin/python');
  const server = spawn(py, [path.join(__dirname, 'serve_open.py'), PORT], {stdio: ['ignore', 'inherit', 'inherit']});
  let browser;
  try {
    for (let i = 0; ; i++) { try { await fetch(BASE + '/healthz'); break; } catch (e) { if (i > 100) throw e; await new Promise(r => setTimeout(r, 100)); } }
    browser = await chromium.launch({args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']});
    const {deviceScaleFactor, ...phone} = devices['Galaxy S9+'];
    const person = async () => {
      const ctx = await browser.newContext({...phone, viewport: {width: 360, height: 740}, permissions: ['microphone'], deviceScaleFactor: shots ? 2 : 1});
      const page = await ctx.newPage(); page.setDefaultTimeout(12000);
      page.on('pageerror', e => { if (/ViewTransition opt-in disabled/.test(e.message)) return;      // the browser's own note, see site.js
        console.log('page error:', e.message); process.exitCode = 1; });
      await page.addInitScript(() => { const get = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); window.mics = [];
        navigator.mediaDevices.getUserMedia = async x => { const s = await get(x); window.mics.push(...s.getTracks()); return s; }; });
      return page;
    };
    const shot = async (page, name) => { if (shots) { await page.waitForTimeout(500); await page.screenshot({path: path.join(shots, name + '.png')}); } };
    const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    const micOn = page => page.evaluate(() => window.mics.some(t => t.readyState === 'live'));
    const agree = async page => { await page.check('text=I am 18 or older.'); await page.check('text=I agree to take part.'); await page.click('button:text-is("Start")'); };
    const record = async page => { await page.click('button:has-text("Hold and speak")'); await page.waitForTimeout(5700); await page.click('text=Let go to finish'); await page.waitForSelector('text=Listen, then send it'); };

    const ada = await person();
    await ada.goto(BASE + '/'); await shot(ada, 'o1-home');
    await ada.click('.hero a:has-text("Start speaking")');
    await ada.waitForSelector('text=Which language do you speak?');
    assert(await ada.locator('main button').count() === 8 && await fits(ada), 'eight languages to speak, one tap from the home page'); await shot(ada, 'o2-language');
    await ada.click('button:has-text("Yorùbá")'); await ada.waitForSelector('text=What would you like to do?');
    assert(/no pay yet/.test(await ada.textContent('main')), 'it says there\'s no pay before anyone starts'); await shot(ada, 'o3-choose');
    await ada.click('button:has-text("Speak")'); await ada.waitForSelector('text=Before you start');
    assert(/Anyone using the app may hear it/.test(await ada.textContent('main')) && !await micOn(ada), 'consent comes before any recording'); await shot(ada, 'o4-consent');
    await agree(ada); await ada.click('button:text-is("Turn on")');
    await ada.waitForSelector('text=Describe the glowing picture in Yoruba'); await ada.waitForSelector('text=Hold and speak'); await shot(ada, 'o5-speak');
    assert(await micOn(ada), 'the microphone is on to record');
    await record(ada); assert(!await micOn(ada), 'and off as soon as they stop');
    await ada.click('button:has-text("Send")'); await ada.waitForSelector('text=1 sent'); assert(true, 'a recording is sent with nobody there to listen yet');
    assert(await micOn(ada) || (await ada.waitForSelector('button:has-text("Hold and speak"):enabled'), await micOn(ada)), 'the microphone comes back by itself for the next picture');

    // a second one, with the signal lost, sent while they look at another page
    await record(ada); await ada.context().setOffline(true); await ada.click('button:has-text("Send")'); await ada.waitForSelector('text=Saved on this phone');
    await ada.click('[aria-label="Open the menu"]'); await shot(ada, 'o6-menu'); await ada.click('dialog button:text-is("My recordings")');
    await ada.context().setOffline(false);
    await ada.waitForFunction(() => document.querySelectorAll('main li').length === 2, null, {timeout: 30000});
    assert(/Waiting for listeners/.test(await ada.textContent('main')), 'a saved recording goes out from any page, and both show as waiting'); await shot(ada, 'o7-mine');

    const bisi = await person();
    await bisi.goto(BASE + '/app?speak=yor'); await bisi.click('button:has-text("Listen")'); await agree(bisi);
    await bisi.waitForSelector('text=Which picture?'); await bisi.click('button:has-text("Play")'); await bisi.waitForTimeout(600); await shot(bisi, 'o8-listen');
    assert(await fits(bisi), 'someone who follows a shared link hears a stranger at once');
    await bisi.click('main img >> nth=0'); await bisi.waitForSelector('text=Was that Yoruba?'); await bisi.click('button:text-is("Yes")');
    await bisi.waitForFunction(() => /1 finished|Nothing to hear yet/.test(document.body.textContent));
    await ada.waitForFunction(() => /Heard by 1\. [01] found your picture/.test(document.body.textContent), null, {timeout: 30000});
    assert(true, 'the speaker sees that a stranger listened'); await shot(ada, 'o9-heard');

    // the second clip is a copy of the first beep, so nobody hears it
    assert(/sounds like a recording we already have/.test(await ada.textContent('main')), 'a copy is called a copy');
    await bisi.waitForSelector('text=Nothing to hear yet'); await shot(bisi, 'o10-empty');

    // coming back with no link, on the same phone
    await ada.goto(BASE + '/app'); await ada.waitForSelector('text=What would you like to do?');
    assert(await ada.locator('text=Which language').count() === 0, 'the phone remembers them');
    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Languages you speak")');
    await ada.click('label:has-text("Yoruba")'); await ada.click('label:has-text("French")'); await shot(ada, 'o11-languages'); await ada.click('button:text-is("Save")');
    await ada.click('button:has-text("Speak")'); await ada.waitForSelector('text=Turn on the microphone, text=in French').catch(() => undefined);
    await ada.click('button:text-is("Turn on")'); await ada.waitForSelector('text=Describe the glowing picture in French'); assert(true, 'they can switch to another language they speak');
    await ada.evaluate(() => { Object.defineProperty(document, 'hidden', {value: true, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); });
    assert(!await micOn(ada), 'the microphone goes off when they leave the page');

    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Delete everything I gave")'); await ada.click('text=Yes, delete it');
    await ada.waitForSelector('h1:has-text("Deleted")'); await ada.click('text=Start again'); await ada.waitForSelector('text=Which language do you speak?');
    assert(await ada.evaluate(() => !localStorage.getItem('me')), 'after deleting, the phone forgets them too');
    for (const width of [320, 1280]) { const p = await person(); await p.setViewportSize({width, height: 700}); for (const at of ['/', '/how', '/app']) { await p.goto(BASE + at); await p.waitForTimeout(300); assert(await fits(p), `${at} fits ${width}`); } if (width > 1000) { await p.goto(BASE + '/'); await shot(p, 'o12-wide'); } }
    console.log('PASS');
  } catch (e) { console.log(e.message); process.exitCode = 1; }
  finally { await browser?.close(); server.kill(); }
})();
