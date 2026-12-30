import * as Karte from './map.js';
import {photoInfo, shrink} from './exif.js';
import {weather, nail, LEVEL} from './art.js';
import * as Film from './film.js';
let M = Karte;

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[m]));
const nf = n => Math.round(n).toLocaleString('de-DE');
const D = (t, o) => new Date(t * 1000).toLocaleString('de-DE', o);
const time = t => D(t, {hour: '2-digit', minute: '2-digit'});
const dm = t => D(t, {day: 'numeric', month: 'long'});
const img = f => f.startsWith('data:') ? f : 'bilder/' + f;
const plural = (n, one, many) => `${nf(n)} ${n === 1 ? one : many}`;
const VIEWS = {start: 'Übersicht', reisen: 'Reisen', fotos: 'Fotos', orte: 'Orte', sammlung: 'Sammlung', rueckblick: 'Rückblick'};
const MODES = {auto: 'Auto', bahn: 'Bahn', rad: 'Fahrrad', fuss: 'Zu Fuß', schiff: 'Schiff', flug: 'Flug'};
const KINDS = {sehenswert: 'Sehenswürdigkeit', ort: 'Halt', alltag: 'Alltag'};
const mem = {get(k, d) { try { return localStorage.getItem('reisen.' + k) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem('reisen.' + k, v); } catch {} }};

let S, tracks, year = '', who = mem.get('who', 'alle'), lookMode = mem.get('look', 'auto'), filter = 'alle', dark = null, ready = false, player = null, shapes, part = 'abzeichen', child = '';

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
    M.setPlaces(S.places, S.photos, img, openPhoto);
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
      ${S.questions.map(question).join('')}
      ${S.hosts.map(hostCard).join('')}
      ${(S.asks || []).map(askCard).join('')}
      ${S.studio?.job || S.studio?.waiting ? `<section class="notice">${jobLine()}</section>` : ''}
      ${S.clips.filter(f => S.now - f.created < 5 * 86400).slice(0, 1).map(f => `<section><div class="head"><h2>Neuer Film</h2><a class="link" href="#rueckblick">Alle Filme</a></div><div class="clips solo">${clipCard(f)}</div></section>`).join('')}
      ${t.length ? `<section><div class="head"><h2>${t[0].open ? 'Gerade unterwegs' : 'Letzte Reise'}</h2>${t.length > 1 ? '<a class="link" href="#reisen">Alle Reisen</a>' : ''}</div>${tripCard(t[0])}</section>` : ''}
      ${strip.length ? `<section><div class="head"><h2>Zuletzt besucht</h2><a class="link" href="#orte">Alle Orte</a></div><div class="strip">${strip.map(placeCard).join('')}</div></section>` : ''}`;
  },
  reisen: () => `<section class="lead"><h1>Reisen</h1></section>${S.trips.length ? `<div class="trips">${S.trips.map(tripCard).join('')}</div>` : '<p class="empty">Noch keine Reise. Ausflüge mit Übernachtung oder weiter weg erscheinen hier von selbst.</p>'}`,
  fotos() {
    const g = {};
    for (const f of S.photos) (g[D(f.ts, {day: 'numeric', month: 'long', year: 'numeric'})] ??= []).push(f);
    return `<section class="lead"><h1>Fotos</h1><p>Wählt Bilder vom Handy aus. Die App erkennt an der Aufnahmezeit, wo sie entstanden sind.</p><div>${pickButton()}</div></section>
      ${Object.entries(g).map(([d, l]) => `<section><h3 style="margin-bottom:8px">${d}</h3>${wall(l)}</section>`).join('') || '<p class="empty">Noch keine Fotos in diesem Zeitraum.</p>'}`;
  },
  sammlung() {
    const tabs = {abzeichen: 'Abzeichen', ...(S.kids.length ? {male: 'Erste Male'} : {}), notizen: 'Notizbuch', karte: 'Rubbelkarte'};
    if (!tabs[part]) part = 'abzeichen';
    return `<div class="chips">${Object.entries(tabs).map(([k, v]) => `<button data-part="${k}" aria-pressed="${k === part}">${v}</button>`).join('')}</div>${{abzeichen: badgeView, male: firstsView, notizen: notesView, karte: VIEW.laender}[part]()}`;
  },
  orte() {
    const f = {alle: 'Highlights', stadt: 'Städte', sehenswert: 'Sehenswertes', alltag: 'Alltag', ort: 'Weitere Halte', weg: 'Ausgeblendet'};
    const pick = k => k === 'alle' ? pretty() : k === 'weg' ? S.places.filter(p => p.hidden) : shown().filter(p => p.kind === k);
    const l = pick(filter);
    const hint = {sehenswert: 'Noch nichts erkannt. Unter „Weitere Halte“ könnt ihr einem Halt eine Sehenswürdigkeit zuordnen.'}[filter] || 'Hier ist noch nichts.';
    return `<section class="lead"><h1>Orte</h1></section><div class="chips">${Object.entries(f).filter(([k]) => k !== 'weg' || pick(k).length).map(([k, v]) => `<button data-filter="${k}" aria-pressed="${k === filter}">${v}</button>`).join('')}</div>
      ${l.length ? `<div class="album">${l.map(placeCard).join('')}</div>` : `<p class="empty">${hint}</p>`}`;
  },
  laender() {
    if (!shapes) { Promise.all(['states', 'europe'].map(f => fetch(`static/${f}.json`).then(r => r.json()))).then(s => { shapes = s; if (route() === 'sammlung') render(false); }); return '<p class="empty">Rubbelkarte wird geladen …</p>'; }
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
    const cmp = compare();
    let cal = '';
    if (!S.preview) { const d = new Date(Date.UTC(S.year, 0, 1)); cal = `<i style="visibility:hidden"></i>`.repeat((d.getUTCDay() + 6) % 7);
      for (; d.getUTCFullYear() === S.year; d.setUTCDate(d.getUTCDate() + 1)) { const k = d.toISOString().slice(0, 10), v = s.days[k] || 0, l = v > 200 ? 100 : v > 60 ? 75 : v > 15 ? 50 : v > 1 ? 28 : 0;
        cal += `<i title="${d.toLocaleDateString('de-DE', {timeZone: 'UTC'})}: ${nf(v)} km" ${l ? `style="background:color-mix(in srgb,var(--p0) ${l}%,var(--raise))"` : ''}></i>`; } }
    const fav = s.fav && place(s.fav.id);
    return `<div class="story"><section class="lead"><h1>${nf(s.km)} km</h1><p>${cmp}.</p></section>
      ${filmCard()}
      ${s.far ? `<section class="lead"><h2>Am weitesten weg: ${esc(s.far.name || 'unterwegs')}</h2><p class="soft">${nf(s.far.km)} km Luftlinie von zu Hause</p><div><button class="btn" data-fly="${s.far.lon},${s.far.lat}">Auf der Karte zeigen</button></div></section>` : ''}
      ${fav ? `<section class="lead"><h2>Euer Stammplatz</h2><p><button class="link" data-place="${fav.id}">${esc(fav.name)}</button>, ${s.fav.n} Besuche</p></section>` : ''}
      ${s.nights ? `<section class="lead"><h2>${plural(s.nights, 'Nacht', 'Nächte')} auf Reisen</h2></section>` : ''}
      ${S.preview ? '' : `<section><h2>Kilometer je Monat</h2><div class="bars">${s.months.map((m, i) => `<div>${m ? nf(m) : ''}<i style="height:${m / mx * 78}%"></i>${names[i]}</div>`).join('')}</div></section>
      <section><h2>Tage auf Achse</h2><div class="cal" role="img" aria-label="Kalender der gefahrenen Kilometer">${cal}</div></section>`}
      ${weatherStory()}
      <section><h2>So wart ihr unterwegs</h2><ul class="modes">${Object.entries(s.modes).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><span>${MODES[k]}</span><span>${nf(v)} km</span></li>`).join('')}</ul></section></div>`;
  },
};

const compare = () => Film.compare(S);

// Jahresfilm
const mmss = n => `${Math.floor(n / 60)}:${String(Math.round(n % 60)).padStart(2, '0')}`;
const clipCard = f => `<button class="clip" data-clip="${f.id}"><img src="filme/${f.poster}" alt="Film ${esc(f.label)} ansehen" loading="lazy"><span class="small">${esc(f.label)}, ${mmss(f.secs)} min</span></button>`;
const MISS = 5;
const askText = c => {
  const bare = c.days.filter(d => !d.n), l = [];
  l.push(c.photos ? `<b>${plural(c.photos, 'Foto', 'Fotos')}</b> ${c.photos === 1 ? 'ist' : 'sind'} dabei.` : '<b>Bisher ist kein eigenes Foto dabei.</b> Der Film zeigt dann nur Bilder aus Wikipedia.');
  if (c.photos && bare.length) l.push(`Ohne Foto: ${bare.slice(0, MISS).map(d => dm(noon(d.day))).join(', ')}${bare.length > MISS ? ` und ${bare.length - MISS} weitere Tage` : ''}.`);
  if (c.sights.length) l.push(`Kein eigenes Bild von: ${c.sights.map(esc).join(', ')}.`);
  if (c.firsts) l.push(`${plural(c.firsts, 'erstes Mal wartet', 'erste Male warten')} noch auf eure <a href="#sammlung" data-goto="male" style="color:inherit">Bestätigung</a>, sonst fehlt das im Film.`);
  if (c.kids) l.push('Bei einer Reise ist noch offen, ob die Kinder dabei waren.');
  return l.map(x => `<p>${x}</p>`).join('');
};
const askButtons = (c, all) => `<div class="row">${c.photos ? `<button class="btn main" data-yes="${c.key}">${c.exists ? 'Neu erstellen' : 'Film erstellen'}</button>` : ''}${c.photos ? pickButton().replace('btn main', 'btn') : pickButton()}${c.photos ? '' : `<button class="btn" data-yes="${c.key}">Ohne Fotos erstellen</button>`}${all ? `<button class="btn" data-later="${c.key}">In 3 Tagen fragen</button><button class="link" data-never="${c.key}">Kein Film</button>` : ''}</div>`;
const askCard = c => `<section class="notice ask"><h3>${c.exists ? `Film „${esc(c.label)}“ erneuern?` : `Film ${c.kind === 'reise' ? 'zur Reise ' : ''}„${esc(c.label)}“ erstellen?`}</h3><div>${c.exists ? '<p>Seit dem letzten Film hat sich etwas geändert.</p>' : ''}${askText(c)}</div>${askButtons(c, true)}</section>`;
async function checkFilm(key) {   // dieselbe Prüfung, wenn ihr einen Film selbst anstoßt
  let c; try { c = await api('filmcheck?key=' + encodeURIComponent(key)); } catch { alert('Der Zeitraum ließ sich nicht prüfen. Versucht es noch einmal.'); return; }
  const d = $('#sheet'); d.className = ''; d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>Film „${esc(c.label)}“</h2><div>${askText(c)}</div>${askButtons(c, false)}</div>`;
  d.querySelector('.x').onclick = () => d.close(); d.querySelector('[data-yes]').onclick = async e => { e.target.disabled = true; await makeFilm(c.key); d.close(); }; d.querySelector('[data-goto]')?.addEventListener('click', () => { part = 'male'; d.close(); });
  if (!d.open) d.showModal();
}
const jobLine = () => { const j = S.studio?.job; return j ? `<div class="job"><p>Film „${esc(j.label)}“ entsteht${j.pct ? `, ${j.pct} %` : ' …'}</p><progress max="100" value="${j.pct}"></progress></div>` : S.studio?.waiting ? '<p>Ein Film wartet auf seine Erstellung.</p>' : ''; };
const filmCard = () => `<section class="filmcard"><h2>Eure Filme</h2><p>${!S.studio?.can ? 'Alle Wege, Reisen, Fotos, ersten Male und Abzeichen als Film.' : S.studio.ask ? 'Nach jeder Reise, jedem Monat und jedem Jahr fragt die App, ob daraus ein Film werden soll.' : S.studio.auto ? 'Nach jeder Reise, jedem Monat und jedem Jahr entsteht von selbst ein Video.' : 'Filme entstehen, wenn ihr sie hier in Auftrag gebt.'}</p>
  ${jobLine()}${S.clips.length ? `<div class="clips">${S.clips.map(clipCard).join('')}</div>` : ''}
  ${S.studio?.can && S.periods.length ? `<label>Film jetzt erstellen<select data-period>${S.periods.map(p => `<option value="${p.key}">${p.kind === 'reise' ? 'Reise ' : ''}${esc(p.label)}</option>`).join('')}</select></label><div class="row"><button class="btn main" data-make>Erstellen</button><button class="btn" data-film>Jahresfilm direkt ansehen</button></div>` : '<div class="row"><button class="btn main" data-film>Jahresfilm ansehen</button></div>'}
  ${S.studio?.can ? `<div class="row"><label class="btn file">${S.studio.music ? 'Andere Musik' : 'Musik für alle Filme wählen'}<input type="file" accept="audio/*" data-music hidden></label>${S.studio.music ? '<button class="link" data-nomusic>Musik entfernen</button>' : ''}</div>` : ''}
  ${S.studio?.jellyfin ? `<p class="small">${S.studio.jellyfin.ok ? S.studio.jellyfin.waiting ? `Jellyfin: ${plural(S.studio.jellyfin.waiting, 'Film wird', 'Filme werden')} noch übertragen.` : 'Jellyfin: alle Filme sind übertragen.' : `Jellyfin: Freigabe nicht erreichbar${S.studio.jellyfin.error ? ` (${esc(S.studio.jellyfin.error)})` : ''}. Filme werden nachgereicht.`}</p>` : ''}
  ${S.films.map(f => `<div class="saved"><video controls preload="metadata" playsinline src="filme/${f.file}"></video><div class="row"><a class="btn file" href="filme/${f.file}?laden=1" download="${esc(f.name)}">Herunterladen</a><button class="link" data-filmdel="${f.id}">Löschen</button><span class="small soft">${esc(f.name)}, ${nf(f.mb)} MB</span></div></div>`).join('')}</section>`;
function openClip(id) {
  const f = S.clips.find(x => x.id === id), d = $('#sheet'); if (!f) return; d.className = 'light';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><video class="full" controls autoplay playsinline poster="filme/${f.poster}" src="filme/${f.file}"></video><div class="body"><p><span class="sign stadt">${esc(f.label)}</span></p>${f.alt ? `<div class="chips"><button data-v="${f.file}" aria-pressed="true">Hochkant</button><button data-v="${f.alt}" aria-pressed="false">Quer</button></div>` : ''}
    <div class="row"><a class="btn main file" style="text-decoration:none" href="filme/${f.file}?laden=1" download="${esc(f.name)}">Herunterladen</a><button class="btn" data-again>Neu erstellen</button><button class="link" data-delclip>Löschen</button></div><p class="small soft">${mmss(f.secs)} min, ${nf(f.mb)} MB, erstellt am ${D(f.created, {day: 'numeric', month: 'long'})}${f.shared ? '. Auch in Jellyfin.' : ''}</p><p class="small" role="status"></p></div>`;
  d.querySelector('.x').onclick = () => d.close(); d.addEventListener('close', () => d.querySelector('video')?.pause(), {once: true});
  d.querySelectorAll('[data-v]').forEach(b => b.onclick = () => { d.querySelectorAll('[data-v]').forEach(x => x.setAttribute('aria-pressed', x === b)); const v = d.querySelector('video'); v.removeAttribute('poster'); v.src = 'filme/' + b.dataset.v; v.play().catch(() => {}); const a = d.querySelector('a[download]'); a.href = `filme/${b.dataset.v}?laden=1`; a.download = b.dataset.v === f.alt ? f.name.replace('.mp4', ' quer.mp4') : f.name; });
  d.querySelector('[data-again]').onclick = () => { d.close(); checkFilm(f.key); };
  d.querySelector('[data-delclip]').onclick = async e => { if (e.target.textContent === 'Löschen') { e.target.textContent = f.shared ? 'Hier und in Jellyfin löschen?' : 'Wirklich löschen?'; return; } try { await api('film/' + id, {method: 'DELETE'}); await reload(); d.close(); } catch { say(d, 'Der Film ließ sich nicht löschen.'); } };
  d.showModal();
}
async function makeFilm(key, answer = 'ja') { try { await api('studio', {method: 'POST', body: JSON.stringify({key, answer})}); await reload(); } catch { alert('Das hat nicht geklappt. Prüft die Verbindung.'); } }
const tripClip = id => S.clips.find(f => f.key.startsWith('reise:') && Math.abs(f.key.slice(6) - id.slice(5)) < 3600);
function filmMenu() {
  const d = $('#sheet'), wide = innerWidth > innerHeight; d.className = '';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>Jahresfilm</h2>
    <label>Format<select data-f><option value="hoch" ${wide ? '' : 'selected'}>Hochkant, fürs Handy</option><option value="quer" ${wide ? 'selected' : ''}>Quer, für den Fernseher</option></select></label>
    <label>Länge<select data-l><option value="">Kurz, die Höhepunkte</option><option value="1">Lang, mit mehr Reisen und Fotos</option></select></label>
    <label>Musik von diesem Gerät (optional)<input type="file" accept="audio/*" data-m></label>
    <button class="btn main" data-go>Film starten</button><p class="small" role="status"></p></div>`;
  d.querySelector('.x').onclick = () => d.close();
  d.querySelector('[data-go]').onclick = async () => {
    const v = k => d.querySelector(`[data-${k}]`), file = v('m').files[0], music = file ? new Audio(URL.createObjectURL(file)) : null, format = v('f').value, long = !!v('l').value; v('go').disabled = true; say(d, 'Karten werden gezeichnet …');
    try {
      shapes ||= await Promise.all(['states', 'europe'].map(f => fetch(`static/${f}.json`).then(r => r.json())));
      const film = await Film.build({S, tracks, shapes, img, format, long, compare: compare(), progress: (p, t) => say(d, `${Math.round(p * 100)} %, ${t}`)});
      d.close(); filmPlay(film, music);
    } catch (e) { console.error(e); say(d, 'Der Film ließ sich nicht erstellen. Versucht es noch einmal.'); v('go').disabled = false; }
  };
  d.showModal();
}
function filmPlay(film, music) {
  const o = document.createElement('dialog'); o.className = 'cinema'; const can = Film.videoType();
  o.innerHTML = `<canvas></canvas><div class="bar"><input type="range" min="0" max="1000" value="0" aria-label="Stelle im Film"><div class="row"><button class="btn main" data-p>Anhalten</button>${can ? '<button class="btn" data-r>Als Video speichern</button>' : ''}<button class="btn" data-c>Schließen</button></div><p class="small" role="status"></p></div>`;
  document.body.append(o); o.showModal();
  const pl = new Film.Player(film, o.querySelector('canvas'), music), bar = o.querySelector('input'), p = o.querySelector('[data-p]'), r = o.querySelector('[data-r]'); let busy = false;
  const run = async () => { p.textContent = 'Anhalten'; o.classList.add('run'); const end = await pl.play(); if (!busy) { p.textContent = end ? 'Noch einmal' : 'Weiter'; o.classList.remove('run'); } };
  pl.onframe = t => { bar.value = t / film.duration * 1000; if (busy) say(o, `Aufnahme läuft, noch ${Math.ceil(film.duration - t)} Sekunden. Lasst diese Seite offen.`); };
  p.onclick = () => pl.on ? pl.pause() : run(); bar.oninput = () => { if (busy) return; pl.pause(); pl.seek(bar.value / 1000 * film.duration); };
  o.querySelector('canvas').onclick = () => { if (!busy) p.onclick(); };
  const hide = () => { if (document.hidden && pl.on) pl.pause(); }; document.addEventListener('visibilitychange', hide);
  o.onclose = () => { pl.pause(); document.removeEventListener('visibilitychange', hide); o.remove(); }; o.querySelector('[data-c]').onclick = () => o.close();
  if (r) r.onclick = async () => {
    busy = true; pl.pause(); p.disabled = r.disabled = bar.disabled = true; o.classList.remove('run');
    try {
      const b = await pl.record();
      if (!b) say(o, 'Aufnahme abgebrochen. Während der Aufnahme muss die Seite sichtbar bleiben.');
      else if (o.isConnected) {
        const id = Array.from(crypto.getRandomValues(new Uint8Array(8)), x => x.toString(16).padStart(2, '0')).join(''), PART = 4 << 20, n = Math.ceil(b.size / PART), ext = b.type.includes('mp4') ? 'mp4' : 'webm';
        for (let i = 0; i < n; i++) { say(o, `Video wird gespeichert, ${Math.round(i / n * 100)} %`); await api(`film?${new URLSearchParams({id, teil: i, von: n, art: ext, year: S.year, name: `Reisejahr ${S.year}${film.H > film.W ? ' hochkant' : ' quer'}.${ext}`})}`, {method: 'POST', body: b.slice(i * PART, (i + 1) * PART)}); }
        await load('keep'); render(false); say(o, 'Gespeichert. Ihr findet das Video im Rückblick.');
      }
    } catch (e) { console.error(e); say(o, 'Das Video ließ sich nicht speichern. Der Film läuft trotzdem.'); }
    busy = false; p.disabled = r.disabled = bar.disabled = false; p.textContent = 'Noch einmal';
  };
  run();
}

function tripView(id) {
  const t = S.trips.find(x => x.id === id);
  if (!t) return '<p class="empty">Diese Reise gibt es nicht (mehr).</p>';
  const ev = [...t.moves.map(([p, s]) => tracks.features.find(f => f.properties.who === p && f.properties.start === s)).filter(Boolean).map(f => ({s: f.properties.start, f: f.properties})),
    ...t.stays.map(([s, e, p]) => ({s, e, p: place(p)})).filter(x => x.p && !x.p.hidden)].sort((a, b) => a.s - b.s);
  const seen = [], days = {};
  for (const e of ev) {
    if (e.p) { const l = seen.find(x => x.p === e.p && e.s <= x.e + 900); if (l) { l.e = Math.max(l.e, e.e); continue; } } seen.push(e);
    (days[iso(e.s)] ??= []).push(e);
  }
  for (const p of t.photos) if (p.ts) days[iso(p.ts)] ??= [];
  const wx = Object.fromEntries(t.days.map(d => [d.day, d.weather]));
  return `<section>${pic(t, `<span class="sign stadt big">${esc(t.title)}</span>`, 'hero')}${credit(t)}</section>
    <section class="lead"><p>${span(t)}, ${nf(t.km)} km${t.nights ? ', ' + plural(t.nights, 'Nacht', 'Nächte') : ''}. Weitester Punkt: ${nf(t.far)} km von zu Hause.</p>${t.note ? `<p>${esc(t.note)}</p>` : ''}
    ${kidRow(t.id, t.kids)}
    ${tripClip(t.id) ? `<div class="clips solo">${clipCard(tripClip(t.id))}</div>` : S.studio?.job?.key.startsWith('reise:') ? jobLine() : S.studio?.can && !S.preview ? `<div><button class="btn" data-make="reise:${t.id.slice(5)}">Film zur Reise erstellen</button></div>` : ''}
    <div class="row">${pickButton()}<button class="btn" data-edit="${t.id}">Reise bearbeiten</button></div></section>
    ${t.photos.some(p => !p.ts) ? wall(t.photos.filter(p => !p.ts)) : ''}
    ${Object.entries(days).sort().map(([d, l]) => `<section class="day"><div class="dayhead"><h3>${D(noon(d), {weekday: 'long', day: 'numeric', month: 'long'})}</h3>${weather(wx[d])}</div>${wall(t.photos.filter(p => p.ts && iso(p.ts) === d).sort((a, b) => a.ts - b.ts))}${l.map(e => e.p
      ? `<div class="step stop"><time>${time(e.s)}</time><div><button class="place" data-place="${e.p.id}">${e.p.img && e.p.kind === 'sehenswert' ? pic(e.p, sign(e.p)) : sign(e.p)}</button><span class="small soft">bis ${D(e.e, {weekday: 'short'})} ${time(e.e)}</span></div></div>`
      : `<div class="step"><time>${time(e.s)}</time><div><select data-mode="${esc(e.f.id)}" aria-label="Verkehrsmittel">${Object.entries(MODES).map(([k, v]) => `<option value="${k}" ${k === e.f.mode ? 'selected' : ''}>${v}</option>`).join('')}</select><br><span class="small soft">${e.f.km.toLocaleString('de-DE')} km in ${dur(e.f.end - e.f.start)}</span></div></div>`).join('')}</section>`).join('')}
    ${t.days.some(d => d.weather) ? '<p class="credit">Wetterdaten: <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a>, CC BY 4.0</p>' : ''}`;
}
const iso = t => { const d = new Date(t * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const noon = d => new Date(d + 'T12:00').getTime() / 1000;
const wall = l => l.length ? `<div class="wall">${l.map(f => `<button data-photo="${f.id}" aria-label="Foto ansehen"><img src="${img(f.thumb || f.file)}" alt="" loading="lazy"></button>`).join('')}</div>` : '';
const pickButton = () => `<label class="btn main file">Fotos hinzufügen<input type="file" accept="image/*" multiple data-pick hidden></label>`;

// Kinder: gedrückt = dabei, gestrichelt = noch offen
const kidRow = (id, k) => S.kids.length ? `<div class="row kids"><span>Kinder dabei?</span>${S.kids.map(n => `<button class="kid ${k[n] == null ? 'open' : ''}" data-kid="${esc(n)}" data-ref="${id}" aria-pressed="${k[n] === true}">${esc(n)}</button>`).join('')}</div>` : '';
const question = q => { const n = S.kids; return `<section class="notice ask"><p><b>${esc(q.title)}</b>, ${dm(q.start)}: Waren die Kinder dabei?</p><div class="row">
  <button class="btn main" data-ask="${q.id}" data-with="${esc(JSON.stringify(n))}">${n.length > 1 ? (n.length === 2 ? 'Beide' : 'Alle') : 'Ja'}</button>${n.length > 1 ? n.map(x => `<button class="btn" data-ask="${q.id}" data-with="${esc(JSON.stringify([x]))}">Nur ${esc(x)}</button>`).join('') : ''}<button class="btn" data-ask="${q.id}" data-with="[]">Nein</button></div></section>`; };

function badgeView() {
  const got = S.badges.filter(b => b.level), open = S.badges.filter(b => !b.level);
  const card = b => `<div class="badge">${nail(b)}<b>${b.title}</b><span class="small soft">${b.level ? LEVEL[b.level] + ', ' : ''}${nf(b.n)} ${b.next ? `von ${nf(b.next)} ` : ''}${b.unit}</span></div>`;
  const a = S.area, on = a ? a.items.filter(i => i.on).length : 0;
  return `<section class="lead"><h1>Abzeichen</h1><p>${got.length ? `${plural(got.length, 'Stocknagel', 'Stocknägel')} am Wanderstock. ` : 'Euer Wanderstock ist noch leer. '}Gezählt wird über alle Jahre.</p></section>
    ${got.length ? `<div class="badges">${got.map(card).join('')}</div>` : ''}
    ${a ? `<section><h2>${esc(a.title)}: ${on} von ${a.items.length}</h2><div class="names">${a.items.map(i => `<span class="sign ${i.on ? 'stadt' : 'off'}">${esc(i.name)}</span>`).join('')}</div></section>` : ''}
    ${S.records.length ? `<section><h2>Eure Rekorde</h2><ul class="modes">${S.records.map(r => `<li><span>${r.title}</span><button class="link" style="padding:0" data-fly="${r.lon},${r.lat}">${esc(r.name || 'auf der Karte')}</button></li>`).join('')}</ul></section>` : ''}
    ${open.length ? `<section><h2>Noch zu holen</h2><div class="badges" style="margin-top:14px">${open.map(card).join('')}</div></section>` : ''}`;
}
function firstsView() {
  const l = S.firsts.filter(f => !child || f.child === child), sure = l.filter(f => f.sure), maybe = l.filter(f => !f.sure);
  const card = f => `<article class="first">${f.img ? `<div class="pic"><img src="${img(f.img)}" alt="" loading="lazy"></div>` : ''}<div><h3>${esc(f.title)}</h3><p>${esc(f.child)}${f.age ? ` mit ${f.age}` : ''}</p>
    <p class="small soft">${D(f.ts, {day: 'numeric', month: 'long', year: 'numeric'})}${f.place ? ', ' + esc(f.place) : ''}</p>
    ${f.sure ? `<button class="link small" data-first="${esc(f.key)}" data-status="nein">Entfernen</button>` : `<div class="row"><button class="btn main" data-first="${esc(f.key)}" data-status="ja">Stimmt</button><button class="btn" data-first="${esc(f.key)}" data-status="nein">War schon früher</button></div>`}</div></article>`;
  return `<section class="lead"><h1>Erste Male</h1><p>Die App schlägt vor, ihr entscheidet.</p><div><button class="btn" data-newfirst>Eigenes erstes Mal eintragen</button></div></section>
    ${S.kids.length > 1 ? `<div class="chips"><button data-child="" aria-pressed="${!child}">Alle</button>${S.kids.map(k => `<button data-child="${esc(k)}" aria-pressed="${child === k}">${esc(k)}</button>`).join('')}</div>` : ''}
    ${maybe.length ? `<section><h2>War das ein erstes Mal?</h2><div class="firsts">${maybe.map(card).join('')}</div></section>` : ''}
    ${sure.length ? `<section><h2>Festgehalten</h2><div class="firsts">${sure.map(card).join('')}</div></section>` : ''}
    ${l.length ? '' : '<p class="empty">Noch nichts. Vorschläge kommen, sobald die Kinder irgendwo dabei waren.</p>'}`;
}
const span2 = n => n.von ? n.bis && n.bis !== n.von ? `${dm(noon(n.von))} bis ${dm(noon(n.bis))} ${n.bis.slice(0, 4)}` : `${dm(noon(n.von))} ${n.von.slice(0, 4)}` : '';
function notesView() {
  const card = n => `<li><div><b>${esc(n.kind === 'person' ? [n.name, n.rel && (n.name ? `(${n.rel})` : n.rel)].filter(Boolean).join(' ') || n.text : n.text)}</b><br><span class="small soft">${[n.where && (n.kind === 'person' ? 'wohnt in ' : '') + n.where, n.kind === 'person' && n.text && (n.name || n.rel) ? `„${n.text}“` : '', span2(n)].filter(Boolean).map(esc).join(', ') || 'überall'}</span></div><button class="link" data-note="${n.id}">Ändern</button></li>`;
  return `<section class="lead"><h1>Notizbuch</h1><p>Was ihr hier eintragt, macht aus Fotos kleine Geschichten: wer wo wohnt, was ein Ort bedeutet, welcher Anlass es war.</p><div class="row"><button class="btn main" data-note="person">Person</button><button class="btn" data-note="ort">Ort</button><button class="btn" data-note="anlass">Anlass</button></div></section>
    ${S.notes.length ? `<ul class="modes">${S.notes.map(card).join('')}</ul>` : '<p class="empty">Noch leer. Beispiel: In Bamberg wohnt „Oma Inge“, die Großmutter der Kinder.</p>'}`;
}
function editNote(ref, where) {
  const n = S.notes.find(x => String(x.id) === String(ref)) || {kind: ref, place: where}, k = n.kind, d = $('#sheet'); d.className = '';
  const towns = S.places.filter(p => p.kind === 'stadt'), rest = S.places.filter(p => p.kind !== 'stadt' && !p.hidden), opt = p => `<option value="${p.id}" ${p.id === n.place ? 'selected' : ''}>${esc(p.name)}${p.kind !== 'stadt' && p.town && p.town !== p.name ? ', ' + esc(p.town) : ''}</option>`;
  const lost = n.place && !S.places.some(p => p.id === n.place) ? `<option value="${n.place}" selected>${esc(n.where || 'Bisheriger Ort')}</option>` : '';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>${{person: 'Wer wohnt dort?', ort: 'Was ist besonders an dem Ort?', anlass: 'Welcher Anlass?'}[k]}</h2>
    ${k === 'person' ? `<label>So nennt ihr sie oder ihn<input type="text" data-n maxlength="60" value="${esc(n.name)}" placeholder="Uroma Erna"></label>
      <label>Für die Kinder ist das<select data-r><option value="">Keine Angabe</option>${S.relations.map(r => `<option ${r === n.rel ? 'selected' : ''}>${r}</option>`).join('')}</select></label>` : ''}
    <label>${k === 'anlass' ? 'Wo? (optional)' : 'Wo?'}<select data-w>${k === 'anlass' ? '<option value="">Überall</option>' : ''}${lost}<optgroup label="Orte">${towns.map(opt).join('')}</optgroup><optgroup label="Genaue Stelle">${rest.map(opt).join('')}</optgroup></select></label>
    ${k === 'anlass' ? `<label>Von<input type="date" data-a value="${n.von || iso(S.now)}"></label><label>Bis<input type="date" data-b value="${n.bis || n.von || iso(S.now)}"></label>` : ''}
    <label>${{person: 'Eigener Satz (optional)', ort: 'Satz fürs Foto', anlass: 'Satz fürs Foto'}[k]}<input type="text" data-t maxlength="140" value="${esc(n.text)}" placeholder="${{person: 'Kaffeeklatsch bei Uroma', ort: 'Hier haben wir uns verlobt', anlass: 'Uromas 90. Geburtstag'}[k]}"></label>
    <div class="row"><button class="btn main" data-save>Speichern</button>${n.id ? '<button class="link" data-rm>Löschen</button>' : ''}</div><p class="small" role="status"></p></div>`;
  const v = x => d.querySelector(`[data-${x}]`)?.value || null; d.querySelector('.x').onclick = () => d.close();
  d.querySelector('[data-save]').onclick = async () => {
    if (k === 'person' ? !(v('n') || v('r') || v('t')) : !v('t')) return say(d, k === 'person' ? 'Tragt einen Namen ein oder wählt, wer es ist.' : 'Schreibt einen kurzen Satz.');
    if (k !== 'anlass' && !v('w')) return say(d, 'Wählt einen Ort.');
    if (k === 'anlass' && v('b') < v('a')) return say(d, 'Das Ende liegt vor dem Anfang.');
    try { await api('notiz', {method: 'POST', body: JSON.stringify({id: n.id, kind: k, place: v('w'), name: v('n'), rel: v('r'), text: v('t'), von: v('a'), bis: v('b')})}); await reload(); d.close(); } catch { say(d, 'Nicht gespeichert. Prüft die Verbindung.'); }
  };
  const rm = d.querySelector('[data-rm]'); if (rm) rm.onclick = async () => { if (rm.textContent === 'Löschen') { rm.textContent = 'Wirklich löschen?'; return; } try { await api('notiz/' + n.id, {method: 'DELETE'}); await reload(); d.close(); } catch { say(d, 'Nicht gelöscht. Prüft die Verbindung.'); } };
  if (!d.open) d.showModal(); d.scrollTop = 0;
}
const hostCard = h => `<section class="notice ask"><p><b>${plural(h.nights, 'Nacht', 'Nächte')} in ${esc(h.city || h.name)}</b>: Bei wem wart ihr? Mit einem Eintrag bekommen eure Fotos passende Texte.</p><div class="row"><button class="btn main" data-note="person" data-where="${h.town || h.place}">Person eintragen</button><button class="btn" data-note="ort" data-where="${h.place}">Etwas anderes</button><button class="link" data-nonote="${h.place}">Nichts Besonderes</button></div></section>`;
function newFirst() {
  const d = $('#sheet'); d.className = '';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>Erstes Mal eintragen</h2>
    <label>Wer?<select data-c>${S.kids.map(k => `<option>${esc(k)}</option>`).join('')}</select></label><label>Was?<input type="text" data-t maxlength="120" placeholder="Zum ersten Mal Eis gegessen"></label>
    <label>Wann?<input type="date" data-d value="${iso(S.now)}" max="${iso(S.now)}"></label>
    <label>Wo? (zeigt dessen Bild)<select data-o><option value="">Ohne Ort</option>${shown().slice(0, 60).map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></label>
    <button class="btn main" data-save>Eintragen</button><p class="small" role="status"></p></div>`;
  d.querySelector('.x').onclick = () => d.close(); const v = k => d.querySelector(`[data-${k}]`).value;
  d.querySelector('[data-save]').onclick = () => v('t').trim() ? post(d, {id: 'first', add: {child: v('c'), title: v('t'), day: v('d'), owner: v('o') || null}}, () => d.close()) : say(d, 'Schreibt kurz auf, was passiert ist.');
  d.showModal();
}
function weatherStory() {
  const d = S.trips.flatMap(t => t.days.filter(x => x.weather?.max != null).map(x => ({...x.weather, day: x.day, t}))); if (d.length < 2) return '';
  const hot = d.reduce((a, b) => b.max > a.max ? b : a), cold = d.reduce((a, b) => b.min < a.min ? b : a), g = n => `${Math.round(n)} Grad`.replace('-', '−');
  const line = (x, n) => `${g(n)}, ${dm(noon(x.day))}, <a href="#${x.t.id}" style="color:inherit">${esc(x.t.title)}</a>`;
  return `<section><h2>Reisewetter</h2><ul class="modes"><li><span>Wärmster Tag</span><span>${line(hot, hot.max)}</span></li><li><span>Kälteste Nacht</span><span>${line(cold, cold.min)}</span></li><li><span>Trockene Reisetage</span><span>${d.filter(x => (x.rain || 0) < 1).length} von ${d.length}</span></li></ul><p class="credit" style="margin-top:8px">Open-Meteo.com, CC BY 4.0</p></section>`;
}

// Fotos zuordnen und hochladen
async function importPhotos(files) {
  const d = $('#sheet'); d.className = ''; let stopIt = false;
  const show = h => { d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px">${h}</div>`; d.querySelector('.x').onclick = () => { stopIt = true; d.close(); }; };
  show(`<h2>${plural(files.length, 'Foto wird', 'Fotos werden')} gelesen …</h2>`); if (!d.open) d.showModal();
  const info = []; for (const f of files) info.push(await photoInfo(f));
  let from = mem.get('phone', S.people[0]?.id), plan;
  const WHY = {zuhause: 'zu Hause aufgenommen', vorher: S.preview ? 'älter als die Vorschau' : 'vor dem Start aufgenommen', doppelt: 'schon vorhanden', ohne_datum: 'ohne Aufnahmedatum', unklar: 'ohne passenden Standort'};
  const review = async () => {
    try { plan = await api('plan', {method: 'POST', body: JSON.stringify({items: info, who: from})}); } catch { show('<h2>Keine Verbindung zur App</h2><p>Versucht es gleich noch einmal.</p>'); return; }
    const n = plan.filter(p => p.owner).length, g = {}, w = {};
    for (const p of plan) if (p.owner) g[p.label] = (g[p.label] || 0) + 1; else w[p.why] = (w[p.why] || 0) + 1;
    show(`<h2>${n ? `${plural(n, 'Foto passt', 'Fotos passen')} zu euren Wegen` : 'Kein Foto passt zu euren Wegen'}</h2>
      ${S.preview && n ? '<p class="notice">Ihr seid noch in der Vorschau. Diese Fotos verschwinden am Starttag aus der Ansicht.</p>' : ''}
      ${S.people.length > 1 ? `<label>Von wessen Handy?<select data-from>${S.people.map(p => `<option value="${esc(p.id)}" ${p.id === from ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>` : ''}
      ${n ? `<ul class="modes">${Object.entries(g).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><span>${esc(k)}</span><span>${v}</span></li>`).join('')}</ul>` : ''}
      ${Object.keys(w).length ? `<div><h3>Bleiben draußen</h3>${Object.entries(w).map(([k, v]) => `<p>${v} ${WHY[k]}</p>`).join('')}${w.ohne_datum || w.unklar ? '<p class="small soft">Ohne Datum oder Standort? Öffnet den passenden Ort und fügt das Foto dort hinzu.</p>' : ''}</div>` : ''}
      <div class="row">${n ? `<button class="btn main" data-go>${plural(n, 'Foto', 'Fotos')} hochladen</button>` : ''}<button class="btn" data-no>Abbrechen</button></div>`);
    d.querySelector('[data-no]').onclick = () => d.close();
    const s = d.querySelector('[data-from]'); if (s) s.onchange = () => { from = s.value; mem.set('phone', from); review(); };
    const go = d.querySelector('[data-go]'); if (go) go.onclick = async () => {
      show(`<h2>Fotos werden hochgeladen</h2><progress max="${n}" value="0"></progress><p class="small" role="status">Lasst diese Seite so lange offen.</p>`);
      let ok = 0, bad = 0;
      for (let i = 0; i < files.length && !stopIt; i++) if (plan[i].owner) {
        try { await upload(files[i], {id: plan[i].owner, ts: plan[i].ts, lon: plan[i].lon, lat: plan[i].lat, src: info[i].src}); ok++; } catch (e) { console.warn(e); bad++; }
        const b = d.querySelector('progress'); if (b) b.value = ok + bad;
      }
      await reload();
      if (!stopIt) { show(`<h2>${plural(ok, 'Foto', 'Fotos')} hinzugefügt</h2>${bad ? `<p>${bad} ließen sich nicht lesen oder hochladen. JPEG, PNG und WebP funktionieren überall.</p>` : ''}<div class="row">${S.asks?.length ? '<button class="btn main" data-film2>Weiter zum Film</button>' : ''}<button class="btn ${S.asks?.length ? '' : 'main'}" data-ok>Fertig</button></div>`); d.querySelector('[data-ok]').onclick = () => d.close(); const w = d.querySelector('[data-film2]'); if (w) w.onclick = () => { d.close(); location.hash = 'start'; }; }
    };
  };
  await review();
}
async function upload(file, meta) {
  const p = new URLSearchParams(Object.entries(meta).filter(([, v]) => v != null));
  const r = await api('photo?' + p, {method: 'POST', body: await shrink(file, 1800, .82)});
  try { await api(`photo/${r.id}/klein`, {method: 'POST', body: await shrink(file, 480, .76)}); } catch { /* Vorschaubild ist verzichtbar */ }
}
function openPhoto(id) {
  const r = route(), trip = S.trips.find(t => t.id === r), all = (trip ? [...trip.photos].filter(p => p.ts) : [...S.photos]).sort((a, b) => a.ts - b.ts);
  let i = all.findIndex(p => p.id === id); if (i < 0) { all.push(S.photos.find(p => p.id === id) || S.places.flatMap(p => p.photos).concat(S.trips.flatMap(t => t.photos)).find(p => p.id === id)); i = all.length - 1; }
  const d = $('#sheet'); d.className = 'light';
  const show = () => {
    const f = all[i], p = place(f.owner), near = S.places.filter(x => !x.hidden && (x.id === f.owner || f.ts && x.visits.some(v => v.start - 43200 < f.ts && f.ts < v.end + 43200)));
    d.innerHTML = `<button class="x" aria-label="Schließen">×</button><img class="full" src="${img(f.file)}" alt=""><div class="body">
      <p>${p ? sign(p) + ' ' : ''}${f.ts ? D(f.ts, {weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'}) : ''}</p>
      <div class="row"><button class="btn" data-prev ${i ? '' : 'disabled'}>Zurück</button><button class="btn" data-next ${i < all.length - 1 ? '' : 'disabled'}>Weiter</button><button class="btn" data-star aria-pressed="${!!f.star}">${f.star ? 'Ist Titelbild' : 'Als Titelbild'}</button></div>
      <label>Text im Film<input type="text" data-cap maxlength="140" value="${esc(f.text)}" placeholder="Ohne Text"></label><div class="row"><button class="btn" data-capsave>Text speichern</button>${f.caption != null ? '<button class="link" data-capauto>Vorschlag der App nehmen</button>' : ''}</div>
      <label>Gehört zu<select data-own><option value="frei" ${f.owner === 'frei' ? 'selected' : ''}>Unterwegs</option>${near.map(x => `<option value="${x.id}" ${x.id === f.owner ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}${near.some(x => x.id === f.owner) || f.owner === 'frei' ? '' : `<option value="${f.owner}" selected>Diese Reise</option>`}</select></label>
      <div><button class="link" data-del="${f.id}">Löschen</button></div><p class="small" role="status"></p></div>`;
    d.querySelector('.x').onclick = () => d.close();
    d.querySelector('[data-prev]').onclick = () => { i--; show(); }; d.querySelector('[data-next]').onclick = () => { i++; show(); };
    d.querySelector('[data-capsave]').onclick = () => { const s = d.querySelector('[data-cap]').value.trim(), c = s === (f.auto || '') ? null : s; post(d, {id: 'photo:' + f.id, caption: c}, () => { f.caption = c; f.text = c ?? f.auto; show(); say(d, 'Text gespeichert.'); }); };
    const ca = d.querySelector('[data-capauto]'); if (ca) ca.onclick = () => post(d, {id: 'photo:' + f.id, caption: null}, () => { f.caption = null; f.text = f.auto; show(); });
    d.querySelector('[data-star]').onclick = () => post(d, {id: 'photo:' + f.id, star: !f.star}, () => { f.star = !f.star; show(); });
    d.querySelector('[data-own]').onchange = e => { const o = e.target.value; post(d, {id: 'photo:' + f.id, owner: o}, () => { f.owner = o; show(); }); };
    d.querySelector('[data-del]').onclick = async e => {
      if (e.target.textContent === 'Löschen') { e.target.textContent = 'Wirklich löschen?'; return; }
      try { await api('photo/' + f.id, {method: 'DELETE'}); all.splice(i, 1); await reload(); if (!all.length) d.close(); else { i = Math.min(i, all.length - 1); show(); } } catch { say(d, 'Das Foto ließ sich nicht löschen.'); }
    };
  };
  show(); if (!d.open) d.showModal();
  let x0 = null; d.ontouchstart = e => { x0 = e.target.classList.contains('full') ? e.touches[0].clientX : null; };
  d.ontouchend = e => { if (x0 == null || d.className !== 'light') return; const k = e.changedTouches[0].clientX - x0; if (k > 60 && i) { i--; show(); } if (k < -60 && i < all.length - 1) { i++; show(); } };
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
  const d = $('#sheet'), v = [...p.visits].reverse(); d.className = '';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button>${pic(p, sign(p, true))}<div class="body">
    ${credit(p)}${p.town && p.town !== p.name ? `<p class="soft">${esc(p.town)}</p>` : ''}${p.text ? `<p>${esc(p.text)}</p><p class="credit">Text: Wikipedia, CC BY-SA 4.0</p>` : ''}
    <div><h3>${plural(v.length, 'Besuch', 'Besuche')}</h3>${v.slice(0, 6).map(x => `<p>${D(x.start, {weekday: 'short', day: 'numeric', month: 'long'})}, ${time(x.start)} <span class="soft">für ${dur(x.end - x.start)}</span></p>${x.kids && p.kind !== 'alltag' ? kidRow(x.id, x.kids) : ''}`).join('')}${v.length > 6 ? `<p class="soft">und ${v.length - 6} weitere</p>` : ''}</div>
    ${shots(p)}
    <div class="row"><label class="btn main" style="display:inline-flex;align-items:center;cursor:pointer">Foto hinzufügen<input type="file" accept="image/*" multiple hidden></label><button class="btn" data-go>Auf der Karte zeigen</button></div>
    ${p.id.startsWith('place:') ? `${p.nearby.length ? `<label>Was habt ihr hier besucht?<select data-sight><option value="">Bitte wählen</option>${p.nearby.map(n => `<option ${n === p.name ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>` : ''}
    <label>Name<input type="text" data-name maxlength="80" value="${esc(p.name)}"></label>
    <div class="row"><button class="btn" data-note="person" data-where="${id}">Hier wohnt jemand</button><button class="btn" data-note="ort" data-where="${id}">Notiz zum Ort</button></div>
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
  const t = S.trips.find(x => x.id === id), d = $('#sheet'); d.className = '';
  d.innerHTML = `<button class="x" aria-label="Schließen">×</button><div class="body" style="padding-top:28px"><h2>Reise bearbeiten</h2>
    <label>Titel<input type="text" data-title maxlength="80" value="${esc(t.title)}"></label><label>Notiz<textarea data-note rows="4" maxlength="500">${esc(t.note)}</textarea></label>${shots(t)}
    <div class="row"><button class="btn main" data-save>Speichern</button><label class="btn" style="display:inline-flex;align-items:center;cursor:pointer">Foto hinzufügen<input type="file" accept="image/*" multiple hidden></label></div><p class="small" role="status"></p></div>`;
  wire(d, id, () => editTrip(id));
  d.querySelector('[data-save]').onclick = () => post(d, {id, title: d.querySelector('[data-title]').value === t.title ? undefined : d.querySelector('[data-title]').value, note: d.querySelector('[data-note]').value}, () => d.close());
  if (!d.open) d.showModal();
}
const shots = x => x.photos.length ? `<div class="shots">${x.photos.slice(0, 30).map(p => `<figure><img src="${img(p.thumb || p.file)}" alt=""><button data-del="${p.id}">Löschen</button></figure>`).join('')}</div>` : '';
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
    try { for (const f of files) { say(d, `Foto ${++n} von ${files.length} wird hochgeladen …`); const x = await photoInfo(f), [pl] = await api('plan', {method: 'POST', body: JSON.stringify({items: [{...x, src: null}], who})}); await upload(f, {id, src: x.src, ts: pl.ts, lon: pl.lon, lat: pl.lat}); } await reload(); again(); }
    catch { say(d, `Foto ${n} ließ sich nicht hochladen. JPEG, PNG und WebP funktionieren überall.`); }
  };
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-who],[data-place],[data-filter],[data-year],[data-edit],[data-fly],[data-photo],[data-part],[data-child],[data-kid],[data-ask],[data-first],[data-newfirst],[data-film],[data-filmdel],[data-clip],[data-make],[data-nomusic],[data-yes],[data-later],[data-never],[data-goto],[data-note],[data-nonote]'); if (!b) return;
  const x = b.dataset;
  if (x.kid) { const on = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', on); b.classList.remove('open'); send({id: x.ref, kid: x.kid, present: on}); return; }
  if (b.closest('dialog') && !x.note) return;
  if (x.note) { if (b.closest('dialog')) $('#sheet').close(); editNote(x.note, x.where); return; }
  if (x.nonote) { b.disabled = true; api('notiz', {method: 'POST', body: JSON.stringify({kind: 'nix', place: x.nonote})}).then(reload); return; }
  if (x.clip) openClip(+x.clip);
  else if (x.make !== undefined) checkFilm(x.make || $('[data-period]').value);
  else if (x.yes) { b.disabled = true; makeFilm(x.yes); }
  else if (x.later) { b.disabled = true; makeFilm(x.later, 'spaeter'); }
  else if (x.never) { if (b.textContent === 'Kein Film') { b.textContent = 'Wirklich keinen?'; return; } makeFilm(x.never, 'nein'); }
  else if (x.goto) part = x.goto;
  else if (x.nomusic !== undefined) api('musik', {method: 'POST', body: ''}).then(reload);
  else if (x.film !== undefined) filmMenu();
  else if (x.filmdel) { if (b.textContent === 'Löschen') { b.textContent = 'Wirklich löschen?'; return; } api('film/' + x.filmdel, {method: 'DELETE'}).then(reload).catch(() => { b.textContent = 'Löschen'; }); }
  else if (x.photo) openPhoto(+x.photo);
  else if (x.part) { part = x.part; render(false); }
  else if (x.child !== undefined) { child = x.child; render(false); }
  else if (x.newfirst !== undefined) newFirst();
  else if (x.first) { b.disabled = true; send({id: 'first', key: x.first, status: x.status}); }
  else if (x.ask) { const w = JSON.parse(x.with); b.disabled = true; send(...S.kids.map(k => ({id: x.ask, kid: k, present: w.includes(k)}))); }
  else if (x.who) { who = x.who; mem.set('who', who); load(true); }
  else if (x.place) openPlace(x.place);
  else if (x.filter) { filter = x.filter; render(false); }
  else if (x.year) { year = +x.year; load(true); }
  else if (x.edit) editTrip(x.edit);
  else if (x.fly) { M.fly(...x.fly.split(',').map(Number), 10); scrollTo({top: 0, behavior: 'smooth'}); }
});
async function send(...list) { try { for (const b of list) await api('edit', {method: 'POST', body: JSON.stringify(b)}); } catch { alert('Nicht gespeichert. Prüft die Verbindung.'); } await load('keep'); if (!$('#sheet').open) render(false); }
document.addEventListener('change', async e => { if (e.target.dataset.pick !== undefined) { const f = [...e.target.files]; e.target.value = ''; if (f.length) importPhotos(f); return; } if (e.target.dataset.music !== undefined) { const f = e.target.files[0]; if (!f) return; if (f.size > 24e6) { alert('Die Datei ist zu groß. Bis 24 MB sind möglich.'); return; } try { await api('musik', {method: 'POST', body: f}); await reload(); } catch { alert('Diese Datei wird nicht erkannt. MP3, M4A, OGG, FLAC und WAV gehen.'); } return; } const m = e.target.dataset.mode; if (m) { await api('edit', {method: 'POST', body: JSON.stringify({id: m, mode: e.target.value})}); reload(); } });
$('#t-heat').onclick = e => e.target.setAttribute('aria-pressed', M.toggle('heat'));
$('#t-foto').onclick = e => e.target.setAttribute('aria-pressed', M.toggle('fotos'));
$('#t-3d').onclick = e => e.target.setAttribute('aria-pressed', M.toggle('three'));
$('#t-look').onclick = () => { lookMode = {auto: 'hell', hell: 'dunkel', dunkel: 'auto'}[lookMode]; mem.set('look', lookMode); paintLook(); };
$('#t-fit').onclick = () => { const c = tracks?.features.flatMap(f => f.geometry.coordinates); c?.length ? M.fit(c) : overview(); };
addEventListener('hashchange', () => { if (!S) return; render(); (matchMedia('(min-width:900px)').matches ? $('#panel') : window).scrollTo({top: 0}); });
addEventListener('visibilitychange', () => { if (!document.hidden && S) load(); });
setInterval(() => { if (!document.hidden && S) load().catch(() => {}); }, 60000);
setInterval(() => { if (!document.hidden && S?.studio && (S.studio.job || S.studio.waiting) && ['rueckblick', 'start'].includes(route()) && !$('#sheet').open) load('keep').catch(() => {}); }, 8000);
load().catch(e => { console.error(e); $('#view').innerHTML = '<p class="empty">Die App antwortet nicht. Ladet die Seite neu.</p>'; });
