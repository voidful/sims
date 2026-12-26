const SITES = [['湖畔草皮', 1200, 1], ['森林木棧板', 1500, 1], ['星空高台', 1800, 0], ['溪邊碎石', 1000, 1], ['親子大草原', 1300, 1]];
const el = id => document.getElementById(id);
let current, count = 1, bookings = [];

const score = (4.6 + Math.random() * 0.4).toFixed(1);
const total = (2000 + Math.floor(Math.random() * 900)).toLocaleString();
el('rate').textContent = '★ ' + score + '（' + total + ' 則實測評論）';

if (localStorage.cookieOk) el('cookie').style.display = 'none';
el('ck').onclick = () => { localStorage.cookieOk = 1; location.reload(); };

function show(view) {
  for (const v of ['list', 'book', 'mine', 'faq']) el(v).classList.toggle('hide', v !== view);
  if (view === 'mine') drawMine();
  scrollTo(0, 0);
}
document.querySelectorAll('nav a[data-v]').forEach(a => { a.onclick = () => show(a.dataset.v); });

function drawList(word) {
  const found = SITES.filter(s => s[0].includes(word));
  el('res').innerHTML = found.map(s => `<div class="card row"><span class="dot ${s[2] ? 'ok' : 'no'}"></span><b>${s[0]}</b><span class="sp"></span><span>NT$${s[1]}／晚</span><button data-s="${s[0]}">訂位</button></div>`).join('') || '<div class="card">No results.</div>';
  el('res').querySelectorAll('button').forEach(b => { b.onclick = () => openSite(b.dataset.s); });
}
drawList('');
el('go').onclick = () => drawList(el('q').value.trim());
el('q').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.isComposing) drawList(el('q').value.trim());
});

function drawSum() {
  const base = current[1] * count, fee = Math.round(base * 0.1);
  el('n').textContent = count;
  el('sum').textContent = 'NT$' + base;
  el('fee').textContent = `營位 ${base}＋服務費 ${fee}＋清潔費 200＝應付 NT$${base + fee + 200}`;
}
function openSite(name) {
  current = SITES.find(s => s[0] === name);
  count = 1;
  for (const id of ['who', 'ph', 'note', 'd']) el(id).value = '';
  el('ds').textContent = '';
  el('err').textContent = '';
  el('bn').textContent = name;
  drawSum();
  show('book');
}
el('plus').onclick = () => { count++; drawSum(); };
el('minus').onclick = () => { if (count > 1) count--; drawSum(); };
el('d').onchange = () => {
  const [y, m, d] = el('d').value.split('-');
  el('ds').textContent = '入住：' + m + '/' + d + '/' + y;
};
el('back').onclick = () => show('list');

function toast(text) {
  el('toast').textContent = text;
  el('toast').style.display = 'block';
  setTimeout(() => { el('toast').style.display = 'none'; }, 900);
}
el('submit').onclick = () => {
  if (!el('who').value.trim()) { el('err').textContent = '請填姓名'; return; }
  if (!/^\d{10}$/.test(el('ph').value)) { el('err').textContent = 'Phone format error (E102)'; return; }
  if (!el('d').value) { el('err').textContent = 'Required.'; return; }
  const b = { site: current[0], date: el('ds').textContent, count, pay: Math.round(current[1] * count * 1.1 + 200), who: el('who').value.trim(), note: el('note').value };
  el('submit').disabled = true;
  setTimeout(() => { el('submit').disabled = false; }, 500);
  setTimeout(() => { bookings.push(b); toast('已儲存'); show('mine'); }, 1500);
};
function drawMine() {
  el('ml').innerHTML = bookings.length ? bookings.map((b, i) => `<div class="card"><b>${b.site}</b>　${b.date}　${b.count} 帳<br>${b.who}　${b.note}<br>應付 NT$${b.pay}<div class="row"><button class="g">查看</button><button class="g" data-i="${i}">刪除</button></div></div>`).join('') : '<div class="card">No bookings.</div>';
  el('ml').querySelectorAll('[data-i]').forEach(x => { x.onclick = () => { bookings.splice(Number(x.dataset.i), 1); drawMine(); }; });
}
el('lang').onclick = () => {
  el('t').textContent = 'Foothill Camp';
  el('sub').textContent = 'Book your weekend in three minutes. Free cancellation anytime, no hidden fees.';
  el('lang').textContent = '中文';
};
