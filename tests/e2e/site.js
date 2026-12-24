// Every public page on small and large screens: layout, links, menu, keyboard, accessibility, and a whole practice round.
// Build web/ first. Run: node tests/e2e/site.js [folder for screenshots]      BASE=https://… checks a live address instead.
const {chromium} = require('playwright'), {spawn} = require('child_process'), path = require('path'), fs = require('fs');
const PORT = 8125, LIVE = process.env.BASE, BASE = LIVE || `http://localhost:${PORT}`, shots = process.argv[2];
const axe = fs.readFileSync(require.resolve('../../web/node_modules/axe-core/axe.min.js'), 'utf8');
const PAGES = ['/', '/how', '/play', '/ai', '/cheat', '/run', '/results', '/limits', '/privacy'];
const LANGUAGES = require('../../web/src/languages.json'), TAGS = Object.values(LANGUAGES).map(l => l.tag);
const assert = (ok, why) => { if (!ok) throw new Error('FAILED: ' + why); console.log('ok  ', why); };
(async () => {
  const py = process.env.PYTHON || path.join(__dirname, '../../.venv/bin/python');
  const server = LIVE ? null : spawn(py, [path.join(__dirname, 'serve_app.py'), PORT], {stdio: ['ignore', 'pipe', 'inherit']});
  let browser;
  try {
    if (server) await new Promise((r, j) => { server.on('exit', c => j(new Error('server exited ' + c))); server.stdout.once('data', r); });
    for (let i = 0; !LIVE; i++) { try { await fetch(BASE + '/healthz'); break; } catch (e) { if (i > 50) throw e; await new Promise(r => setTimeout(r, 100)); } }
    browser = await chromium.launch({args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']});
    const visit = async (options = {}) => {
      const ctx = await browser.newContext({permissions: ['microphone'], ...options}), page = await ctx.newPage(); page.setDefaultTimeout(15000);
      page.away = [];
      page.on('request', r => { const u = new URL(r.url()); if (/^http/.test(u.protocol) && (u.origin !== new URL(BASE).origin || r.method() !== 'GET')) page.away.push(r.method() + ' ' + r.url()); });
      // The browser itself says this when a page that fades leads to one that doesn't, such as the app
      page.on('pageerror', e => { if (/ViewTransition opt-in disabled/.test(e.message)) return; console.log('page error:', e.message); process.exitCode = 1; });
      page.on('console', m => { if (m.type() === 'error' && !/404/.test(m.text())) { console.log(page.url(), m.text()); process.exitCode = 1; } });
      return page;
    };
    const slow = async (page, by) => (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', {rate: by});
    const shot = async (page, name, fullPage = true) => { if (shots) await page.screenshot({path: path.join(shots, name + '.png'), fullPage}); };

    const layout = async (width, height, PAGES, what) => {
      const page = await visit({viewport: {width, height}}), titles = new Set(), links = new Set();
      for (const p of PAGES) {
        const r = await page.goto(BASE + p); if (r.status() !== 200) throw new Error(`${p} answered ${r.status()}`);
        const seen = await page.evaluate(() => ({wide: document.documentElement.scrollWidth - innerWidth, h1: document.querySelectorAll('h1').length, title: document.title, about: document.querySelector('meta[name=description]').content.length,
          links: [...document.querySelectorAll('a[href]')].map(a => a.href), broken: [...document.images].filter(i => i.loading !== 'lazy' && !i.naturalWidth).length,
          marks: /<!--[\w-]+-->/.test(document.documentElement.innerHTML), small: [...document.querySelectorAll('button, .key, .top nav a')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 44).length}));
        if (seen.wide > 0 || seen.h1 !== 1 || !seen.about || seen.broken || seen.marks || seen.small) throw new Error(`${p} at ${width}: ${JSON.stringify({...seen, links: 0})}`);
        titles.add(seen.title); seen.links.forEach(l => links.add(l.split('#')[0]));
        if (width === 360 || width === 1360) {
          await page.waitForTimeout(500);      // let the opening animation end, or half-faded text reads as low contrast
          const bad = (await page.evaluate(axe + ';axe.run({runOnly:["wcag2a","wcag2aa","wcag21aa","best-practice"]})')).violations;
          if (bad.length) throw new Error(`${p} at ${width}: ` + bad.map(v => `${v.id} ${v.nodes.map(n => n.target).join(' ')}`).join(' | '));
          // text drawn over other text, which scrolling checks can't see
          const over = await page.evaluate(() => { const b = [...document.querySelectorAll('main > section, main > section li, main > section h2')].filter(e => e.offsetHeight); return b.filter(e => e.tagName !== 'SECTION' && e.scrollWidth > e.clientWidth + 2).concat(b.filter(e => e.tagName === 'SECTION' && [...e.querySelectorAll('li, p, h2')].some(x => x.offsetHeight && !x.closest('details:not([open])') && x.getBoundingClientRect().bottom > e.getBoundingClientRect().bottom + 2))).map(e => e.textContent.trim().slice(0, 40)); });
          if (over.length) throw new Error(`FAILED: text spills out on ${p} at ${width}: ${over.slice(0, 3)}`);
          await shot(page, `${p.slice(1).replace('/', '-') || 'home'}-${width}`);
        }
      }
      assert(titles.size === PAGES.length, `all ${PAGES.length} ${what} fit ${width} x ${height}, with their own titles` + ([360, 1360].includes(width) ? ' and no accessibility faults' : ''));
      return links;
    };
    const menu = async () => {
      const page = await visit({viewport: {width: 390, height: 800}});
      await page.goto(BASE); await page.focus('.top .burger'); await page.keyboard.press('Enter');
      await page.waitForSelector('#menu[open]'); await page.waitForTimeout(400); await shot(page, 'menu-390', false);
      assert(await page.locator('#menu nav a').count() === PAGES.length + 2 && await page.getAttribute('.top .burger', 'aria-expanded') === 'true', 'the menu opens from the keyboard and lists every page');
      for (let i = 0; i < 12; i++) { await page.keyboard.press('Tab'); if (!await page.evaluate(() => !document.activeElement || document.activeElement === document.body || !!document.activeElement.closest('#menu'))) throw new Error('focus left the open menu'); }
      await page.keyboard.press('Escape');
      assert(!await page.locator('#menu[open]').count() && await page.evaluate(() => document.activeElement.classList.contains('burger')), 'Escape closes it and focus goes back');
      for (const p of PAGES) {
        await page.click('.top .burger'); await page.click(`#menu a[href="${p}"]`); await page.waitForURL(BASE + p); await page.waitForLoadState();
        if (await page.getAttribute(`#menu a[href="${p}"]`, 'aria-current') !== 'page') throw new Error(p + ' isn\'t marked as current');
      }
      assert(true, 'every page opens from the menu');
      await page.goto(BASE + '/cheat'); await page.focus('[role=tab] >> nth=0'); await page.keyboard.press('ArrowDown');
      assert(await page.locator('[role=tabpanel]:visible').count() === 1 && /wrong language/.test(await page.locator('[role=tabpanel]:visible').textContent()), 'attacks can be chosen with the arrow keys');
      await page.goto(BASE + '/run'); await page.focus('.board [role=radio] >> nth=0'); const before = await page.textContent('.picked');
      await page.keyboard.press('ArrowRight'); const after = await page.textContent('.picked');
      assert(before !== after && /Clip 2/.test(after) && await page.locator('.board [aria-checked=true]').count() === 1, 'clips in a run can be read with the arrow keys');
      for (const size of [{width: 320, height: 568}, {width: 390, height: 800}]) {      // the board is taller than a small phone
        await page.setViewportSize(size); await page.click('.board [role=radio] >> nth=0'); await page.click('.board [role=radio] >> nth=-1');
        await page.waitForTimeout(600);       // the page scrolls smoothly
        const [said, tapped] = [await page.locator('.picked').boundingBox(), await page.locator('.board [role=radio] >> nth=-1').boundingBox()];
        assert(said.y >= 0 && said.y + said.height <= tapped.y && tapped.y + tapped.height <= size.height + 1, `tapping the last clip shows what happened to it on a ${size.width} x ${size.height} phone`);
      }
    };
    const play = async () => {
      const page = await visit({viewport: {width: 360, height: 740}});
      // Playwright scrolls the page about if it taps a key that's still sliding in. A person's finger doesn't, so wait for the step to arrive
      const tap = async what => { await page.waitForSelector(what); await page.waitForFunction(() => document.getAnimations().every(a => a.playState !== 'running' || a.effect.getComputedTiming().iterations === Infinity)); await page.click(what); };
      await slow(page, 4); await page.goto(BASE + '/play'); await tap('text=Turn on the microphone'); await page.waitForSelector('text=Hold and speak');
      const target = (await page.getAttribute('.recorder .glow', 'src'));
      await tap('.rec'); await page.waitForSelector('text=Let go to finish'); await page.evaluate(() => document.querySelector('.top .burger').click()); await page.waitForTimeout(600); await page.keyboard.press('Escape');
      await page.waitForSelector('text=Pass the phone'); assert(true, 'opening the menu stops a recording'); await tap('text=I\'m ready'); await page.reload(); await tap('text=Turn on the microphone'); await page.waitForSelector('text=Hold and speak');
      const b = page.locator('.rec'); await b.scrollIntoViewIfNeeded(); const at = async () => { const {x, y, width, height} = await b.boundingBox(); await page.mouse.move(x + width / 2, y + height / 2); };
      await page.waitForTimeout(500); const y1 = (await b.boundingBox()).y; await at(); await page.mouse.down(); await page.waitForTimeout(700); await page.mouse.up(); await page.waitForSelector('text=Too short'); const moved = Math.abs((await b.boundingBox()).y - y1); assert(moved < 5, 'the button stays under the finger when a press is too short');
      await at(); await page.mouse.down(); await page.waitForTimeout(2600); await shot(page, 'play-recording', false); await page.mouse.up();
      await tap('text=I\'m ready'); await tap('.choose button >> nth=0');
      const seen = await page.evaluate(() => { const top = document.querySelector('.choose').getBoundingClientRect().top, end = document.querySelector('.hear').getBoundingClientRect().bottom; return top >= 0 && end <= innerHeight; }); assert(seen, 'all six pictures and the play key fit on a small phone together');
      assert(/Play the recording/.test(await page.textContent('.oops')), 'the listener has to play it first');
      assert(!/describe/i.test(await page.locator('.recorder').innerHTML()), 'nothing tells the listener which picture it was');
      await tap('.hear'); await page.waitForSelector('text=/Stop|Play again/'); await shot(page, 'play-listen', false);
      await tap(`.choose button:has(img[src="${target}"])`); await page.waitForSelector('text=That\'s the one'); await page.waitForTimeout(400); assert((await page.locator('.recorder h2').boundingBox()).y >= 0, 'the answer shows from its top'); await shot(page, 'play-result', false);
      assert(/1 of 1/.test(await page.textContent('.recorder')), 'a whole practice round works, and is counted');
      await tap('text=Next round'); await tap('text=No microphone'); await tap('text=I\'m ready'); await tap('text=I can\'t tell'); await page.waitForSelector('text=1 of 2');
      assert(page.away.length === 0, 'the voice never left the page: ' + page.away);
    };
    const EVERY = TAGS.flatMap(t => [`/${t}`, `/${t}/how`, `/${t}/play`]);
    const tongue = async () => {
      const page = await visit({viewport: {width: 360, height: 740}}), go = async tag => { await page.click('.tongue summary'); await page.click(`.tongue a[lang=${tag}]`); };
      await page.goto(BASE + '/how'); await go('fr'); await page.waitForURL(BASE + '/fr/how'); assert(await page.getAttribute('html', 'lang') === 'fr' && /Comment/.test(await page.textContent('h1')), 'changing the language keeps the page');
      await page.click('.top .burger'); await page.click('#menu a[href="/fr/play"]'); await page.waitForURL(BASE + '/fr/play'); assert(true, 'the menu stays in that language');
      await go('en'); await page.waitForURL(BASE + '/play'); await page.goto(BASE + '/cheat'); await go('yo'); await page.waitForURL(BASE + '/yo'); assert(true, 'a page that is only in English leads to that language\'s home page');
      await page.click('.tongue summary'); await shot(page, 'tongue-360', false); await page.keyboard.press('Escape'); assert(await page.locator('.tongue[open]').count() === 0, 'Escape closes the languages');
    };
    /** A practice round in each language, without a microphone, looking for English that was left behind. */
    const abroad = async () => {
      const page = await visit({viewport: {width: 320, height: 568}});
      for (const [code, {tag}] of Object.entries(LANGUAGES)) {
        const site = require(`../../web/src/site/words/${code}.json`), said = {...site, ...require(`../../web/src/words/${code}.json`)}, english = Object.keys(said).filter(k => k.length > 6 && !k.includes('{'));
        const clean = async () => { const text = await page.locator('.recorder').innerHTML(), left = english.filter(k => text.includes(k)); if (left.length || await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error(`FAILED: practice in ${tag}: ${left}`); };
        const tap = async s => { await page.click(`.recorder button:has-text("${s}")`); await clean(); };
        await page.goto(`${BASE}/${tag}/play`); await clean(); await tap(said['No microphone?']); await tap(said['I\'m ready']); await tap(said['I can\'t tell']);
        if (!(await page.textContent('.recorder')).includes(said['{0} of {1}'].replace('{0}', 0).replace('{1}', 1))) throw new Error('FAILED: no score in ' + tag);
        await tap(said['Next round']);
      }
      assert(true, `a practice round is all in one language in each of the ${TAGS.length}`);
    };
    const doors = async links => {
      const page = await visit();
      await page.goto(BASE + '/#' + 'x'.repeat(24)); await page.waitForURL(/\/app#x+$/); assert(true, 'an old personal link still reaches the app');
      assert((await page.goto(BASE + '/nothing-here')).status() === 404 && /Page not found/.test(await page.textContent('h1')), 'a wrong address says so');
      const plain = await visit({javaScriptEnabled: false}); await plain.goto(BASE + '/cheat');
      assert(await plain.locator('[role=tabpanel]:visible').count() === await plain.locator('[role=tabpanel]').count() && await plain.locator('[role=tabpanel]').count() > 7, 'the pages can be read without JavaScript');
      const mine = [...links].filter(l => l.startsWith(BASE)), out = [...links].filter(l => !l.startsWith(BASE));
      for (const l of mine) if ((await fetch(l)).status !== 200) throw new Error('dead link ' + l);
      assert(out.length >= 4, `${mine.length} links inside the site work. Outside links: ${out.join(' ')}`);
    };
    const own = (w, h) => layout(w, h, PAGES, 'pages');
    const [links] = await Promise.all([own(360, 740), own(320, 568), own(768, 1024), own(1360, 850), menu(), play()]);
    await Promise.all([layout(320, 568, EVERY, 'translated pages'), layout(360, 740, EVERY, 'translated pages'), layout(1360, 850, EVERY, 'translated pages'), tongue(), abroad()]);
    await doors(links);
    console.log('PASS');
  } catch (e) { console.error(e.message); process.exitCode = 1; }
  finally { if (browser) await browser.close(); if (server) server.kill(); }
})();
