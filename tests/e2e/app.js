// The real app on a phone-sized screen with a fake microphone: record, lose signal, close the page, come back, listen, delete.
// Build web/ first. Run: node tests/e2e/app.js [folder for screenshots]
const {chromium, devices} = require('playwright'), {spawn} = require('child_process'), path = require('path');
const PORT = 8124, BASE = `http://localhost:${PORT}`, shots = process.argv[2];
const assert = (ok, why) => { if (!ok) throw new Error('FAILED: ' + why); console.log('ok  ', why); };
(async () => {
  const py = process.env.PYTHON || path.join(__dirname, '../../.venv/bin/python');
  const server = spawn(py, [path.join(__dirname, 'serve_app.py'), PORT], {stdio: ['ignore', 'pipe', 'inherit']});
  let browser;
  try {
    const links = JSON.parse(await new Promise((r, j) => { let b = ''; server.on('exit', c => j(new Error('server exited ' + c))); server.stdout.on('data', d => { b += d; if (b.includes('\n')) r(b); }); }));
    for (let i = 0; ; i++) { try { await fetch(BASE + '/healthz'); break; } catch (e) { if (i > 50) throw e; await new Promise(r => setTimeout(r, 100)); } }
    browser = await chromium.launch({args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']});
    const {deviceScaleFactor, ...phone} = devices['Galaxy S9+'];
    const person = () => browser.newContext({...phone, viewport: {width: 360, height: 740}, permissions: ['microphone']});
    const open = async (ctx, token) => {
      const page = await ctx.newPage(); page.setDefaultTimeout(12000);
      page.on('pageerror', e => { console.log('page error:', e.message); process.exitCode = 1; });
      page.on('console', m => { if (/Content Security Policy/.test(m.text())) { console.log(m.text()); process.exitCode = 1; } });
      await page.goto(`${BASE}/app#${token}`); return page;
    };
    const shot = async (page, name) => { if (shots) { await page.waitForTimeout(450); await page.screenshot({path: path.join(shots, name + '.png'), fullPage: true}); } };
    const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    const agree = async page => { await page.check('text=I am 18 or older.'); await page.check('text=I agree to take part.'); await page.click('button:text-is("Start")'); };
    const hold = async (page, ms, label = 'Hold and speak') => {
      const b = page.locator(`button:has-text("${label}")`); await b.scrollIntoViewIfNeeded();
      const {x, y, width, height} = await b.boundingBox();
      await page.mouse.move(x + width / 2, y + height / 2); await page.mouse.down(); await page.waitForTimeout(ms);
      return () => page.mouse.up();
    };

    let firstPassed; const first = new Promise(r => { firstPassed = r; });     // every fake microphone plays the same beep, so a second clip counts as a copy
    const speaker = async () => {
      const ctx = await person(); let page = await open(ctx, links.speaker);
      await page.click('button:text-is("Start")');
      assert(/18 or older/.test(await page.textContent('[role=alert]')), 'no consent, no recording');
      assert(await page.isChecked('[name=demo] >> nth=0') && await page.isChecked('[name=research] >> nth=0'), 'sharing starts at No');
      await shot(page, '1-consent'); await agree(page);
      await page.click('button:text-is("Turn on")');
      await page.waitForSelector('text=Describe the glowing picture in Eggon');
      assert(await page.locator('img[alt$="the one to describe"]').count() === 1 && await page.locator('img').count() === 6, 'six pictures, one glowing');
      assert(await fits(page), 'speaking page fits a phone'); await shot(page, '2-speak');
      const keyWas = (await page.locator('text=Hold and speak').boundingBox()).y; await (await hold(page, 1200))();
      await page.waitForSelector('text=Too short'); assert(true, 'short recording is refused'); await page.waitForTimeout(300); await shot(page, '2b-short');
      const problem = await page.locator('[role=alert]').boundingBox(), key = await page.locator('text=Hold and speak').boundingBox(); assert(problem.y + problem.height < key.y && problem.y > 0 && Math.abs(key.y - keyWas) < 5, 'the reason shows on the recorder, and the button stays where it was');
      const letGo = await hold(page, 5700); await shot(page, '3-recording'); await letGo();
      await page.waitForSelector('text=Listen, then send it'); await shot(page, '4-review');
      await page.click('text=Mistake'); await page.waitForSelector('text=Hold and speak'); assert(true, 'a mistake can be recorded again');
      const b = page.locator('button:has-text("Hold and speak")'); await b.click(); await page.waitForTimeout(5700);
      await page.click('text=Let go to finish'); await page.waitForSelector('text=Listen, then send it'); assert(true, 'one tap to start, one to stop');
      await ctx.setOffline(true); await page.click('button:has-text("Send")');
      await page.waitForSelector('text=Saved on this phone'); await shot(page, '5-offline');
      await page.close(); await ctx.setOffline(false);
      page = await open(ctx, links.speaker);
      await page.waitForFunction(async () => (await indexedDB.databases()).length > 0);
      let mine = [];
      for (let i = 0; i < 60 && !mine.some(c => c.status === 'passed'); i++) { await page.waitForTimeout(500); mine = (await (await fetch(BASE + '/test/clips')).json()).filter(c => c.theirs); }
      assert(mine.length === 1 && mine[0].status === 'passed', 'saved clip sent itself after reopening, once, and a synthetic panel passed it: ' + JSON.stringify(mine)); firstPassed();
      await page.click('[aria-label="Open the menu"]'); await page.click('dialog button:text-is("Delete everything I gave")'); await shot(page, '6-delete'); await page.click('text=Yes, delete it');
      await page.waitForSelector('h1:has-text("Deleted")');
      let left = true;      // the validator drops its copy on its next pass, which takes longer on a busy machine
      for (let i = 0; i < 30 && left; i++) { await page.waitForTimeout(500); left = (await (await fetch(BASE + '/test/clips')).json()).some(c => c.theirs); }
      assert(!left, 'one-tap delete drops the clip');
    };
    const listener = async () => {
      // This person's server is one version behind the site, which happens on every update
      const ctx = await person(); await ctx.route('**/api/state*', async r => { const a = await r.fetch(), s = await a.json(); delete s.on_subnet; delete s.earned; if (s.listen) { delete s.listen.list; delete s.listen.chosen; delete s.listen.waiting; } await r.fulfill({response: a, json: s}); });
      const page = await open(ctx, links.listener);
      assert(!/record your voice/.test(await page.textContent('body')), 'listeners aren\'t asked about voice');
      await agree(page);
      for (let i = 0; i < 4; i++) {
        await page.waitForSelector(`text=${i} finished`);
        if (i === 0) {
          await page.click('main img >> nth=0'); assert(/Play the recording/.test(await page.textContent('[role=alert]')), 'must listen before choosing');
          assert(await page.locator('img[alt*="describe"]').count() === 0 && await fits(page), 'listener sees no hint, and the page fits'); await shot(page, '7-listen');
        }
        await page.click('button:has-text("Play")'); await page.waitForSelector('text=/Stop|Play again/');
        await (i === 1 ? page.click('text=I can\'t tell >> nth=0') : page.click(`main img >> nth=${i}`));
        await page.waitForSelector('text=Was that Eggon?'); if (i === 0) await shot(page, '8-language');
        await page.click(i === 2 ? 'text=Mixed with another language' : 'button:text-is("Yes")');
      }
      await page.waitForSelector('text=4 finished'); assert(true, 'four listens answered');
    };
    const both = async () => {
      const page = await open(await person(), links.both);
      await agree(page); await page.click('button:has-text("Listen")'); await page.waitForSelector('h1:text-is("Choose a recording")');
      assert(await page.locator('main img').count() === 0 && /seconds/.test(await page.textContent('main li')) && await fits(page), 'the list says the language and the length, and shows no pictures'); await shot(page, '7b-list');
      await page.locator('main li button').last().click(); await page.waitForSelector('text=Which picture?');
      await page.click('[aria-label="Open the menu"]'); await page.click('dialog button:text-is("Dashboard")'); await page.click('main button:has-text("Speak")'); await page.click('button:text-is("Turn on")');
      await page.waitForSelector('text=Describe the glowing'); const first = await page.locator('main img').first().getAttribute('src');
      await page.click('text=No word for this');
      await page.waitForFunction(old => { const i = document.querySelector('img'); return i && i.src !== old; }, first);
      assert(true, 'someone who does both can switch, and can skip a picture');
      await page.click('[aria-label="Open the menu"]'); await page.waitForTimeout(400); await shot(page, '13-menu');
      const pages = await page.locator('dialog nav > *').allTextContents(), listed = ['Dashboard', 'Speak', 'Listen', 'Account', 'How it works', 'Privacy', 'Delete everything I gave'];
      assert(listed.every(p => pages.includes(p)) && pages.length === new Set(pages).size && await page.locator('dialog [aria-current=page]').textContent() === 'Speak', 'the menu lists every page and marks this one');
      await page.keyboard.press('Escape'); await page.waitForSelector('dialog', {state: 'detached'});
      await page.click('[aria-label="Open the menu"]'); await page.click('dialog button:text-is("Listen")'); await page.waitForSelector('text=Which picture?');
      assert(new URL(page.url()).pathname === '/app/listen' && page.url().endsWith('#' + links.both), 'each page has its own address, and the link key stays');
      await page.goBack(); await page.waitForSelector('text=Hold and speak'); await page.goBack(); await page.waitForSelector('h1:text-is("Dashboard")'); assert(true, 'the Back button works');
      assert(await page.getAttribute('header a', 'target') === '_blank', 'the logo opens beside someone whose key is only in their link');
    };
    const hausa = async () => {
      const said = require('../../web/src/words/hau.json'), english = Object.keys(said).filter(k => k.length > 6).map(k => k.split(/\{\d\}/)[0]).filter(k => k.length > 6);
      const page = await open(await person(), links.hausa);
      const clean = async where => {
        const text = await page.locator('main').innerText(), left = english.filter(k => text.includes(k));
        assert(left.length === 0 && await fits(page), `${where} is all Hausa and fits` + (left.length ? ': ' + left : ''));
      };
      const tap = s => page.click(`button:text-is("${said[s]}")`);
      await page.selectOption('header select', 'hau'); await page.waitForSelector(`text=${said['Before you start']}`);
      assert(/Not checked by a Hausa speaker/.test(await page.textContent('header')), 'draft Hausa says it\'s a draft');
      await tap('Start'); await page.waitForSelector('[role=alert]'); await clean('consent'); await shot(page, '9-hausa-consent');
      await page.check(`text=${said['I am 18 or older.']}`); await page.check(`text=${said['I agree to take part.']}`); await tap('Start');
      await page.click(`button:has-text("${said['Speak']}")`); await clean('microphone page'); await tap('Turn on');
      await page.waitForSelector(`text=${said['Hold and speak']}`); await clean('speaking page');
      await (await hold(page, 900, said['Hold and speak']))(); await page.waitForSelector(`text=${said['Too short. Speak for at least {0} seconds.'].replace('{0}', 5)}`);
      await shot(page, '10-hausa-speak');
      await (await hold(page, 5700, said['Hold and speak']))(); await page.waitForSelector(`text=${said['Listen, then send it']}`); await clean('review page');
      await first; await tap('Send'); await page.waitForSelector(`text=${said['{0} sent'].replace('{0}', 1)}`);
      await page.reload(); await page.waitForSelector('main h1'); await clean('page after closing and reopening'); assert(new URL(page.url()).pathname === '/app/speak', 'Hausa and the page are remembered');
      await page.click(`[aria-label="${said['Open the menu']}"]`); await page.waitForTimeout(400); await shot(page, '12-hausa-menu');
      await page.click(`dialog button:text-is("${said['Dashboard']}")`); await page.waitForSelector(`h1:text-is("${said['Dashboard']}")`); await clean('dashboard');
      await page.click(`[aria-label="${said['Open the menu']}"]`); await page.click(`dialog button:text-is("${said['Account']}")`); await page.waitForSelector(`h1:text-is("${said['Account']}")`); await clean('account'); await page.goBack();
      await page.click(`button:has-text("${said['Listen']}")`); await page.waitForSelector(`text=${said['Choose a recording']}`); await clean('list of recordings'); await page.click('main li button'); await page.waitForSelector(`text=${said['Which picture?']}`); await clean('listening page');
      await page.click(`button:has-text("${said['Play']}")`); await page.waitForSelector(`text=/${said['Stop']}|${said['Play again']}/`); await tap('I can\'t tell');
      await page.waitForSelector(`text=${said['Mixed with another language']}`); await clean('language question'); await shot(page, '11-hausa-listen');
    };
    // Every language on every kind of screen, on the smallest phone we support. The person agrees in the last one.
    const languages = async () => {
      const all = require('../../web/src/languages.json'), ctx = await person(), page = await open(ctx, links.languages), pick = 'header select';
      await page.setViewportSize({width: 320, height: 640});
      await ctx.route(/\/kor-/, r => r.abort()); await page.selectOption(pick, 'kor'); await page.waitForTimeout(400);
      assert(await page.locator('main h1:text-is("Before you start")').count() === 1 && await page.inputValue(pick) === 'en' && await page.getAttribute('html', 'lang') === 'en', 'a language that can\'t load leaves the screens in English, and says so');
      await ctx.unroute(/\/kor-/); await page.reload(); await page.waitForSelector('text=Before you start');
      const each = async (name, title) => {
        for (const code of Object.keys(all)) {
          const said = require(`../../web/src/words/${code}.json`), english = Object.keys(said).filter(k => k.length > 6).map(k => k.split(/\{\d\}/)[0]).filter(k => k.length > 6);
          await page.selectOption(pick, code); await page.waitForSelector(`main h1:has-text("${said[title].split('{')[0].trim()}")`);
          const text = await page.locator('main').innerText(), left = english.filter(k => text.includes(k));
          const oneLine = await page.evaluate(() => { const [a, b] = ['header select', 'header button'].map(q => document.querySelector(q).getBoundingClientRect()); return Math.abs(a.top + a.height / 2 - b.top - b.height / 2) < 4; });
          if (!oneLine) throw new Error(`FAILED: the menu button fell to a second line in ${code}`);
          if (left.length || !await fits(page) || await page.getAttribute('html', 'lang') !== all[code].tag) throw new Error(`FAILED: ${name} in ${code}: ${left.join(', ') || 'too wide or wrong lang'}`);
          await shot(page, `lang-${name}-${code}`);
        }
        assert(true, `${name} works in all ${Object.keys(all).length} languages on a 320-pixel phone`);
      };
      await each('consent', 'Before you start');
      const said = require('../../web/src/words/kor.json'); await page.check(`text=${said['I am 18 or older.']}`); await page.check(`text=${said['I agree to take part.']}`); await page.click(`button:text-is("${said.Start}")`);
      await page.waitForSelector(`h1:text-is("${said['Dashboard']}")`); await each('dashboard', 'Dashboard');
      await page.click(`button:has-text("${said['Describe a picture']}")`); await page.click(`button:text-is("${said['Turn on']}")`); await page.waitForSelector(`text=${said['Hold and speak']}`);
      await each('speaking', 'Describe the glowing picture in {0}');
    };
    // What a bad signal, a shared phone or a server fault does. Nobody's recording may be lost by any of it.
    const rough = async () => {
      const ctx = await person(), pose = r => r.fulfill({status: 200, contentType: 'text/html', body: '<h1>Sign in to the Wi-Fi</h1>'});
      let page = await open(ctx, links.rough);
      await ctx.route('**/api/agree', pose); await agree(page); await page.waitForSelector('text=No connection'); assert(true, 'a Wi-Fi sign-in page isn\'t taken for our server');
      await ctx.unroute('**/api/agree'); await page.route('**/api/state*', r => r.abort()); await page.click('button:text-is("Start")');
      await page.waitForSelector('text=No connection'); await page.waitForSelector('button:text-is("Start"):not([disabled])'); await page.unroute('**/api/state*');
      await page.click('button:text-is("Start")'); await page.waitForSelector('button:text-is("Turn on")'); assert(true, 'losing signal right after agreeing doesn\'t freeze the page');

      await page.evaluate(() => { const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); window.given = []; window.stall = 700;
        navigator.mediaDevices.getUserMedia = async x => { await new Promise(r => setTimeout(r, window.stall)); const s = await real(x); window.given.push(s); return s; }; });
      await page.click('button:text-is("Turn on")'); await page.click('[aria-label="Open the menu"]'); await page.click('dialog button:text-is("Account")'); await page.waitForSelector('h2:text-is("My choices")'); await page.waitForTimeout(1000);
      assert(await page.evaluate(() => window.given.length === 1 && window.given[0].getTracks().every(t => t.readyState === 'ended')), 'a microphone allowed after they left stays off');
      await page.check('[name=demo] >> nth=1'); await page.locator('section:has(h2:text-is("My choices")) button').click(); await page.waitForSelector('text=Saved');
      await page.goBack(); await page.waitForSelector('button:text-is("Turn on")'); await page.click('[aria-label="Open the menu"]'); await page.click('dialog button:text-is("Account")'); assert(await page.isChecked('[name=demo] >> nth=1') && await page.isChecked('[name=research] >> nth=0'), 'a sharing choice can be changed later, and is remembered');
      await page.goBack(); await page.evaluate(() => { window.stall = 0; }); await page.click('button:text-is("Turn on")');

      const key = page.locator('button.key-main'); await key.dispatchEvent('click'); await page.waitForTimeout(1200); await page.click('[aria-label="Open the menu"]'); await page.waitForTimeout(400);
      assert(await page.locator('button[aria-pressed=true]').count() === 0, 'a screen reader\'s press starts recording, and opening the menu stops it'); await page.keyboard.press('Escape');
      await key.focus(); await page.keyboard.press('Space'); await page.waitForTimeout(5700); assert(await page.locator('button[aria-pressed=true]').count() === 1, 'letting go of the space bar doesn\'t stop a recording'); await page.keyboard.press('Space');
      await page.waitForSelector('text=Listen, then send it'); await page.waitForTimeout(300); await page.close(); page = await open(ctx, links.rough);
      await page.waitForSelector('text=Listen, then send it'); await page.click('button:has-text("Play my recording")'); await page.waitForSelector('text=/Stop|Play again/'); assert(true, 'a recording not yet sent is still there after closing the page, and plays');

      const other = await open(ctx, links.other); await other.waitForSelector('text=Before you start'); await agree(other); await other.waitForSelector('button:text-is("Turn on")'); await other.waitForTimeout(300); await other.close();
      const busy = r => r.fulfill({status: 429, json: {detail: 'The server is busy. Your recording is safe and will be sent again.'}});      // twice: the app tries first as it opens, then the page itself
      let clip = 0; const answers = [r => r.fulfill({status: 403, json: {detail: 'Something went wrong. Please try again.'}}), busy, busy, r => r.fulfill({status: 502, body: 'bad gateway'}), r => r.continue()];
      await page.route('**/api/clip/*', r => answers[Math.min(clip++, 4)](r));
      await page.click('button:text-is("Send")'); await page.waitForSelector('[role=alert]:has-text("Something went wrong")'); assert(await page.locator('text=Listen, then send it').count() === 1, 'a refusal keeps the recording');
      await page.reload(); await page.waitForSelector('text=The server is busy'); await page.waitForSelector('text=Our server has a problem'); assert(true, 'a busy or broken server says so, and keeps the recording');
      await page.waitForSelector('button:text-is("Turn on")', {timeout: 20000}); assert(clip === 5, 'and another person\'s link on the same phone didn\'t delete it');

      await page.route('**/api/clip/*', r => r.fulfill({json: {ok: true, counted: false}})); await page.click('button:text-is("Turn on")'); await page.waitForSelector('text=1 sent');
      await (await hold(page, 5700))(); await page.waitForSelector('text=Listen, then send it'); await page.dblclick('button:text-is("Send")'); await page.waitForSelector('text=That one came too late to count.'); assert(true, 'someone whose clip came too late is told');
    };
    const closed = async () => {
      const page = await open(await person(), links.closed), sound = '**/api/sound/*';
      await page.route(sound, r => r.fulfill({status: 403, json: {detail: 'That recording isn\'t available any more.'}})); await agree(page); await page.click('main li button');
      await page.waitForSelector('text=That one came too late to count.'); await page.unroute(sound); await page.waitForSelector('button:has-text("Play")'); assert(true, 'a listener whose round closed moves on by itself');
      let asked = 0; page.on('request', r => { asked += /api\/state/.test(r.url()); }); await page.waitForTimeout(2500); assert(asked <= 1, 'a page with work on it leaves the server alone');
    };
    const stranger = async () => {
      const page = await open(await person(), 'not-a-real-link');
      await page.waitForSelector('text=This link isn\'t valid'); assert(true, 'a made-up link opens nothing');
    };
    await Promise.all([speaker(), listener(), both(), hausa(), languages(), rough(), closed(), stranger()]);
    console.log('PASS');
  } catch (e) { console.error(e.message); process.exitCode = 1; }
  finally { if (browser) await browser.close(); server.kill(); }
})();
