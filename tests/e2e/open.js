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
      // a phone with a fingerprint sensor that always agrees, unless told not to
      page.cdp = await ctx.newCDPSession(page); await page.cdp.send('WebAuthn.enable');
      page.sensor = (await page.cdp.send('WebAuthn.addVirtualAuthenticator', {options: {protocol: 'ctap2', transport: 'internal', hasResidentKey: true,
        hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true}})).authenticatorId;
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
    assert(await ada.locator('main .grid button').count() === 8 && await fits(ada), 'eight languages to speak, one tap from the home page'); await shot(ada, 'o2-language');
    await ada.click('button:has-text("Yorùbá")'); await ada.waitForSelector('text=What would you like to do?');
    assert(/no pay yet/.test(await ada.textContent('main')), 'it says there\'s no pay before anyone starts'); await shot(ada, 'o3-choose');
    await ada.click('button:has-text("Speak")'); await ada.waitForSelector('text=Before you start');
    assert(/Anyone using the app may hear it/.test(await ada.textContent('main')) && !await micOn(ada), 'consent comes before any recording'); await shot(ada, 'o4-consent');
    assert(await ada.locator('input[name=learn]').first().isChecked(), 'whether AI may learn from them starts at no');
    await ada.click('fieldset:has-text("teach AI your language") label:has-text("Yes")'); await agree(ada);
    await ada.waitForSelector('h1:has-text("Keep your account")'); assert(!await micOn(ada) && await fits(ada), 'before the first picture they\'re asked to keep their account'); await shot(ada, 'o4b-account');
    await ada.cdp.send('WebAuthn.setUserVerified', {authenticatorId: ada.sensor, isUserVerified: false});
    await ada.click('button:text-is("Turn on sign-in")'); await ada.waitForSelector('text=That didn\'t finish'); assert(true, 'a finger the phone doesn\'t know changes nothing');
    await ada.cdp.send('WebAuthn.setUserVerified', {authenticatorId: ada.sensor, isUserVerified: true});
    await ada.click('button:text-is("Turn on sign-in")'); await ada.click('button:text-is("Turn on")');
    await ada.waitForSelector('text=Describe the glowing picture in Yoruba'); await ada.waitForSelector('text=Hold and speak'); await shot(ada, 'o5-speak');
    assert(await micOn(ada), 'the microphone is on to record');
    await record(ada); assert(!await micOn(ada), 'and off as soon as they stop');
    await ada.click('button:has-text("Send")'); await ada.waitForSelector('text=1 sent'); assert(true, 'a recording is sent with nobody there to listen yet');
    assert(await micOn(ada) || (await ada.waitForSelector('button:has-text("Hold and speak"):enabled'), await micOn(ada)), 'the microphone comes back by itself for the next picture');

    // a second one, with the signal lost, sent while they look at another page
    await record(ada); await ada.context().setOffline(true); await ada.click('button:has-text("Send")'); await ada.waitForSelector('text=Saved on this phone');
    await ada.click('[aria-label="Open the menu"]'); await shot(ada, 'o6-menu'); await ada.click('dialog button:text-is("Dashboard")');
    await ada.context().setOffline(false);
    await ada.waitForFunction(() => document.querySelectorAll('main li').length === 2, null, {timeout: 30000});
    assert(/Waiting for listeners/.test(await ada.textContent('main')), 'a saved recording goes out from any page, and both show as waiting'); await shot(ada, 'o7-mine');

    const bisi = await person();
    await bisi.goto(BASE + '/app?speak=yor'); await bisi.click('button:has-text("Listen")'); await agree(bisi);
    await bisi.click('text=I can\'t do this here'); await bisi.waitForSelector('text=Save your private link'); await shot(bisi, 'o7b-link'); await bisi.click('button:text-is("Carry on")');
    await bisi.waitForSelector('h1:text-is("Choose a recording")'); await shot(bisi, 'o7c-list'); await bisi.click('main li button'); await bisi.waitForSelector('text=Which picture?'); await bisi.click('button:has-text("Play")'); await bisi.waitForTimeout(600); await shot(bisi, 'o8-listen');
    assert(await fits(bisi), 'someone who follows a shared link hears a stranger at once');
    await bisi.click('main img >> nth=0'); await bisi.waitForSelector('text=Was that Yoruba?'); await bisi.click('button:text-is("Yes")');
    await bisi.waitForFunction(() => /1 finished|Nothing to hear yet/.test(document.body.textContent));
    await ada.waitForFunction(() => /Heard by 1\. [01] found your picture/.test(document.body.textContent), null, {timeout: 30000});
    assert(true, 'the speaker sees that a stranger listened'); await shot(ada, 'o9-heard');

    // the second clip is a copy of the first beep, so nobody hears it
    assert(/sounds like a recording we already have/.test(await ada.textContent('main')), 'a copy is called a copy');
    await bisi.waitForSelector('text=Nothing to hear yet'); await shot(bisi, 'o10-empty');

    // coming back with no link, on the same phone
    await ada.goto(BASE + '/app/mine'); await ada.waitForSelector('h1:text-is("Dashboard")'); assert(true, 'an old page\'s address opens the page it moved to');
    await ada.click('header a:has-text("Regenesys")'); await ada.waitForSelector('.hero'); assert(new URL(ada.url()).pathname === '/', 'the logo leads to the front page');
    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog a:text-is("Dashboard")'); await ada.waitForSelector('h1:text-is("Dashboard")'); await shot(ada, 'o10b-dashboard');
    assert(await ada.locator('text=Which language').count() === 0, 'the phone remembers them');
    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Account")'); await ada.waitForSelector('h1:text-is("Account")'); assert(await fits(ada), 'the account page fits');
    await ada.click('label:has-text("Yoruba")'); await ada.click('label:has-text("French")'); await shot(ada, 'o11-account'); const tongues = ada.locator('section:has(h2:text-is("Languages you speak"))'); await tongues.locator('button').click(); await tongues.locator('text=Saved').waitFor();
    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Dashboard")');
    await ada.click('button:has-text("Speak")'); await ada.waitForSelector('text=Turn on the microphone, text=in French').catch(() => undefined);
    await ada.click('button:text-is("Turn on")'); await ada.waitForSelector('text=Describe the glowing picture in French'); assert(true, 'they can switch to another language they speak');
    await ada.evaluate(() => { Object.defineProperty(document, 'hidden', {value: true, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); });
    assert(!await micOn(ada), 'the microphone goes off when they leave the page');

    // out here, and in again on another phone
    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Account")');
    assert(await ada.locator('fieldset:has-text("teach AI your language") input').nth(1).isChecked(), 'their answer about AI is kept'); await shot(ada, 'o11b-choices');
    const {credentials} = await ada.cdp.send('WebAuthn.getCredentials', {authenticatorId: ada.sensor});
    assert(credentials.length === 1 && credentials[0].isResidentCredential, 'the phone holds one passkey');
    const old = BASE + '/app#' + await ada.evaluate(() => localStorage.getItem('me'));
    await ada.click('main button:text-is("Sign out")'); await ada.waitForSelector('text=Which language do you speak?');
    assert(await ada.evaluate(() => !localStorage.getItem('me')), 'signing out makes this phone forget them');
    await ada.goto(BASE + '/'); await ada.goto(old); await ada.waitForSelector('text=We couldn\'t open this'); assert(true, 'and the old address in its history opens nothing');
    const ada2 = await person();
    await ada2.goto(BASE + '/'); await ada2.click('[aria-label="Open the menu"]'); await shot(ada2, 'o11d-menu'); await ada2.click('dialog a:text-is("Sign in")');
    await ada2.waitForSelector('h1:has-text("Sign in")'); await shot(ada2, 'o11e-signin');
    await ada2.click('button:text-is("Sign in")'); await ada2.waitForSelector('text=That didn\'t finish'); assert(true, 'a phone with no passkey says so and lets them try again');
    await ada2.cdp.send('WebAuthn.addCredential', {authenticatorId: ada2.sensor, credential: credentials[0]});
    await ada2.click('button:text-is("Sign in")'); await ada2.waitForSelector('h1:text-is("Dashboard")'); await ada2.waitForFunction(() => document.querySelectorAll('main li').length === 2);
    await ada2.click('[aria-label="Open the menu"]'); await ada2.click('dialog button:text-is("Account")'); await ada2.waitForSelector('main button:text-is("Sign out")');
    assert(await ada2.locator('text=Copy my private link').count() === 0, 'on another phone their fingerprint brings back both recordings');
    // back on the first phone. The sensors here count each use, and the server refuses a count that goes backwards, so it gets the newer copy
    await ada.cdp.send('WebAuthn.clearCredentials', {authenticatorId: ada.sensor});
    await ada.cdp.send('WebAuthn.addCredential', {authenticatorId: ada.sensor, credential: (await ada2.cdp.send('WebAuthn.getCredentials', {authenticatorId: ada2.sensor})).credentials[0]});
    await ada.goto(BASE + '/app?signin'); await ada.click('button:text-is("Sign in")'); await ada.waitForSelector('h1:text-is("Dashboard")');

    await ada.click('[aria-label="Open the menu"]'); await ada.click('dialog button:text-is("Delete everything I gave")'); await ada.click('text=Yes, delete it');
    await ada.waitForSelector('h1:has-text("Deleted")'); await ada.click('text=Start again'); await ada.waitForSelector('text=Which language do you speak?');
    assert(await ada.evaluate(() => !localStorage.getItem('me')), 'after deleting, the phone forgets them too');
    await ada.click('text=I already have an account'); await ada.click('button:text-is("Sign in")'); await ada.waitForSelector('text=We don\'t know that passkey'); assert(true, 'and the passkey left on the phone opens nothing');
    await ada2.reload(); await ada2.waitForSelector('text=We couldn\'t open this'); assert(true, 'their other phone is signed out too');
    for (const width of [320, 1280]) { const p = await person(); await p.setViewportSize({width, height: 700}); for (const at of ['/', '/how', '/ai', '/app', '/app?signin']) { await p.goto(BASE + at); await p.waitForTimeout(300); assert(await fits(p), `${at} fits ${width}`); } if (width > 1000) { await p.goto(BASE + '/'); await shot(p, 'o12-wide'); } }
    console.log('PASS');
  } catch (e) { console.log(e.message); process.exitCode = 1; }
  finally { await browser?.close(); server.kill(); }
})();
