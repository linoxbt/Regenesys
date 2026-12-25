// Real phone-sized browsers for scripts/local_round.py --phones. SIMULATED: nobody here is a person.
// It reads orders as lines of JSON and says what happened the same way. Everything goes through the app's own buttons:
// the only stand-ins are the microphone, which plays a synthetic sound, and the ears, which decode what the phone received.
const {chromium, devices} = require('playwright'), path = require('path');
const said = require('../../web/src/words/hau.json');
const tell = x => process.stdout.write(JSON.stringify(x) + '\n');
const LANGUAGES = {ego: 'Eggon', hau: 'Hausa'};

/** Runs inside the page before the app does. The microphone is silent until speak() gives it something to say. */
function microphone() {
  let ctx, out, now;
  if (!navigator.mediaDevices) return;      // a blank page, before the app's address is loaded
  navigator.mediaDevices.getUserMedia = async () => { ctx = new AudioContext(); out = ctx.createMediaStreamDestination(); await ctx.resume(); return out.stream; };
  window.speak = async sound => {
    now?.stop();
    now = ctx.createBufferSource();
    now.buffer = await ctx.decodeAudioData(Uint8Array.from(atob(sound), c => c.charCodeAt(0)).buffer);
    now.loop = true; now.connect(out); now.start();
  };
}

class Phone {
  constructor(browser, set, me) { Object.assign(this, {browser, set, me, t: me.screens === 'hau' ? s => said[s] : s => s, sounds: [], done: 0}); }
  key(text) { return this.page.locator(`button:has-text("${this.t(text)}")`).first(); }
  ask(what, body) { return fetch(this.set.voice + what, {method: 'POST', body: JSON.stringify(body)}).then(r => r.json()); }
  shot(name) { return this.set.shots && this.page.waitForTimeout(400).then(() => this.page.screenshot({path: path.join(this.set.shots, `${this.me.name.replace(' ', '-')}-${name}.png`), fullPage: true})); }
  pictures() { return this.page.locator('main img').evaluateAll(all => all.map(i => decodeURIComponent(i.src.split(',').slice(1).join(',')))); }
  title(text) { return this.page.waitForSelector(`main h1:has-text("${this.t(text).split('{')[0].trim()}")`, {timeout: 170000}); }

  async open() {
    this.page = await this.ctx.newPage(); this.page.setDefaultTimeout(20000);
    this.page.on('pageerror', e => tell({name: this.me.name, error: 'the page broke: ' + e.message}));
    if (this.me.role === 'listener') this.page.on('response', r => { if (/\/api\/sound\//.test(r.url()) && r.ok()) this.sounds.push(r.body()); });
    await this.page.goto(`${this.set.base}/app#${this.me.token}`);
  }
  async start() {
    const {deviceScaleFactor, ...phone} = devices['Galaxy S9+'];
    this.ctx = await this.browser.newContext({...phone, viewport: {width: 360, height: 740}, deviceScaleFactor: 2});
    await this.ctx.addInitScript(microphone);
    await this.open();
    if (this.me.screens === 'hau') await this.page.selectOption('header select', 'hau');
    await this.title('Before you start');
    const words = await this.page.textContent('main');
    if (!words.includes(this.t('Pay on this test network is in test tokens. They have no cash value.')) || !words.includes(this.t('Your results and pay go on a public record under a code, not your name. Anyone can see they belong to one person. That record, with fingerprints of recordings, stays even if you delete everything.')))
      throw new Error('nobody was told that results are published, or that test tokens are worth nothing');
    await this.shot('1-consent');
    await this.page.check(`text=${this.t('I am 18 or older.')}`); await this.page.check(`text=${this.t('I agree to take part.')}`);
    await this.page.click(`button:text-is("${this.t('Start')}")`);
    while (this.done < this.me.limit) {
      await (this.me.role === 'speaker' ? this.speak() : this.listen());
      tell({name: this.me.name, done: ++this.done});
    }
  }
  async microphone() { await this.page.click(`button:text-is("${this.t('Turn on')}")`, {timeout: 170000}); }

  async speak() {
    const record = this.key('Hold and speak'), on = this.page.locator(`button:text-is("${this.t('Turn on')}")`);
    await record.or(on).first().waitFor({timeout: 170000});
    if (await on.count()) await this.microphone();
    await record.waitFor();
    const title = await this.page.textContent('main h1'), language = Object.keys(LANGUAGES).find(k => title.includes(LANGUAGES[k]));
    const mine = await this.page.locator('main img').evaluateAll(all => all.findIndex(i => i.closest('.glow')));
    await this.page.evaluate(s => window.speak(s), await this.ask('/say', {picture: (await this.pictures())[mine], language}));
    await record.click(); await this.page.waitForTimeout(6000);
    if (!this.done) await this.shot('2-speaking');
    await this.page.click('button[aria-pressed=true]'); await this.title('Listen, then send it');
    if (!this.done) await this.shot('3-review');
    const send = this.page.locator(`button:text-is("${this.t('Send')}")`);
    if (this.me.drops && !this.done) {
      await this.ctx.setOffline(true); await send.click(); await this.title('Saved on this phone'); await this.page.close();
      await this.ctx.setOffline(false); await this.open();
      await this.page.locator(`button:text-is("${this.t('Turn on')}")`).or(this.page.locator(`text=${this.t('Nothing for you right now')}`)).first().waitFor();
      tell({name: this.me.name, survived: true});
    } else { await send.click(); await send.waitFor({state: 'detached'}); }
  }

  async listen() {
    await this.title('Choose a recording'); await this.page.click('main li button'); await this.title('Which picture?');
    for (let i = 0; !this.sounds.length; i++) { if (i > 100) throw new Error('no sound came'); await this.page.waitForTimeout(100); }
    const sound = (await this.sounds.shift()).toString('base64'), heard = await this.ask('/hear', {sound, pictures: await this.pictures()});
    if (!this.done) await this.shot('2-listening');
    await this.page.click(`.deck button:has-text("${this.t('Play')}")`); await this.page.waitForSelector(`text=/${this.t('Stop')}|${this.t('Play again')}/`);
    await (heard.pick === null ? this.page.click(`button:text-is("${this.t('I can\'t tell')}")`) : this.page.click(`main img >> nth=${heard.pick}`));
    const no = this.page.locator(`button:text-is("${this.t('No')}")`); await no.waitFor();
    const right = heard.language && (await this.page.textContent('main h1')).includes(LANGUAGES[heard.language]);
    if (!this.done) await this.shot('3-language');
    await (right ? this.page.click(`button:text-is("${this.t('Yes')}")`) : no.click()); await no.waitFor({state: 'detached'});
  }

  /** The tokens on the screen, read again and again because the chain keeps paying. */
  async earned() {
    const [before, after] = this.t('Earned so far: {0} test tokens. They have no cash value.').split('{0}');
    for (let i = 0; i < 15; i++) {
      await this.page.reload(); await this.page.waitForSelector(`text=${before.trim()}`);
      tell({name: this.me.name, earned: parseFloat((await this.page.textContent(`p:has-text("${before.trim()}")`)).split(before)[1].split(after)[0])});
      if (i === 3) await this.shot('4-earned');
      await this.page.waitForTimeout(1500);
    }
  }
  async leave() {
    await this.page.click(`[aria-label="${this.t('Open the menu')}"]`); await this.page.click(`dialog button:text-is("${this.t('Delete everything I gave')}")`);
    await this.page.waitForSelector(`text=${this.t('What\'s already on the public record stays.')}`); await this.shot('4-delete');
    await this.page.click(`button:text-is("${this.t('Yes, delete it')}")`); await this.title('Deleted'); tell({name: this.me.name, left: true});
  }
}

(async () => {
  let phones, browser;
  for await (const line of require('readline').createInterface({input: process.stdin})) {
    const order = JSON.parse(line);
    if (order.people) {
      browser = await chromium.launch({args: ['--autoplay-policy=no-user-gesture-required']});
      phones = Object.fromEntries(order.people.map(me => [me.name, new Phone(browser, order, me)]));
    } else phones[order.name][order.do]().catch(async e => {
      if (order.do === 'start' && phones[order.name].page?.isClosed()) return;
      const seen = await phones[order.name].page?.textContent('main').catch(() => '');
      tell({name: order.name, error: `${order.do}: ${e.message.slice(0, 300)} | on screen: ${(seen || '').slice(0, 200)}`});
    });
  }
  await browser?.close(); process.exit(0);
})();
