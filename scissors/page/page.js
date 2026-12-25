const $ = (id) => document.getElementById(id);
const results = JSON.parse($('results').textContent), data = JSON.parse($('examples').textContent), words = data.words.split(' ');
const num = (x) => x.toLocaleString('en-CA');
let which = 0, cut = 0, budget = 2;

// The title, cut out of other people's headlines.
const FACES = [['Alfa', '#fff', '#1d1b22'], ['Bungee', '#1d1b22', '#fff'], ['Shrikhand', '#ffe14d', '#1d1b22'], ['Limelight', '#fff', '#b3122a'], ['Courier', '#eceae4', '#1d1b22'], ['Bricolage', '#00858a', '#fff'], ['Alfa', '#1d1b22', '#ffe14d'], ['Shrikhand', '#fff', '#00858a'], ['Bungee', '#eceae4', '#b3122a']];
let n = 0;
$('title').innerHTML = 'Where to cut the book'.split(' ').map((word) => `<span aria-hidden="true">${[...word].map((c) => { const k = n++, [face, paper, ink] = FACES[(k * 5 + (k >> 2)) % FACES.length], j = (m) => Math.round(Math.sin(k * 7.3 + m) * 5); return `<i style="font-family:${face};background:${paper};color:${ink};transform:rotate(${j(1) * 1.4}deg) scale(${1 + j(2) / 40});clip-path:polygon(${5 + j(3)}% ${4 + j(4) / 2}%,${96 + j(5) / 2}% ${j(6) > 0 ? 0 : 5}%,${97 + j(7) / 2}% ${95 + j(8) / 2}%,${3 + Math.abs(j(9))}% 100%)">${k % 4 === 1 ? c.toUpperCase() : c}</i>`; }).join('')}</span>`).join(' ');

const esc = (t) => t.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
const some = (a, b) => esc(words.slice(a, b).join(' '));
// Long pieces fold up around the answer so the pile stays readable.
function text(p) {
  const end = p.at + p.words;
  const fold = (a, b, keepEnd) => { const long = b - a; if (long <= 110) return some(a, b); return keepEnd ? `${some(a, a + 40)} <span class="fold">[${num(long - 90)} words]</span> ${some(b - 50, b)}` : `${some(a, a + 70)} <span class="fold">[${num(long - 90)} words]</span> ${some(b - 20, b)}`; };
  if (!p.answer) return fold(p.at, end) + (p.cut ? ' <em>Out of time.</em>' : '');
  const [x, y] = [p.at + p.answer[0], p.at + p.answer[1]];
  return `${fold(p.at, x, true)} <mark>${some(x, y)}</mark> ${fold(y, end)}${p.cut ? ' <em>Out of time.</em>' : ''}`;
}
function edges(k) {
  const j = (m) => (Math.sin(k * 12.9 + m * 4.1) + 1) / 2, top = [], low = [];
  for (let x = 0; x <= 100; x += 12.5) { top.push(`${x}% ${(j(x) * 5).toFixed(1)}px`); low.unshift(`${x}% calc(100% - ${(j(x + 3) * 5).toFixed(1)}px)`); }
  return `polygon(${[...top, ...low].join(',')})`;
}
function pile() {
  const e = data.examples[which], limit = results.budgets[budget], pieces = hand(e.cuts[cut], limit), at = reached(pieces);
  $('ask').textContent = e.question;
  $('stamp').className = `stamp ${at === null ? 'no' : 'yes'}`; $('stamp').textContent = at === null ? 'Not in there' : `Found after ${num(at)} words`;
  $('strips').innerHTML = pieces.map((p, i) => `<div class="strip" style="clip-path:${edges(i + cut * 7)};margin-left:${(i * 13) % 22}px;margin-right:${(i * 29) % 26}px">${text(p)}</div>`).join('');
  $('strips').scrollTop = 0; const m = $('strips').querySelector('mark'); if (m) $('strips').scrollTop = Math.max(0, m.closest('.strip').offsetTop - $('strips').offsetTop - 60);
  const c = results.cuts[cut]; $('cutName').textContent = c.name.toLowerCase(); $('cutNote').textContent = `${num(c.pieces)} pieces of about ${num(c.words)} words`; $('readName').textContent = `${num(limit)} words`;
  $('cut').value = cut; $('read').value = budget;
  document.querySelectorAll('#score [data-c]').forEach((b) => b.setAttribute('aria-pressed', +b.dataset.c === cut && +b.dataset.b === budget));
}
const top = best(results);
$('score').innerHTML = `<thead><tr><th></th>${results.budgets.map((b) => `<th scope="col">Read ${num(b)} words</th>`).join('')}</tr></thead><tbody>${results.cuts.map((c, i) => `<tr><th scope="row">${c.name}</th>${c.found.map((v, b) => `<td><button data-c="${i}" data-b="${b}" class="${top[b] === i ? 'top' : ''}" style="--a:${(v / 100) ** 2.2};--ink:${v > 78 ? '#fff' : '#1d1b22'}" aria-label="${c.name}, ${b} words: ${v}%${top[b] === i ? ', the best' : ''}">${Math.round(v)}%</button></td>`).join('')}</tr>`).join('')}</tbody>`;
$('score').onclick = (e) => { const b = e.target.closest('button'); if (b) { cut = +b.dataset.c; budget = Math.min(4, +b.dataset.b); pile(); } };
$('n').textContent = num(results.questions); $('lib').textContent = num(results.passages); $('arts').textContent = num(results.articles);
$('trick').textContent = `the answer ${Math.round(results.trick[2])}% of the time with 400 words to read`;
const five = results.cuts.find((c) => c.name === 'Five sentences');
$('lap').textContent = `by ${Math.round(results.overlap[0] - five.found[0])} points when there’s only time for 100 words`;
$('cut').oninput = () => { cut = +$('cut').value; pile(); }; $('read').oninput = () => { budget = +$('read').value; pile(); };
$('next').onclick = () => { which = (which + 1) % data.examples.length; pile(); }; $('back').onclick = () => { which = (which + data.examples.length - 1) % data.examples.length; pile(); };
pile();
window.cutter = { set: (w, c, b) => { which = w; cut = c; budget = b; pile(); } };
