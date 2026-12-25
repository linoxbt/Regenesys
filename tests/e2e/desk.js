// An AI team asks to join, the owner lets it in, it downloads lessons and starts a test. Then a speaker saves an address for pay.
// Everyone is simulated. Usage: node tests/e2e/desk.js [folder for screenshots]
const { chromium } = require('playwright'), { spawn, execFileSync } = require('child_process'), path = require('path'), fs = require('fs'), os = require('os')
const ROOT = path.resolve(__dirname, '../..'), PORT = 8171, B = `http://localhost:${PORT}`, shots = process.argv[2], KEY = 'k'.repeat(32)
const ALICE = '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY'
const must = (ok, what) => { if (!ok) throw new Error(what) }
;(async () => {
  const py = process.env.PYTHON || ROOT + '/.venv/bin/python'
  const server = spawn(py, [path.join(__dirname, 'serve_desk.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] })
  let b
  try {
    for (let i = 0; i < 300; i++) { try { await fetch(B + '/healthz'); break } catch { await new Promise(r => setTimeout(r, 100)) } }
    b = await chromium.launch()
    const wrong = [], sizes = [[1905, 962, 'wide'], [1280, 720, 'laptop'], [360, 740, 'phone']]
    const mk = async (o = {}) => { const c = await b.newContext({ viewport: { width: 1905, height: 962 }, acceptDownloads: true, ...o }), p = await c.newPage(); p.setDefaultTimeout(10000); p.on('pageerror', e => wrong.push(e.message)); return p }
    const see = async (p, name) => {
      for (const [width, height, size] of sizes) {
        await p.setViewportSize({ width, height }); await p.waitForTimeout(250)
        must(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${name} is wider than a ${size} screen`)
        const small = await p.evaluate(() => [...document.querySelectorAll('main button, main a, main input:not([type=checkbox]):not([type=radio]), main summary')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height < 43.5 }).map(e => e.textContent || e.tagName))
        must(!small.length, `${name}: too small to press on a ${size} screen: ${small}`)
        if (shots) await p.screenshot({ path: `${shots}/${name}-${size}.png`, fullPage: true })
      }
      await p.setViewportSize({ width: 1905, height: 962 })
    }

    const team = await mk()
    await team.goto(B + '/team')
    await team.waitForSelector('text=Teach your AI a language'); await see(team, 'team-ask')
    await team.fill('input[maxlength="60"]', 'Simulated team B'); await team.fill('textarea', 'A speech model for Yoruba. This is a simulated request.')
    await team.fill('input[type=url]', 'https://lab.example/yoruba'); await team.check('label:text-is("Yoruba")'); await team.check('text=We promise')
    await team.click('button:text-is("Ask to join")'); await team.waitForSelector('text=We\'re reading your request'); await see(team, 'team-waiting')

    const owner = await mk()
    await owner.goto(B + '/owner'); await see(owner, 'owner-door')
    await owner.fill('input[type=password]', 'not the key'); await owner.click('button:text-is("Open")')
    await owner.waitForSelector('text=That key doesn\'t open this page')
    await owner.fill('input[type=password]', KEY); await owner.click('button:text-is("Open")')
    await owner.waitForSelector('text=2 things need your answer')
    must(!owner.url().includes(KEY) && !(await owner.evaluate(() => JSON.stringify(localStorage))).includes('kkk'), 'the owner\'s key was left behind')
    await owner.click('section:has-text("Waiting for you") button:text-is("Hear it")'); await owner.waitForSelector('button:text-is("Play"):enabled')
    await see(owner, 'owner')
    await owner.click('button:text-is("Let them in")'); await owner.waitForSelector('text=1 thing needs your answer')
    await owner.click('button:text-is("Delete it")'); await owner.waitForSelector('text=1 thing needs your answer')      // one press deletes nothing
    await owner.click('button:text-is("Delete for good")'); await owner.waitForSelector('text=Nothing needs you right now')
    must(await owner.locator('section:has-text("Known-answer clips") button:text-is("Stop using it")').count() === 3, 'three known answers')
    await owner.locator('button:text-is("Stop using it")').first().click(); await owner.click('button:text-is("Yes, stop using it")')
    await owner.waitForFunction(() => [...document.querySelectorAll('button')].filter(x => x.textContent === 'Stop using it').length === 2)
    await owner.check('label:text-is("Yoruba")'); must(await owner.locator('button:text-is("Make a link")').isDisabled(), 'nobody has recorded the consent words')
    await owner.check('text=I\'ll read them the consent words'); await owner.click('button:text-is("Make a link")')
    const link = await owner.locator('p:has-text("/app#")').textContent()

    await owner.waitForSelector('h2:text-is("Subnet 2 on a private chain")'); await owner.waitForSelector('text=2 recordings judged, 100% burned'); await owner.waitForSelector('text=3 of 4')
    await owner.click('button:text-is("Invite someone else")'); await owner.check('text=Put them on the test subnet')
    if (!await owner.locator('label:text-is("Yoruba") input').isChecked()) await owner.check('label:text-is("Yoruba")')
    await owner.check('text=I\'ll read them the consent words'); const asked = owner.waitForRequest(r => r.url().endsWith('/api/owner/invite')); await owner.click('button:text-is("Make a link")')
    must((await asked).postDataJSON().subnet === true, 'the invitation is for the subnet'); await owner.waitForSelector('p:has-text("/app#")'); await see(owner, 'owner-subnet')

    await team.reload(); await team.waitForSelector('text=54 lessons waiting for you'); await see(team, 'team')
    const [file] = await Promise.all([team.waitForEvent('download', { timeout: 30000 }), team.click('button:has-text("Download 50 lessons")')])
    const zip = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'lessons-')), 'a.zip'); await file.saveAs(zip)
    const inside = execFileSync(py, ['-I', '-c', 'import sys,zipfile,json;z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None;n=z.namelist();f=[x for x in n if x.endswith(".flac")];assert all(z.read(x)[:4]==b"fLaC" for x in f);assert all(json.loads(z.read(x[:-5]+".json"))["id"]==x[:-5] for x in f);print(len(f),len(n))', zip]).toString().trim()
    must(inside === '50 100', 'the zip holds ' + inside)
    await team.waitForSelector('text=4 lessons waiting for you')
    await Promise.all([team.waitForEvent('download'), team.click('button:has-text("Download 4 lessons")')]); await team.waitForSelector('text=You have every lesson so far')
    await team.click('summary:has-text("Download again")')
    await Promise.all([team.waitForEvent('download', { timeout: 30000 }), team.click('button:text-is("51 to 54")')])
    await team.click('button:text-is("Start a test")'); await team.click('button:text-is("Start the 24 hours")'); await team.waitForSelector('text=Your test is running'); await see(team, 'team-test')
    const [py_] = await Promise.all([team.waitForEvent('download'), team.click('a:text-is("Download the example")')]); must(py_.suggestedFilename() === 'ai_learner.py', 'the example')

    const me = await mk()
    await me.goto(link); await me.check('text=I am 18 or older.'); await me.check('text=I agree to take part.'); await me.click('button:text-is("Start")')
    await me.waitForSelector('text=Nothing for you right now').catch(() => {})
    await me.click('[aria-label="Open the menu"]'); await me.click('dialog button:text-is("Dashboard")'); await me.waitForSelector('text=No pay yet'); await see(me, 'dashboard-new')
    await me.click('text=Where pay will go'); await me.waitForSelector('h1:text-is("Account")'); const pay = me.locator('section:has(h2:text-is("Where pay will go"))')
    let sent = 0; me.on('request', r => { if (r.url().endsWith('/api/wallet')) sent++ })
    await me.fill('input.field', 'abandon ability able about above absent'); await pay.locator('button:text-is("Save")').click()
    await me.waitForSelector('text=Those look like secret words'); must(!sent && await me.inputValue('input.field') === '', 'secret words must never leave the phone')
    await me.fill('input.field', ALICE.slice(0, -1) + 'Z'); await pay.locator('button:text-is("Save")').click(); await me.waitForSelector('text=That isn\'t a Bittensor address')
    await see(me, 'account')
    await me.fill('input.field', ALICE); await pay.locator('button:text-is("Save")').click(); await me.waitForSelector('text=' + ALICE); await see(me, 'account-saved')
    await me.click('button:text-is("Remove this address")'); await me.waitForSelector('input.field')
    must(!wrong.length, 'page errors: ' + wrong)
    console.log('PASS')
  } catch (e) { console.log('FAIL', e.message.slice(0, 700)); process.exitCode = 1 } finally { await b?.close(); server.kill() }
})()
