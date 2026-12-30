import * as Karte from './map.js';
let M = Karte;

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[m]));
const nf = n => Math.round(n).toLocaleString('de-DE');
const D = (t, o) => new Date(t * 1000).toLocaleString('de-DE', o);
const time = t => D(t, {hour: '2-digit', minute: '2-digit'});
const dm = t => D(t, {day: 'numeric', month: 'long'});
const img = f => f.startsWith('data:') ? f : 'bilder/' + f;
const plural = (n, one, many) => `${nf(n)} ${n === 1 ? one : many}`;
const VIEWS = {start: 'Übersicht', reisen: 'Reisen', orte: 'Orte', laender: 'Rubbelkarte', rueckblick: 'Rückblick'};
const MODES = {auto: 'Auto', bahn: 'Bahn', rad: 'Fahrrad', fuss: 'Zu Fuß', schiff: 'Schiff', flug: 'Flug'};
const KINDS = {sehenswert: 'Sehenswürdigkeit', ort: 'Halt', alltag: 'Alltag'};
const mem = {get(k, d) { try { return localStorage.getItem('reisen.' + k) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem('reisen.' + k, v); } catch {} }};

let S, tracks, year = '', who = mem.get('who', 'alle'), lookMode = mem.get('look', 'auto'), filter = 'alle', dark = null, ready = false, player = null, shapes;

const api = async (path, opt) => { const r = await fetch('api/' + path, opt); if (!r.ok) throw new Error('Fehler ' + r.status); return r.json(); };
const q = () => `?year=${year}&who=${encodeURIComponent(who)}`;
const place = id => S.places.find(p => p.id === id);
const route = () => decodeURIComponent(location.hash.slice(1)) || 'start';

async function load(force) {
  const s = await api('state' + q());
  if (s.loading) { $('#view').innerHTML = `<p class="empty">${s.error ? 'Home Assistant antwortet nicht. Neuer Versuch läuft.' : 'Reisen werden geladen …'}</p>`; setTimeout(load, 3000); return; }
  if (who !== 'alle' && !s.people.some(p => p.id === who)) { who = 'alle'; return load(true); }
  const fresh = !S || force || s.rev !== S.rev || s.preview !== S.preview;
  S = s; if (!year) year = s.year;
  paintLook();
  if (!ready) { ready = true; 
    try { M.init('map', dark, S.home, openPlace); }
    catch (e) {   // Gerät ohne WebGL: alles außer der Karte bleibt nutzbar
      console.error(e); M = new Proxy({}, {get: () => () => undefined});
      $('#map').innerHTML = `<p style="padding:80px 24px;max-width:46ch">Dieser Browser kann die Karte nicht zeichnen (WebGL fehlt oder ist aus). Reisen und Orte funktionieren trotzdem.</p>`;
    } }
  M.setLive(S.people.map((p, i) => ({...p, i})).filter(p => who === 'alle' || p.id === who));
  if (fresh) {
    const [t, h] = await Promise.all([api('tracks' + q()), api('heat' + q())]);
    tracks = t;
    M.setData(t, h, S.people.map(p => p.id));
    M.setPlaces(S.places, img);
    chrome();
    if (!$('#sheet').open && !player?.on) render(force !== 'keep');
  }
}

function paintLook() {
  const d = lookMode === 'auto' ? S.dark : lookMode === 'dunkel';
  $('#t-look').textContent = {auto: 'Auto', hell: 'Tag', dunkel: 'Nacht'}[lookMode];
  $('#t-look').title = 'Kartenlook: Auto wechselt mit der Sonne';
  if (d === dark) return;
  dark = d; document.documentElement.classList.toggle('dark', d);
  if (ready) M.look(d);
}

function chrome() {
  const p = S.people.length > 1 ? [{id: 'alle', name: S.people.length === 2 ? 'Beide' : 'Alle'}, ...S.people] : [];
  $('#who').innerHTML = p.map((x, i) => `<button data-who="${esc(x.id)}" aria-pressed="${who === x.id}">${i ? `<i style="background:var(--p${(i - 1) % 3})"></i>` : ''}${esc(x.name)}</button>`).join('');
  const r = route(), cur = r.startsWith('trip:') ? 'reisen' : r;
  $('#nav').innerHTML = Object.entries(VIEWS).map(([k, v]) => `<a href="#${k}" ${k === cur ? 'aria-current="page"' : ''}>${v}</a>`).join('');
}

const sign = (p, big) => `<span class="sign ${p.kind} ${big ? 'big' : ''}">${esc(p.name)}</span>`;
const pic = (x, inner, cls = '') => `<div class="pic ${x.img ? '' : 'none'} ${cls}">${x.img ? `<img src="${img(x.img)}" alt="" loading="lazy">` : ''}${inner}</div>`;
const credit = x => x.credit ? `<p class="credit">Bild: ${x.link ? `<a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.credit)}</a>` : esc(x.credit)}</p>` : '';
const span = t => { const a = dm(t.start), b = dm(t.end); return t.open ? `seit ${a}` : a === b ? a : `${a} bis ${b}`; };
const tripCard = t => `<a class="trip" href="#${t.id}" style="color:inherit;text-decoration:none">${pic(t, `<span class="sign stadt">${esc(t.title)}</span>`)}
  <div class="facts"><span>${span(t)}</span><span class="soft">${t.nights ? plural(t.nights, 'Nacht', 'Nächte') + ', ' : ''}${nf(t.km)} km</span></div></a>`;
const placeCard = p => `<button class="place" data-place="${p.id}">${pic(p, sign(p))}<span class="small">${p.visits.length > 1 ? `${p.visits.length} Besuche` : dm(p.visits[0].start)}${p.town && p.town !== p.name ? ', ' + esc(p.town) : ''}</span></button>`;
const shown = () => S.places.filter(p => !p.hidden);
const pretty = () => { const seen = new Set(); return shown().filter(p => p.kind === 'stadt' || p.kind === 'sehenswert').filter(p => !seen.has(p.name) && seen.add(p.name)); };

const VIEW = {
  start() {
    const s = S.stats, t = S.trips, open = t.find(x => x.open);
    const days = Math.ceil((S.start - S.now) / 86400);
    const head = S.preview
      ? `<h1>${days <= 1 ? 'Morgen geht’s los' : `Noch ${days} Tage`}</h1><p>Am ${D(S.start, {day: 'numeric', month: 'long', year: 'numeric'})} beginnt euer Reisejahr.</p>`
      : `<h1>${open ? esc(open.title) : `Unterwegs ${S.year}`}</h1><p>${s.km ? `${nf(s.km)} km gefahren und geflogen, ${plural(t.length, 'Reise', 'Reisen')}, ${plural(s.towns, 'Ort', 'Orte')} besucht.` : 'Sobald ihr losfahrt, erscheint hier eure erste Route.'}</p>`;
    const strip = pretty().slice(0, 12);
    return `<section class="lead">${head}</section>
      ${S.preview ? `<p class="notice">Das ist eine Vorschau mit den letzten Tagen. Zum Start wird sie geleert und alles zählt ab null.</p>` : ''}
      ${S.error ? `<p class="notice">Home Assistant antwortet gerade nicht. Gezeigt wird der letzte Stand.</p>` : ''}
      ${t.length ? `<section><div class="head"><h2>${t[0].open ? 'Gerade unterwegs' : 'Letzte Reise'}</h2>${t.length > 1 ? '<a class="link" href="#reisen">Alle Reisen</a>' : ''}</div>${tripCard(t[0])}</section>` : ''}
      ${strip.length ? `<section><div class="head"><h2>Zuletzt besucht</h2><a class="link" href="#orte">Alle Orte</a></div><div class="strip">${strip.map(placeCard).join('')}</div></section>` : ''}`;
  },
  reisen: () => `<section class="lead"><h1>Reisen</h1></section>${S.trips.length ? `<div class="trips">${S.trips.map(tripCard).join('')}</div>` : '<p class="empty">Noch keine Reise. Ausflüge mit Übernachtung oder weiter weg erscheinen hier von selbst.</p>'}`,
  orte() {
    const f = {alle: 'Highlights', stadt: 'Städte', sehenswert: 'Sehenswertes', alltag: 'Alltag', ort: 'Weitere Halte', weg: 'Ausgeblendet'};
    const pick = k => k === 'alle' ? pretty() : k === 'weg' ? S.places.filter(p => p.hidden) : shown().filter(p => p.kind === k);
    const l = pick(filter);
    const hint = {sehenswert: 'Noch nichts erkannt. Unter „Weitere Halte“ könnt ihr einem Halt eine Sehenswürdigkeit zuordnen.'}[filter] || 'Hier ist noch nichts.';
    return `<section class="lead"><h1>Orte</h1></section><div class="chips">${Object.entries(f).filter(([k]) => k !== 'weg' || pick(k).length).map(([k, v]) => `<button data-filter="${k}" aria-pressed="${k === filter}">${v}</button>`).join('')}</div>
      ${l.length ? `<div class="album">${l.map(placeCard).join('')}</div>` : `<p class="empty">${hint}</p>`}`;
  },
  laender() {
    if (!shapes) { Promise.all(['states', 'europe'].map(f => fetch(`static/${f}.json`).then(r => r.json()))).then(s => { shapes = s; if (route() === 'laender') render(); }); return '<p class="empty">Rubbelkarte wird geladen …</p>'; }
    const [st, eu] = shapes, R = S.regions, extra = R.countries.filter(c => !eu.items.some(i => i.id === c));
    const svg = (m, on, label) => `<div class="scratch dim"><svg viewBox="${m.viewBox}" role="img" aria-label="${label}">${[...m.items].sort((a, b) => on.includes(a.id) - on.includes(b.id)).map(i => `<path d="${i.d}" class="${on.includes(i.id) ? 'on' : ''}"><title>${esc(i.name)}</title></path>`).join('')}</svg></div>`;
    const plate = n => `<span class="sign stadt">${esc(n)}</span>`;
    return `<section class="lead"><h1>Rubbelkarte</h1><p>${R.states.length} von 16 Bundesländern und ${plural(R.countries.length, 'Land', 'Ländern')} freigerubbelt.</p></section>
      <section><h2>Deutschland</h2>${svg(st, R.states, 'Bundesländer')}<div class="names">${st.items.filter(i => R.states.includes(i.id)).map(i => plate(i.name)).join('')}</div></section>
      <section><h2>Europa</h2>${svg(eu, R.countries, 'Länder Europas')}<div class="names">${R.countries.map(c => plate(eu.items.find(i => i.id === c)?.name || S.countryNames[c] || c)).join('')}</div>${extra.length ? '<p class="small soft">Länder außerhalb der Karte stehen nur als Schild da.</p>' : ''}</section>`;
  },
  rueckblick() {
    const s = S.stats, mx = Math.max(...s.months, 1), names = 'JFMAMJJASOND';
    if (!s.km) return '<section class="lead"><h1>Rückblick</h1><p>Mit der ersten Fahrt beginnt euer Rückblick.</p></section>';
    const rad = x => x * Math.PI / 180, dist = (a, b) => 12742 * Math.asin(Math.sqrt(Math.sin(rad(b[1] - a[1]) / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(rad(b[0] - a[0]) / 2) ** 2));
    const goals = [['Berlin', 13.4, 52.52], ['Wien', 16.37, 48.21], ['Paris', 2.35, 48.86], ['Rom', 12.5, 41.9], ['Barcelona', 2.17, 41.39], ['Athen', 23.73, 37.98], ['Lissabon', -9.14, 38.72], ['Reykjavík', -21.94, 64.15], ['Teneriffa', -16.5, 28.3], ['New York', -74, 40.71], ['Kapstadt', 18.42, -33.92], ['Tokio', 139.7, 35.68], ['Sydney', 151.2, -33.87]].map(g => [g[0], dist(S.home, [g[1], g[2]])]).sort((a, b) => a[1] - b[1]);
    const g = goals.filter(x => x[1] <= s.km).pop();
    const cmp = s.km > 40075 ? `${(s.km / 40075).toLocaleString('de-DE', {maximumFractionDigits: 1})}-mal um die Erde` : g ? `So weit wie die Luftlinie von zu Hause nach ${g[0]}` : 'Der Anfang ist gemacht';
    let cal = '';
    if (!S.preview) { const d = new Date(Date.UTC(S.year, 0, 1)); cal = `<i style="visibility:hidden"></i>`.repeat((d.getUTCDay() + 6) % 7);
      for (; d.getUTCFullYear() === S.year; d.setUTCDate(d.getUTCDate() + 1)) { const k = d.toISOString().slice(0, 10), v = s.days[k] || 0, l = v > 200 ? 100 : v > 60 ? 75 : v > 15 ? 50 : v > 1 ? 28 : 0;
        cal += `<i title="${d.toLocaleDateString('de-DE', {timeZone: 'UTC'})}: ${nf(v)} km" ${l ? `style="background:color-mix(in srgb,var(--p0) ${l}%,var(--raise))"` : ''}></i>`; } }
    const fav = s.fav && place(s.fav.id);
    return `<div class="story"><section class="lead"><h1>${nf(s.km)} km</h1><p>${cmp}.</p></section>
      ${s.far ? `<section class="lead"><h2>Am weitesten weg: ${esc(s.far.name || 'unterwegs')}</h2><p class="soft">${nf(s.far.km)} km Luftlinie von zu Hause</p><div><button class="btn" data-fly="${s.far.lon},${s.far.lat}">Auf der Karte zeigen</button></div></section>` : ''}
      ${fav ? `<section class="lead"><h2>Euer Stammplatz</h2><p><button class="link" data-place="${fav.id}">${esc(fav.name)}</button>, ${s.fav.n} Besuche</p></section>` : ''}
      ${s.nights ? `<section class="lead"><h2>${plural(s.nights, 'Nacht', 'Nächte')} auf Reisen</h2></section>` : ''}
      ${S.preview ? '' : `<section><h2>Kilometer je Monat</h2><div class="bars">${s.months.map((m, i) => `<div>${m ? nf(m) : ''}<i style="height:${m / mx * 78}%"></i>${names[i]}</div>`).join('')}</div></section>
      <section><h2>Tage auf Achse</h2><div class="cal" role="img" aria-label="Kalender der gefahrenen Kilometer">${cal}</div></section>`}
      <section><h2>So wart ihr unterwegs</h2><ul class="modes">${Object.entries(s.modes).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><span>${MODES[k]}</span><span>${nf(v)} km</span></li>`).join('')}</ul></section></div>`;
  },
};

function tripView(id) {
  const t = S.trips.find(x => x.id === id);
  if (!t) return '<p class="empty">Diese Reise gibt es nicht (mehr).</p>';
  const ev = [...t.moves.map(([p, s]) => tracks.features.find(f => f.properties.who === p && f.properties.start === s)).filter(Boolean).map(f => ({s: f.properties.start, f: f.properties})),
    ...t.stays.map(([s, e, p]) => ({s, e, p: place(p)})).filter(x => x.p && !x.p.hidden)].sort((a, b) => a.s - b.s);
  const seen = [], days = {};
  for (const e of ev) {
    if (e.p) { const l = seen.at(-1); if (l && l.p === e.p) { l.e = Math.max(l.e, e.e); continue; } seen.push(e); } else seen.push(e);
    (days[D(e.s, {weekday: 'long', day: 'numeric', month: 'long'})] ??= []).push(e);
  }
  return `<section>${pic(t, `<span class="sign stadt big">${esc(t.title)}</span>`, 'hero')}${credit(t)}</section>
    <section class="lead"><p>${span(t)}, ${nf(t.km)} km${t.nights ? ', ' + plural(t.nights, 'Nacht', 'Nächte') : ''}. Weitester Punkt: ${nf(t.far)} km von zu Hause.</p>${t.note ? `<p>${esc(t.note)}</p>` : ''}
    <div class="row"><button class="btn" data-edit="${t.id}">Reise bearbeiten</button></div></section>
    ${t.photos.length > 1 ? `<div class="shots">${t.photos.map(p => `<img src="${img(p.file)}" alt="" loading="lazy">`).join('')}</div>` : ''}
    ${Object.entries(days).map(([d, l]) => `<section class="day"><h3>${d}</h3>${l.map(e => e.p
      ? `<div class="step stop"><time>${time(e.s)}</time><div><button class="place" data-place="${e.p.id}">${e.p.img && e.p.kind === 'sehenswert' ? pic(e.p, sign(e.p)) : sign(e.p)}</button><span class="small soft">bis ${D(e.e, {weekday: 'short'})} ${time(e.e)}</span></div></div>`
      : `<div class="step"><time>${time(e.s)}</time><div><select data-mode="${esc(e.f.id)}" aria-label="Verkehrsmittel">${Object.entries(MODES).map(([k, v]) => `<option value="${k}" ${k === e.f.mode ? 'selected' : ''}>${v}</option>`).join('')}</select><br><span class="small soft">${e.f.km.toLocaleString('de-DE')} km in ${dur(e.f.end - e.f.start)}</span></div></div>`).join('')}</section>`).join('')}`;
}
const dur = s => { const m = Math.round(s / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

function render(move = true) {
  const r = route(), trip = r.startsWith('trip:') && S.trips.find(t => t.id === r);
  stop(); chrome();
  let y = '';
  if (S.years.length > 1 && !trip) y = `<div class="chips">${S.years.map(v => `<button data-year="${v}" aria-pressed="${v === S.year}">${v}</button>`).join('')}</div>`;
  $('#view').innerHTML = y + (r.startsWith('trip:') ? tripView(r) : (VIEW[r] || VIEW.start)());
  if (trip) {
    const ids = trip.moves.map(m => m.join('|')), f = tracks.features.filter(x => trip.moves.some(m => m[0] === x.properties.who && m[1] === x.properties.start)).sort((a, b) => a.properties.start - b.properties.start);
    M.setFocus(f.map(x => x.properties.id)); setPlayer(trip, f);
    if (move) M.fit(f.flatMap(x => x.geometry.coordinates));
  } else { M.setFocus(null); $('#player').hidden = true; player = null; if (move && r === 'start') overview(); }
}
function overview() {
  const t = S.trips[0], f = tracks.features.filter(x => !t || !t.open || t.moves.some(m => m[0] === x.properties.who && m[1] === x.properties.start));
  const pts = f.flatMap(x => x.geometry.coordinates);
  M.fit(pts.length ? pts : [S.home, ...S.people.filter(p => p.lon != null).map(p => [p.lon, p.lat])], 11);
}

// Reise abspielen
function setPlayer(t, f) {
  const main = f.filter(x => x.properties.who === f[0]?.properties.who), path = main.flatMap(x => x.geometry.coordinates.map((c, i) => [...c, x.properties.t[i]]));
  $('#player').hidden = path.length < 2; if (path.length < 2) return;
  const cum = [0]; for (let i = 1; i < path.length; i++) cum.push(cum[i - 1] + Math.hypot((path[i][0] - path[i - 1][0]) * .64, path[i][1] - path[i - 1][1]));
  player = {t, path, cum, pos: 0, on: false};
  $('#player').innerHTML = `<button>Abspielen</button><input type="range" min="0" max="1000" value="0" aria-label="Position der Reise"><output>${dm(t.start)}</output>`;
  $('#player button').onclick = () => player.on ? stop() : play();
  $('#player input').oninput = e => { stop(); player.pos = e.target.value / 1000; frame(true); };
}
function frame(follow) {
  const {path, cum, pos} = player, d = pos * cum.at(-1); let k = cum.findIndex(c => c >= d); k = Math.max(1, k);
  const f = (d - cum[k - 1]) / ((cum[k] - cum[k - 1]) || 1), ts = path[k - 1][2] + (path[k][2] - path[k - 1][2]) * f;
  M.run(path, k - 1 + Math.min(f, .9999), follow);
  const st = player.t.stays.filter(s => s[0] <= ts + 600).pop(), p = st && place(st[2]);
  $('#player output').textContent = `${D(ts, {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})}${p ? ', zuletzt ' + (p.town || p.name) : ''}`;
}
function play() {
  if (player.pos >= 1) player.pos = 0;
  player.on = true; $('#player button').textContent = 'Anhalten';
  const total = Math.min(45, Math.max(12, player.cum.at(-1) * 6)) * 1000; let last = performance.now();
  if (!M.reduced) M.zoomTo(player.cum.at(-1) > 4 ? 7.5 : player.cum.at(-1) > 1 ? 9 : 10.5);
  const me = player;
  requestAnimationFrame(function go(now) {
    if (player !== me || !me.on) return;
    me.pos = Math.min(1, me.pos + (now - last) / total); last = now; $('#player input').value = me.pos * 1000; frame(true);
    if (me.pos < 1) requestAnimationFrame(go); else { stop(); M.fit(me.path.map(p => p.slice(0, 2))); }
  });
}
function stop() { if (player) { player.on = false; const b = $('#player button'); if (b) b.textContent = 'Abspielen'; } else M.run(null); }

// Fenster zum Ansehen und Bearbeiten
function openPlace(id) {
  const p = place(id); if (!p) return;
  const d = $('#sheet'), v = [...p.visits].reverse();
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button>${pic(p, sign(p, true))}<div class="body">
    ${credit(p)}${p.town && p.town !== p.name ? `<p class="soft">${esc(p.town)}</p>` : ''}${p.text ? `<p>${esc(p.text)}</p><p class="credit">Text: Wikipedia, CC BY-SA 4.0</p>` : ''}
    <div><h3>${plural(v.length, 'Besuch', 'Besuche')}</h3>${v.slice(0, 6).map(x => `<p>${D(x.start, {weekday: 'short', day: 'numeric', month: 'long'})}, ${time(x.start)} <span class="soft">für ${dur(x.end - x.start)}</span></p>`).join('')}${v.length > 6 ? `<p class="soft">und ${v.length - 6} weitere</p>` : ''}</div>
    ${shots(p)}
    <div class="row"><label class="btn main" style="display:inline-flex;align-items:center;cursor:pointer">Foto hinzufügen<input type="file" accept="image/*" multiple hidden></label><button class="btn" data-go>Auf der Karte zeigen</button></div>
    ${p.id.startsWith('place:') ? `${p.nearby.length ? `<label>Was habt ihr hier besucht?<select data-sight><option value="">Bitte wählen</option>${p.nearby.map(n => `<option ${n === p.name ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>` : ''}
    <label>Name<input type="text" data-name maxlength="80" value="${esc(p.name)}"></label>
    <label>Art<select data-kind>${Object.entries(KINDS).map(([k, n]) => `<option value="${k}" ${k === p.kind ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
    <div class="row"><button class="btn main" data-save>Speichern</button><button class="btn" data-hide>${p.hidden ? 'Wieder einblenden' : 'Ausblenden'}</button></div>` : ''}
    <p class="small" role="status"></p></div>`;
  wire(d, id, () => openPlace(id));
  d.querySelector('[data-go]').onclick = () => { d.close(); M.fly(p.lon, p.lat); scrollTo({top: 0, behavior: 'smooth'}); };
  const save = d.querySelector('[data-save]');
  if (save) {
    save.onclick = () => post(d, {id, ...(d.querySelector('[data-name]').value !== p.name ? {name: d.querySelector('[data-name]').value} : {}), ...(d.querySelector('[data-kind]').value !== p.kind ? {kind: d.querySelector('[data-kind]').value} : {})}, () => d.close());
    d.querySelector('[data-hide]').onclick = () => post(d, {id, hidden: !p.hidden}, () => d.close());
    const s = d.querySelector('[data-sight]'); if (s) s.onchange = () => s.value && post(d, {id, sight: s.value}, () => openPlace(id));
  }
  if (!d.open) d.showModal(); d.scrollTop = 0;
}
function editTrip(id) {
  const t = S.trips.find(x => x.id === id), d = $('#sheet');
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>Reise bearbeiten</h2>
    <label>Titel<input type="text" data-title maxlength="80" value="${esc(t.title)}"></label><label>Notiz<textarea data-note rows="4" maxlength="500">${esc(t.note)}</textarea></label>${shots(t)}
    <div class="row"><button class="btn main" data-save>Speichern</button><label class="btn" style="display:inline-flex;align-items:center;cursor:pointer">Foto hinzufügen<input type="file" accept="image/*" multiple hidden></label></div><p class="small" role="status"></p></div>`;
  wire(d, id, () => editTrip(id));
  d.querySelector('[data-save]').onclick = () => post(d, {id, title: d.querySelector('[data-title]').value === t.title ? undefined : d.querySelector('[data-title]').value, note: d.querySelector('[data-note]').value}, () => d.close());
  if (!d.open) d.showModal();
}
const shots = x => x.photos.length ? `<div class="shots">${x.photos.map(p => `<figure><img src="${img(p.file)}" alt=""><button data-del="${p.id}">Löschen</button></figure>`).join('')}</div>` : '';
const say = (d, t) => { const s = d.querySelector('[role=status]'); if (s) s.textContent = t; };
async function post(d, body, then) {
  say(d, 'Wird gespeichert …');
  try { await api('edit', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}); await reload(); then(); } catch { say(d, 'Nicht gespeichert. Prüft die Verbindung und versucht es noch einmal.'); }
}
async function reload() { await load('keep'); render(false); }
function wire(d, id, again) {
  d.querySelector('.x').onclick = () => d.close();
  d.onclick = e => { if (e.target === d) d.close(); };
  d.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => {
    if (b.textContent === 'Löschen') { b.textContent = 'Wirklich löschen?'; return; }
    try { await api('photo/' + b.dataset.del, {method: 'DELETE'}); await reload(); again(); } catch { say(d, 'Das Foto ließ sich nicht löschen.'); }
  });
  d.querySelector('input[type=file]').onchange = async e => {
    const files = [...e.target.files]; let n = 0;
    try { for (const f of files) { say(d, `Foto ${++n} von ${files.length} wird hochgeladen …`); await api('photo?id=' + encodeURIComponent(id), {method: 'POST', body: await shrink(f)}); } await reload(); again(); }
    catch { say(d, `Foto ${n} ließ sich nicht hochladen. JPEG, PNG und WebP funktionieren überall.`); }
  };
}
async function shrink(file) {   // verkleinert und entfernt dabei Aufnahmedaten
  const b = await createImageBitmap(file, {imageOrientation: 'from-image'}), k = Math.min(1, 2000 / Math.max(b.width, b.height));
  const c = Object.assign(document.createElement('canvas'), {width: Math.round(b.width * k), height: Math.round(b.height * k)});
  c.getContext('2d').drawImage(b, 0, 0, c.width, c.height);
  return new Promise((ok, no) => c.toBlob(x => x ? ok(x) : no(), 'image/jpeg', .86));
}

document.addEventListener('click', e => {
  const b = e.target.closest('[data-who],[data-place],[data-filter],[data-year],[data-edit],[data-fly]'); if (!b || b.closest('dialog')) return;
  const x = b.dataset;
  if (x.who) { who = x.who; mem.set('who', who); load(true); }
  else if (x.place) openPlace(x.place);
  else if (x.filter) { filter = x.filter; render(false); }
  else if (x.year) { year = +x.year; load(true); }
  else if (x.edit) editTrip(x.edit);
  else if (x.fly) { M.fly(...x.fly.split(',').map(Number), 10); scrollTo({top: 0, behavior: 'smooth'}); }
});
document.addEventListener('change', async e => { const m = e.target.dataset.mode; if (m) { await api('edit', {method: 'POST', body: JSON.stringify({id: m, mode: e.target.value})}); reload(); } });
$('#t-heat').onclick = e => e.target.setAttribute('aria-pressed', M.toggle('heat'));
$('#t-3d').onclick = e => e.target.setAttribute('aria-pressed', M.toggle('three'));
$('#t-look').onclick = () => { lookMode = {auto: 'hell', hell: 'dunkel', dunkel: 'auto'}[lookMode]; mem.set('look', lookMode); paintLook(); };
$('#t-fit').onclick = () => { const c = tracks?.features.flatMap(f => f.geometry.coordinates); c?.length ? M.fit(c) : overview(); };
addEventListener('hashchange', () => { if (!S) return; render(); (matchMedia('(min-width:900px)').matches ? $('#panel') : window).scrollTo({top: 0}); });
addEventListener('visibilitychange', () => { if (!document.hidden && S) load(); });
setInterval(() => { if (!document.hidden && S) load().catch(() => {}); }, 60000);
load().catch(e => { console.error(e); $('#view').innerHTML = '<p class="empty">Die App antwortet nicht. Ladet die Seite neu.</p>'; });
