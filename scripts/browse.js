#!/usr/bin/env node
/* 一位模擬使用者一個瀏覽器。他做不到的事由這裡擋下，不靠他自律。
   One browser per simulated user. Limits are enforced here, not role-played.

   node browse.js open U1 http://localhost:3000 --device phone-small --dark
   node browse.js U1 tap 180 420                 # 座標看最近一張截圖 / coordinates from the latest screenshot
   node browse.js U1 type "林" key Tab type "0912345678"
   node browse.js status [U1] [--json]           # 查看還開著的瀏覽器與進度 / inspect live sessions
   node browse.js close U1                       # 關掉瀏覽器並清掉它的暫存檔

   open 的選項 / options
     --device phone-tiny|phone-small|phone|tablet|laptop|desktop   或 --size 寬x高 [--touch]
     --only keyboard     只能按鍵盤，不能點 / no pointer
     --only reader       只有螢幕閱讀器讀得到的文字，沒有截圖 / accessibility text only, no screenshots
     --zoom 2            瀏覽器放大 200%      --dark              深色模式
     --cvd deuteranopia  色覺模擬（protanopia、deuteranopia、tritanopia、achromatopsia）
     --jitter 8          點擊隨機偏幾個像素    --net slow          慢網路
     --patience 25       做幾個動作後就沒耐心了 --tz Asia/Tokyo     時區    --lang ja-JP  語言
     --shots 資料夾       截圖與紀錄放哪，預設 sims/shots/<代號>（同時寫入 actions.log 與結構化 events.jsonl）
     --round 1           第幾輪模擬（寫進 events.jsonl，預設 1）/ simulation round number
     --channel web       渠道或版本標籤（寫進 events.jsonl，預設 default）/ channel or variant tag
     --allow-submit staging.example.com,api.staging.example.com
                         本機以外的網站一律擋下送出（POST 等），只放行這裡列出的網域和它的子網域。
                         連到別的網域時照樣擋。用 POST 讀資料的網站（例如 GraphQL）會因此少掉內容，不算網站壞掉 / submits are blocked except on localhost and the hosts listed here
     --hide '#cookie-bar' 藏起這些元件（CSS 選擇器）。用在沒有「拒絕」鈕的 Cookie 提示：藏起來等於不同意，報告要寫明 / hide elements, e.g. a cookie bar with no "reject"
     --show              開出看得到的視窗，讓真人自己登入 / visible window, so a person can sign in
     --login-from U0     沿用 U0 的登入狀態（cookie 和 localStorage）/ reuse U0's sign-in
   動作 / actions（可以一次串好幾個，最後給一張截圖）
     tap X Y｜tapon 確認訂位（點畫面上寫著這幾個字的東西）｜taptwice X Y 100（隔 100 毫秒連點兩下）
     type 文字｜key Enter、Tab、Shift+Tab、Escape、ArrowDown…｜scroll 400｜back｜reload
     wait 毫秒｜look｜offline on|off｜paste 文字｜accept、dismiss（回答對話框）｜closetab
     pick 臺中市         下拉選單：先點它（或 Tab 過去），會列出選項，再選一個 / choose from a focused dropdown
     ime ㄏㄨˊ 湖        用輸入法打字：組字、按 Enter 選字、送出「湖」

   看不到的：日期欄彈出來的月曆不會出現在截圖裡，用鍵盤填（type）再看欄位的值。下拉選單改用文字列出選項，用 pick 選。
   Mac 上日期欄的 mm/dd/yyyy 跟著電腦的語言走，--lang 改不了，不算網站的問題。
   需要 Node 18 以上和 Chrome／Chromium／Edge，不用裝套件。找不到瀏覽器時設定 CHROME=執行檔路徑。 */
const { spawn } = require('child_process');
const crypto = require('crypto'), fs = require('fs'), net = require('net'), os = require('os'), path = require('path');

const DEVICES = { 'phone-tiny': [320, 568, 1], 'phone-small': [375, 667, 1], phone: [390, 844, 1], tablet: [768, 1024, 1], laptop: [1280, 800, 0], desktop: [1920, 1080, 0] };
const KEYS = { Enter: 13, Tab: 9, Escape: 27, Backspace: 8, Delete: 46, Space: 32, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40, Home: 36, End: 35, PageUp: 33, PageDown: 34 };
const PUNCTUATION = { ';': 186, '=': 187, ',': 188, '-': 189, '.': 190, '/': 191, '`': 192, '[': 219, '\\': 220, ']': 221, "'": 222 };
const MODIFIERS = { Alt: 1, Control: 2, Ctrl: 2, Meta: 4, Cmd: 4, Shift: 8 };
const ARGS = { tap: 2, tapon: 1, taptwice: 3, type: 1, key: 1, scroll: 1, back: 0, reload: 0, wait: 1, look: 0, offline: 1, paste: 1, accept: 0, dismiss: 0, closetab: 0, ime: 2, pick: 1 };
const FLAGS = { device: 1, size: 1, touch: 0, only: 1, zoom: 1, dark: 0, cvd: 1, jitter: 1, net: 1, patience: 1, tz: 1, lang: 1, shots: 1, round: 1, channel: 1, 'allow-submit': 1, hide: 1, show: 0, 'login-from': 1 };
const HOME = path.resolve(os.tmpdir(), 'sims-browse');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const die = msg => { console.error('錯誤：' + msg); process.exit(1); };
const door = id => process.platform === 'win32' ? `\\\\.\\pipe\\sims-browse-${id}` : id + '.sock';
// Unix socket paths can be truncated before the id in deep temporary folders.
// Resolve user paths first, then use only the short socket name in this CLI process.
function socketDirectory() {
  if (process.platform !== 'win32') {
    try { process.chdir(HOME); }
    catch { die('找不到瀏覽器工作目錄，請先用 open 開啟'); }
  }
}
const validId = id => /^[\w-]{1,24}$/.test(id || '');
const isLocal = url => {
  try {
    const u = new URL(url), h = u.hostname;
    return ['file:', 'about:', 'data:', 'blob:'].includes(u.protocol) || h === 'localhost' || h === '[::1]' || /^127\./.test(h) || /\.(localhost|test)$/.test(h);
  } catch { return false; }
};

function findChrome() {
  const list = [process.env.CHROME,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/snap/bin/chromium', '/opt/pw-browsers/chromium',
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'];
  return list.find(p => p && fs.existsSync(p)) || die('找不到 Chrome。設定 CHROME=瀏覽器執行檔的路徑再試一次');
}

function parseOpen(id, argv) {
  const o = { id };
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) { if (o.url) die(`看不懂「${argv[i]}」`); o.url = argv[i]; continue; }
    const k = argv[i].slice(2);
    if (!(k in FLAGS)) die(`沒有 --${k} 這個選項`);
    if (FLAGS[k] && argv[i + 1] === undefined) die(`--${k} 後面要有值`);
    o[k] = FLAGS[k] ? argv[++i] : true;
  }
  if (!o.url) die('open 需要網址或網頁檔案');
  if (!/^(https?|file|data|about):/i.test(o.url)) {
    if (fs.existsSync(o.url)) o.url = require('url').pathToFileURL(path.resolve(o.url)).href;
    else if (/^(localhost|127\.|\[::1\])/.test(o.url)) o.url = 'http://' + o.url;
    else o.url = 'https://' + o.url;
  }
  const dev = DEVICES[o.device || 'laptop'] || die('--device 可以用：' + Object.keys(DEVICES).join('、'));
  const size = o.size ? o.size.split(/[x×]/).map(Number) : dev;
  [o.w, o.h] = size;
  if (!(o.w >= 100 && o.h >= 100)) die('--size 要寫成 寬x高，例如 375x667');
  o.touch = !!(o.touch || (!o.size && dev[2]));
  if (o.only && !['keyboard', 'reader'].includes(o.only)) die('--only 可以用 keyboard 或 reader');
  if (o.net && o.net !== 'slow') die('--net 只有 slow');
  for (const k of ['zoom', 'jitter', 'patience']) if (o[k] !== undefined && !(Number(o[k]) > 0)) die(`--${k} 要是大於 0 的數字`);
  if (o.round !== undefined && (!Number.isInteger(Number(o.round)) || Number(o.round) < 1)) die('--round 要是 1 以上的整數');
  if (o.channel !== undefined && !String(o.channel).trim()) die('--channel 不能是空白');
  o.zoom = Number(o.zoom || 1); o.jitter = Number(o.jitter || 0); o.patience = Number(o.patience || Infinity);
  o.round = Number(o.round || 1); o.channel = String(o.channel || 'default').trim();
  o.shots = path.resolve(o.shots || path.join('sims', 'shots', id));
  o.allow = (o['allow-submit'] || '').split(',').map(h => h.trim().toLowerCase()).filter(Boolean);
  if (o.allow.some(h => !/^[a-z0-9.-]+$/.test(h))) die('--allow-submit 只寫網域，例如 staging.example.com，不要寫 https:// 或路徑');
  return o;
}

/* ---- 背景程式：握著瀏覽器，等指令 ---- */
async function serve(o) {
  const profile = fs.mkdtempSync(path.join(HOME, 'profile-'));
  const args = [...(o.show ? [] : ['--headless=new']), '--remote-debugging-pipe', '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check', '--mute-audio', '--disable-background-networking', '--lang=' + (o.lang || 'zh-TW'), 'about:blank'];
  if (process.getuid && process.getuid() === 0) args.unshift('--no-sandbox');
  // Chrome places its own SingletonSocket under $TMPDIR/com.google.Chrome.*/SingletonSocket,
  // which aborts on Linux when TMPDIR approaches the 108-byte sun_path limit. Keep browse.js's
  // own socket/profile/logs inside HOME, while giving Chrome a short TMPDIR when needed.
  const chromeEnv = { ...process.env };
  if (process.platform !== 'win32' && Buffer.byteLength(chromeEnv.TMPDIR || '', 'utf8') > 60 && fs.existsSync('/tmp')) chromeEnv.TMPDIR = '/tmp';
  const chrome = spawn(findChrome(), args, { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'], env: chromeEnv });
  const waiting = new Map(), notes = [], jsErrors = [], blockedSubmits = [], tabs = [];
  let serial = 0, buffer = '', dialog = null, dialogOpened = () => {}, used = 0, step = 0, shot = 0, currentUrl = o.url;
  const startedAt = new Date().toISOString();
  let lastActiveAt = startedAt;
  let seed = parseInt(crypto.createHash('md5').update(o.id).digest('hex').slice(0, 7), 16) || 1;
  const random = () => (seed = seed * 48271 % 2147483647) / 2147483647;
  const send = (method, params = {}, sessionId) => new Promise((ok, no) => {
    const id = ++serial;
    waiting.set(id, [ok, no]);
    chrome.stdio[3].write(JSON.stringify({ id, method, params, sessionId }) + '\0');
  });
  const mayReceive = url => isLocal(url) || o.allow.some(h => ('.' + new URL(url).hostname).endsWith('.' + h));
  const quiet = (...a) => send(...a).catch(() => {});
  const tab = () => tabs[tabs.length - 1].session;
  const writeEvent = entry => { try { fs.appendFileSync(path.join(o.shots, 'events.jsonl'), JSON.stringify({ timestamp: new Date().toISOString(), person: o.id, round: o.round, channel: o.channel, ...entry }) + '\n'); } catch {} };
  // 對話框打開時，瀏覽器不會回覆其他指令，所以兩者誰先到就算誰
  const act = (method, params) => dialog ? Promise.resolve() : Promise.race([send(method, params, tab()), new Promise(r => { dialogOpened = r; })]);

  // 新分頁一開始是暫停的，要放行才會回覆。所以設定全部送出、接著放行，最後才等回覆；瀏覽器照順序處理，擋送出的規則會先生效
  function setUp(session, type) {
    const jobs = [], on = (m, params = {}) => jobs.push(quiet(m, params, session));
    on('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true });
    on('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    if (type === 'page') {
      for (const m of ['Page.enable', 'Runtime.enable', 'Accessibility.enable', 'Network.enable']) on(m);
      on('Network.setBypassServiceWorker', { bypass: true });
      on('Emulation.setDeviceMetricsOverride', { width: Math.round(o.w / o.zoom), height: Math.round(o.h / o.zoom), deviceScaleFactor: o.zoom, mobile: o.touch });
      if (o.touch) on('Emulation.setTouchEmulationEnabled', { enabled: true });
      on('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: o.dark ? 'dark' : 'light' }] });
      if (o.hide) on('Page.addScriptToEvaluateOnNewDocument', { source: `{ const hide = new CSSStyleSheet(); hide.replaceSync(${JSON.stringify(o.hide + ' { display: none !important }')}); document.adoptedStyleSheets = [...document.adoptedStyleSheets, hide]; }` });
      if (o.cvd) on('Emulation.setEmulatedVisionDeficiency', { type: o.cvd });
      if (o.tz) on('Emulation.setTimezoneOverride', { timezoneId: o.tz });
      if (o.lang) {
        on('Emulation.setLocaleOverride', { locale: o.lang.replace('-', '_') });
        on('Network.setExtraHTTPHeaders', { headers: { 'Accept-Language': o.lang } });
      }
      jobs.push(network(false, session));
    }
    on('Runtime.runIfWaitingForDebugger');
    return Promise.all(jobs);
  }
  const network = (offline, session = tab()) => quiet('Network.emulateNetworkConditions', { offline, latency: o.net ? 400 : 0, downloadThroughput: o.net ? 50000 : -1, uploadThroughput: o.net ? 25000 : -1 }, session);

  async function onEvent({ method, params: p, sessionId }) {
    if (method === 'Target.attachedToTarget') {
      const { type, targetId } = p.targetInfo;
      const ready = setUp(p.sessionId, type);
      if (type === 'page') { tabs.push({ session: p.sessionId, target: targetId }); if (tabs.length > 1) notes.push('開了新分頁，現在看的是新的那頁（closetab 可以關掉）'); }
      await ready;
    } else if (method === 'Target.detachedFromTarget') {
      const i = tabs.findIndex(t => t.session === p.sessionId);
      if (i >= 0) tabs.splice(i, 1);
    } else if (method === 'Fetch.requestPaused') {
      const { method: verb, url } = p.request;
      if (['GET', 'HEAD', 'OPTIONS'].includes(verb) || mayReceive(url)) return quiet('Fetch.continueRequest', { requestId: p.requestId }, sessionId);
      const cleanUrl = url.split('?')[0];
      blockedSubmits.push({ method: verb, url: cleanUrl });
      notes.push(`擋下送出：${verb} ${cleanUrl}（這個網域沒有列在 --allow-submit）`);
      quiet('Fetch.failRequest', { requestId: p.requestId, errorReason: 'BlockedByClient' }, sessionId);
    } else if (method === 'Page.javascriptDialogOpening') {
      dialog = { ...p, session: sessionId }; dialogOpened();
    } else if (method === 'Page.javascriptDialogClosed') dialog = null;
    else if (method === 'Runtime.exceptionThrown') {
      const msg = (p.exceptionDetails.exception?.description || p.exceptionDetails.text).split('\n')[0];
      jsErrors.push(msg);
      notes.push('網頁程式出錯：' + msg);
    }
  }
  chrome.stdio[4].on('data', d => {
    buffer += d;
    const parts = buffer.split('\0');
    buffer = parts.pop();
    for (const x of parts) {
      const m = JSON.parse(x);
      if (!m.id) { onEvent(m).catch(e => notes.push('工具出錯：' + e.message)); continue; }
      const [ok, no] = waiting.get(m.id) || [];
      waiting.delete(m.id);
      if (ok) m.error ? no(new Error(m.error.message)) : ok(m.result);
    }
  });

  async function press(name) {
    const parts = name === '+' ? ['+'] : name.split(/\+(?=.)/), key = parts.pop(), modifiers = parts.reduce((sum, m) => sum + (MODIFIERS[m] || 0), 0);
    if (!KEYS[key] && key.length !== 1 || parts.some(m => !MODIFIERS[m])) throw new Error(`沒有「${name}」這個鍵。可以用：${Object.keys(KEYS).join('、')}，或單一字元，前面可加 ${Object.keys(MODIFIERS).join('+、')}+`);
    const code = KEYS[key] || PUNCTUATION[key] || (/[a-z0-9]/i.test(key) ? key.toUpperCase().charCodeAt(0) : 0);
    const text = modifiers & 7 ? undefined : key === 'Enter' ? '\r' : key === 'Space' ? ' ' : key.length === 1 ? key : undefined;
    const e = { key: key === 'Space' ? ' ' : key, code: key.length === 1 ? undefined : key, windowsVirtualKeyCode: code, modifiers };
    await act('Input.dispatchKeyEvent', { type: text ? 'keyDown' : 'rawKeyDown', text, ...e });
    await act('Input.dispatchKeyEvent', { type: 'keyUp', ...e });
  }
  const evaluate = expression => act('Runtime.evaluate', { expression, returnByValue: true }).then(r => r?.result?.value);
  const actions = {
    async tap(x, y) {
      x = Number(x); y = Number(y);
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error('tap 後面要兩個數字：X Y');
      const shake = () => (random() * 2 - 1) * o.jitter;
      x = (x + shake()) / o.zoom; y = (y + shake()) / o.zoom;
      if (o.touch) {
        await act('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
        await act('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      } else for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await act('Input.dispatchMouseEvent', { type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', clickCount: 1 });
    },
    async tapon(text) {
      const spot = await evaluate(`(() => {
        const want = ${JSON.stringify(text)}, name = e => (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || '').trim();
        const all = [...document.querySelectorAll('a,button,input,select,textarea,summary,label,[role],[onclick],[tabindex]'), ...document.querySelectorAll('body *')].filter(e => e.checkVisibility() && name(e));
        const e = all.find(e => name(e) === want) || all.filter(e => name(e).includes(want)).sort((a, b) => name(a).length - name(b).length)[0];
        if (!e) return '找不到';
        const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
        if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return '不在目前的畫面裡，先捲過去：';
        const top = document.elementFromPoint(x, y);
        return { x, y, covered: top && !e.contains(top) && !top.contains(e) ? (name(top) || top.tagName).slice(0, 30) : '' };
      })()`);
      if (typeof spot !== 'object') throw new Error(`${spot}「${text}」`);
      if (spot.covered) notes.push(`「${text}」的正中央被「${spot.covered}」蓋住，點到的是上面那個`);
      await actions.tap(spot.x * o.zoom, spot.y * o.zoom);
    },
    async taptwice(x, y, gap) { await actions.tap(x, y); await sleep(Number(gap) || 0); await actions.tap(x, y); },
    async type(text) { for (const c of text) /[ -~]/.test(c) ? await press(c === ' ' ? 'Space' : c) : await act('Input.insertText', { text: c }); },
    key: press,
    async pick(text) {
      const got = await evaluate(`(() => { const e = ${DROPDOWN}; if (!e) return '現在沒有停在下拉選單上，先點它';
        const all = [...e.options].filter(x => !x.disabled), hit = all.find(x => x.label.trim() === ${JSON.stringify(text)}) || all.find(x => x.label.includes(${JSON.stringify(text)}));
        if (!hit) return '選單裡沒有「' + ${JSON.stringify(text)} + '」';
        Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(e, hit.value);
        e.blur(); e.focus(); for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, { bubbles: true })); return '選了「' + hit.label.trim() + '」'; })()`);
      notes.push(got);
    },
    paste: text => act('Input.insertText', { text }),
    async ime(composing, final) {
      await act('Input.imeSetComposition', { text: composing, selectionStart: composing.length, selectionEnd: composing.length });
      const e = { key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 229 };
      await act('Input.dispatchKeyEvent', { type: 'rawKeyDown', ...e });
      await act('Input.insertText', { text: final });
      await act('Input.dispatchKeyEvent', { type: 'keyUp', ...e, windowsVirtualKeyCode: 13 });
    },
    scroll: dy => act('Input.dispatchMouseEvent', { type: 'mouseWheel', x: o.w / o.zoom / 2, y: o.h / o.zoom / 2, deltaX: 0, deltaY: Number(dy) || 0 }),
    async back() {
      const h = await act('Page.getNavigationHistory');
      const to = h.entries[h.currentIndex - 1];
      if (!to || to.url === 'about:blank') notes.push('沒有上一頁了，真人這時會離開網站');
      else await act('Page.navigateToHistoryEntry', { entryId: to.id });
    },
    reload: () => act('Page.reload'),
    wait: ms => sleep(Math.min(60000, Number(ms) || 0)),
    look: async () => {},
    offline: v => network(v === 'on'),
    accept: () => answer(true), dismiss: () => answer(false),
    async closetab() { if (tabs.length > 1) { await send('Target.closeTarget', { targetId: tabs[tabs.length - 1].target }); await sleep(200); } else notes.push('只剩這一頁'); },
  };
  async function answer(accept) {
    if (!dialog) return notes.push('現在沒有對話框');
    const s = dialog.session;
    dialog = null;
    await quiet('Page.handleJavaScriptDialog', { accept }, s);
  }

  async function tree() {
    const { nodes } = await send('Accessibility.getFullAXTree', {}, tab());
    const by = new Map(nodes.map(n => [n.nodeId, n])), out = [];
    const walk = (n, depth, above) => {
      const role = n.role?.value, name = n.name?.value || '', prop = Object.fromEntries((n.properties || []).map(p => [p.name, p.value.value]));
      const skip = n.ignored || ['none', 'generic', 'InlineTextBox', 'LineBreak', 'ListMarker'].includes(role) && !prop.focused || role === 'StaticText' && above.includes(name);
      if (!skip) {
        const more = ['focused', 'disabled', 'expanded', 'required', 'invalid'].filter(k => prop[k] && prop[k] !== 'false');
        if (prop.checked) more.push('checked=' + prop.checked);
        out.push('  '.repeat(depth) + role + (name ? ` 「${name}」` : ['textbox', 'button', 'link', 'combobox', 'checkbox', 'Date', 'image', 'img'].includes(role) ? ' （沒有名稱）' : '') + (n.value?.value !== undefined ? ` 內容=「${n.value.value}」` : '') + (more.length ? ` [${more.join(' ')}]` : ''));
      }
      for (const c of n.childIds || []) if (by.has(c)) walk(by.get(c), depth + (skip ? 0 : 1), skip ? above : name || above);
    };
    if (nodes[0]) walk(nodes[0], 0, '');
    return out.join('\n');
  }
  const DROPDOWN = `(e => { while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement; return e?.tagName === 'SELECT' ? e : null; })(document.activeElement)`;
  const choices = () => evaluate(`(e => e ? '下拉選單的選項：' + [...e.options].filter(x => !x.disabled).map(x => (x.selected ? '●' : '') + x.label.trim()).join('｜') + '（用 pick 選）' : '')(${DROPDOWN})`);
  const focus = () => evaluate(`(() => { let e = document.activeElement; while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
    if (!e || e === document.body) return '沒有停在任何東西上';
    return e.tagName.toLowerCase() + '「' + (e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.innerText || e.placeholder || '沒有名稱').trim().slice(0, 60) + '」' + ('value' in e && e.value ? ' 內容=「' + e.value + '」' : ''); })()`);

  async function perform(argv) {
    let listed = '', patienceExhausted = false, shotFile = null;
    const lines = [], banned = o.only ? ['tap', 'tapon', 'taptwice', 'scroll'] : [];
    const steps = [];
    for (let i = 0; i < argv.length;) {
      const name = argv[i++];
      if (!(name in ARGS)) throw new Error(`沒有「${name}」這個動作。可以用：${Object.keys(ARGS).join('、')}`);
      if (banned.includes(name)) throw new Error(`這位使用者不能用 ${name}，只能用鍵盤（key、type）`);
      if (argv.length - i < ARGS[name]) throw new Error(`${name} 後面少了內容`);
      steps.push([name, argv.slice(i, i += ARGS[name])]);
    }
    const executed = [];
    for (const [name, args] of steps) {
      if (dialog && !['accept', 'dismiss'].includes(name)) break;
      if (!['look', 'wait', 'accept', 'dismiss'].includes(name) && ++used > o.patience) {
        patienceExhausted = true;
        lines.push(`這位使用者已經做了 ${o.patience} 個動作，耐心用完，會在這裡離開。`);
        break;
      }
      await actions[name](...args);
      executed.push([name, args]);
      await sleep(150);
      if (o.only && name === 'key' && !dialog) lines.push(`${args[0]} → ${await focus()}`);
      if (/^(tap|key)/.test(name) && !dialog) { const list = await choices(); if (list && list !== listed) lines.push(list); listed = list; }
    }
    if (!dialog) {
      await sleep(400);
      const href = await evaluate('location.href').catch(() => null);
      if (typeof href === 'string' && href) currentUrl = href;
    }
    const turnNotes = notes.splice(0), turnErrors = jsErrors.splice(0), turnBlocked = blockedSubmits.splice(0);
    lines.push(...turnNotes);
    if (dialog) lines.push(`跳出對話框（${dialog.type}）：「${dialog.message}」 用 accept 或 dismiss 回答`);
    else if (o.only === 'reader') lines.push(await tree());
    else {
      const { data } = await send('Page.captureScreenshot', { format: 'png' }, tab());
      let file;
      do file = path.join(o.shots, String(++shot).padStart(3, '0') + '.png'); while (fs.existsSync(file));
      fs.writeFileSync(file, Buffer.from(data, 'base64'));
      shotFile = file;
      lines.push('截圖：' + file);
    }
    step++;
    lastActiveAt = new Date().toISOString();
    fs.appendFileSync(path.join(o.shots, 'actions.log'), JSON.stringify(argv) + '\n');
    writeEvent({
      event_type: 'action',
      step,
      url: currentUrl,
      actions: executed.map(([name, args]) => ({ name, args })),
      notes: turnNotes,
      js_errors: turnErrors,
      blocked_submits: turnBlocked,
      dialog: dialog ? { type: dialog.type, message: dialog.message } : null,
      screenshot: shotFile,
      patience_used: used,
      patience_limit: o.patience >= 1e9 ? null : o.patience,
      patience_exhausted: patienceExhausted,
    });
    return lines.join('\n');
  }

  fs.mkdirSync(o.shots, { recursive: true });
  let closing = false, listening = false;
  const quit = async crashed => {
    if (closing) return;
    closing = true;
    writeEvent({ event_type: 'session_end', total_steps: step, total_actions: used, url: currentUrl, crashed: crashed === true });
    const gone = chrome.exitCode !== null || chrome.signalCode ? Promise.resolve() : new Promise(r => chrome.once('exit', r));
    quiet('Browser.close');
    if (await Promise.race([gone.then(() => 1), sleep(5000)]) !== 1) { chrome.kill('SIGKILL'); await gone; }
    for (let i = 0; i < 5; i++) try { fs.rmSync(profile, { recursive: true, force: true }); break; } catch { await sleep(300); } // 只清自己用 mkdtemp 建的那一個
    if (listening && process.platform !== 'win32') fs.rmSync(door(o.id), { force: true });
    if (crashed !== true) fs.rmSync(path.join(HOME, o.id + '.log'), { force: true });
    process.exit(0);
  };
  chrome.on('exit', code => { if (!closing) { console.error('瀏覽器自己關掉了，代碼 ' + code); quit(true); } });
  chrome.stdio[3].on('error', () => {});
  for (const s of ['SIGTERM', 'SIGINT']) process.on(s, quit);
  await send('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true });
  for (let i = 0; !tabs.length && i < 100; i++) await sleep(50);
  await quiet('Runtime.evaluate', { expression: '1' }, tab()); // 前面的設定都回來了才開網頁
  let borrowed;
  if (o['login-from']) {
    const { login } = await ask(o['login-from'], ['__login']);
    await send('Storage.setCookies', { cookies: login.cookies });
    borrowed = await send('Page.addScriptToEvaluateOnNewDocument', { source: `if (location.origin === ${JSON.stringify(login.origin)}) for (const [k, v] of ${JSON.stringify(login.storage)}) localStorage.setItem(k, v)` }, tab());
  }
  const opened = await send('Page.navigate', { url: o.url }, tab());
  let first = opened.errorText ? `網頁打不開：${opened.errorText}\n` : '';
  if (!mayReceive(o.url)) first += '當成正式網站：送出（POST 等）會被擋下。擋不到 WebSocket 和用 GET 改資料的網站，仍要停在送出前。\n';
  await sleep(1000);
  if (borrowed) await quiet('Page.removeScriptToEvaluateOnNewDocument', borrowed, tab());
  const startHref = await evaluate('location.href').catch(() => null);
  if (typeof startHref === 'string' && startHref) currentUrl = startHref;
  writeEvent({
    event_type: 'session_start',
    url: currentUrl,
    may_submit: mayReceive(o.url),
    device: { width: o.w, height: o.h, touch: o.touch, zoom: o.zoom, dark: !!o.dark, only: o.only || null, cvd: o.cvd || null, jitter: o.jitter, net: o.net || null, lang: o.lang || null, tz: o.tz || null },
    patience_limit: o.patience >= 1e9 ? null : o.patience,
    shots_dir: o.shots,
  });

  let idle, queue = Promise.resolve();
  const rest = () => { clearTimeout(idle); idle = setTimeout(quit, 30 * 60e3); }; // 半小時沒人用就自己關
  rest();
  net.createServer({ allowHalfOpen: true }, c => {
    let body = '';
    c.on('error', () => {});
    c.on('data', d => body += d);
    c.on('end', () => {
      queue = queue.then(async () => {
        rest();
        const argv = JSON.parse(body);
        if (closing) return c.end(JSON.stringify({ error: '正在關閉' }));
        if (argv[0] === 'close') { c.end(JSON.stringify({ text: `${o.id} 已關閉，一共做了 ${used} 個動作` })); await sleep(50); return quit(); }
        if (argv[0] === '__status') {
          return c.end(JSON.stringify({
            status: {
              id: o.id,
              url: currentUrl,
              round: o.round,
              channel: o.channel,
              steps: step,
              actions_used: used,
              patience_limit: o.patience >= 1e9 ? null : o.patience,
              open_tabs: tabs.length,
              has_dialog: !!dialog,
              shots_dir: o.shots,
              started_at: startedAt,
              last_active_at: lastActiveAt,
            },
          }));
        }
        if (argv[0] === '__login') { // 給 --login-from 用，內容不會印到畫面上
          const { cookies } = await send('Storage.getCookies');
          const [origin, storage] = JSON.parse(await evaluate('JSON.stringify([location.origin, Object.entries(localStorage)])'));
          return c.end(JSON.stringify({ login: { cookies, origin, storage } }));
        }
        try { c.end(JSON.stringify({ text: first + await perform(argv) })); first = ''; } catch (e) { c.end(JSON.stringify({ error: e.message })); }
      });
    });
  }).on('error', error => {
    console.error('瀏覽器無法啟動，通訊失敗', error.message);
    quit(true);
  }).listen(door(o.id), () => { listening = true; });
}

/* ---- 指令端 ---- */
const ask = (id, argv) => new Promise((ok, no) => {
  let body = '';
  const c = net.connect(door(id), () => c.end(JSON.stringify(argv)));
  c.on('data', d => body += d).on('end', () => { try { ok(JSON.parse(body)); } catch { no(new Error('瀏覽器沒有回應')); } }).on('error', no);
});

async function showStatus(argv) {
  let asJson = false;
  const rest = [];
  for (const arg of argv) {
    if (arg === '--json') asJson = true;
    else if (arg.startsWith('-')) die(`status 不認識 ${arg} 這個選項（只支援 --json）`);
    else rest.push(arg);
  }
  if (rest.length > 1) die('status 最多指定一個使用者代號');
  const target = rest[0];
  if (target) {
    if (!validId(target)) die('使用者代號只能用英文、數字、- 和 _，例如 U1');
    socketDirectory();
    const r = await ask(target, ['__status']).catch(() => die(`${target} 沒有開著`));
    if (r.error) die(r.error);
    const s = r.status;
    if (asJson) return console.log(JSON.stringify(s, null, 2));
    return console.log(`${s.id}  round=${s.round}  channel=${s.channel}  steps=${s.steps}  actions=${s.actions_used}${s.patience_limit ? '/' + s.patience_limit : ''}  url=${s.url}`);
  }
  const active = [];
  if (process.platform !== 'win32' && fs.existsSync(HOME)) {
    socketDirectory();
    const socks = fs.readdirSync(HOME).filter(f => f.endsWith('.sock')).sort();
    for (const f of socks) {
      const id = f.slice(0, -5);
      if (!validId(id)) continue;
      const r = await ask(id, ['__status']).catch(() => null);
      if (r && r.status) active.push(r.status);
    }
  }
  if (asJson) return console.log(JSON.stringify(active, null, 2));
  if (!active.length) return console.log('沒有開著的瀏覽器');
  for (const s of active) console.log(`${s.id}  round=${s.round}  channel=${s.channel}  steps=${s.steps}  actions=${s.actions_used}${s.patience_limit ? '/' + s.patience_limit : ''}  url=${s.url}`);
}

async function main() {
  const [cmd, ...argv] = process.argv.slice(2);
  if (cmd === '__serve') {
    const o = JSON.parse(argv[0]);
    if (!validId(o.id)) die('使用者代號不正確');
    socketDirectory();
    return serve(o);
  }
  if (!cmd || cmd === '-h' || cmd === '--help') return console.log(fs.readFileSync(__filename, 'utf8').split('/*')[1].split('*/')[0].trim());
  if (cmd === 'status') return showStatus(argv);
  const id = cmd === 'open' || cmd === 'close' ? argv.shift() : cmd;
  if (!validId(id)) die('使用者代號只能用英文、數字、- 和 _，例如 U1');
  let args = cmd === 'close' ? ['close'] : argv;
  if (cmd === 'open') {
    const o = parseOpen(id, argv);
    if (o['login-from'] && !validId(o['login-from'])) die('--login-from 要填使用者代號');
    process.env.CHROME = path.resolve(findChrome());
    if (process.platform !== 'win32') process.env.TMPDIR = path.resolve(os.tmpdir());
    fs.mkdirSync(HOME, { recursive: true, mode: 0o700 });
    socketDirectory();
    if (o['login-from'] && !await ask(o['login-from'], ['__status']).catch(() => null)) die(`${o['login-from']} 沒有開著，沒辦法沿用它的登入`);
    if (await ask(id, ['__status']).then(() => true, () => false)) die(`${id} 已經開著。先 close ${id}，或換一個代號`);
    if (process.platform !== 'win32') fs.rmSync(door(id), { force: true }); // 上次沒關好留下的
    const log = path.join(HOME, id + '.log');
    spawn(process.execPath, [__filename, '__serve', JSON.stringify({ ...o, patience: o.patience === Infinity ? 1e9 : o.patience })], { detached: true, stdio: ['ignore', fs.openSync(log, 'w'), fs.openSync(log, 'a')] }).unref();
    args = ['look'];
    let r;
    const crashed = () => /瀏覽器自己關掉了|瀏覽器無法啟動/.test(fs.readFileSync(log, 'utf8'));
    for (let i = 0; i < 120 && !r && !crashed(); i++) { await sleep(250); r = await ask(id, args).catch(() => null); }
    if (!r) die('瀏覽器沒有啟動，紀錄在 ' + log);
    return r.error ? die(r.error) : console.log(r.text);
  }
  socketDirectory();
  if (!args.length) args = ['look'];
  const r = await ask(id, args).catch(() => die(`${id} 沒有開著。先用：node browse.js open ${id} 網址`));
  for (let i = 0; cmd === 'close' && i < 40 && await ask(id, ['__status']).then(() => true, () => false); i++) await sleep(200);
  r.error ? die(r.error) : console.log(r.text);
}
main();
