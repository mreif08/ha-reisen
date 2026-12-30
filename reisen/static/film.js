// Jahresfilm: wird Bild für Bild auf eine Zeichenfläche gemalt, live abgespielt und auf Wunsch aufgenommen.
import * as gl from './lib/maplibre-gl.mjs';
import {DARK, mapStyle} from './style.js';
import {nail, LEVEL} from './art.js';

const BG = '#0b1530', INK = '#edf2ff', SOFT = '#a9b8dc', GOLD = '#ffd800', CON = '"Barlow Condensed","DIN Condensed",sans-serif', TXT = 'Barlow,sans-serif', FADE = .55;
const noon = d => new Date(d + 'T12:00').getTime() / 1000;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ease = x => 1 - (1 - clamp(x)) ** 3, io = x => { x = clamp(x); return x * x * (3 - 2 * x); };
const pop = x => { x = clamp(x); return x === 0 ? 0 : 1 + 1.9 * (x - 1) ** 3 + .9 * (x - 1) ** 2; };
const nf = n => Math.round(n).toLocaleString('de-DE');
const date = (t, o = {day: 'numeric', month: 'long'}) => new Date(t * 1000).toLocaleDateString('de-DE', o);
const many = (n, a, b) => `${nf(n)} ${n === 1 ? a : b}`;

function text(c, s, x, y, size, {color = INK, font = CON, weight = 600, align = 'left', max = 1e4, lines = 3, lh = 1.12, alpha = 1} = {}) {
  c.save(); c.globalAlpha *= clamp(alpha); c.font = `${weight} ${size}px ${font}`; c.fillStyle = color; c.textAlign = align; c.textBaseline = 'alphabetic';
  const widest = Math.max(...String(s).split(/\s+/).map(w => c.measureText(w).width)); if (widest > max) { size *= max / widest; c.font = `${weight} ${size}px ${font}`; }
  const out = []; let l = '';
  for (const w of String(s).split(/\s+/)) { const t = l ? l + ' ' + w : w; if (l && c.measureText(t).width > max) { out.push(l); l = w; } else l = t; }
  out.push(l); if (out.length > lines) { out.length = lines; out[lines - 1] += ' …'; }
  out.forEach((t, i) => c.fillText(t, x, y + i * size * lh)); c.restore(); return out.length * size * lh;
}
const STYLE = {stadt: [GOLD, '#000'], sehenswert: ['#7a4619', '#fff'], alltag: ['#fff', '#10251f']};
function signSize(c, s, size) { c.font = `600 ${size}px ${CON}`; return {w: c.measureText(s).width + size * 1.1, h: size * 1.62}; }
function sign(c, s, x, y, size, {kind = 'stadt', scale = 1, rot = 0, align = 'left', max = 1e4} = {}) {
  if (scale <= 0) return 0;
  c.save(); let {w, h} = signSize(c, s, size); while (w > max && size > 14) { size *= .93; ({w, h} = signSize(c, s, size)); }
  const cx = align === 'center' ? x : x + w / 2; c.translate(cx, y + h / 2); c.rotate(rot); c.scale(scale, scale);
  const [a, b] = STYLE[kind] || STYLE.alltag, r = size * .24; c.shadowColor = '#0009'; c.shadowBlur = size * .5; c.shadowOffsetY = size * .12;
  c.fillStyle = a; c.beginPath(); c.roundRect(-w / 2, -h / 2, w, h, r); c.fill(); c.shadowColor = 'transparent';
  c.strokeStyle = b; c.lineWidth = size * .075; const g = size * .11; c.beginPath(); c.roundRect(-w / 2 + g, -h / 2 + g, w - 2 * g, h - 2 * g, r * .7); c.stroke();
  c.fillStyle = b; c.font = `600 ${size}px ${CON}`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(s, 0, size * .05); c.restore(); return w;
}
function cover(c, im, x, y, w, h, zoom = 1, dx = 0, dy = 0) {
  if (!im) { c.fillStyle = '#152348'; c.fillRect(x, y, w, h); return; }
  const k = Math.max(w / im.width, h / im.height) * zoom, iw = im.width * k, ih = im.height * k;
  c.save(); c.beginPath(); c.rect(x, y, w, h); c.clip(); c.drawImage(im, x + (w - iw) / 2 + dx * (iw - w) / 2, y + (h - ih) / 2 + dy * (ih - h) / 2, iw, ih); c.restore();
}
// Hochkantfoto im Querformat (und umgekehrt) nicht beschneiden, sondern vor unscharfem Hintergrund zeigen
function photo(c, im, W, H, t, dir) {
  if (!im) { c.fillStyle = BG; c.fillRect(0, 0, W, H); return; }
  const fit = Math.min(W / im.width, H / im.height), fill = Math.max(W / im.width, H / im.height), z = 1.02 + .07 * t;
  if (fill / fit < 1.45) { cover(c, im, 0, 0, W, H, z, dir * (t - .5) * .7, 0); return; }
  c.drawImage(im.blur, -W * .05, -H * .05, W * 1.1, H * 1.1); c.fillStyle = '#060c1e88'; c.fillRect(0, 0, W, H);
  const k = Math.min(fit * 1.28, fill), w = Math.min(W, im.width * k), h = Math.min(H, im.height * k);
  cover(c, im, (W - w) / 2, (H - h) / 2 - (H > W ? H * .03 : 0), w, h, z, dir * (t - .5) * .5, 0);
}
function shade(c, W, H, top = .3, bottom = .45) {
  for (const [y, h, a, b] of [[0, H * top, .72, 0], [H * (1 - bottom), H * bottom, 0, .82]]) { if (!h) continue; const g = c.createLinearGradient(0, y, 0, y + h); g.addColorStop(0, `rgba(6,12,30,${a})`); g.addColorStop(1, `rgba(6,12,30,${b})`); c.fillStyle = g; c.fillRect(0, y, W, h); }
}

// Bildunterschrift: Schild, Text und Datum stapeln sich von unten nach oben
function caption(c, W, H, M, t, {label, line, foot}) {
  const tall = H > W; let y = H - (tall ? 100 : 48);
  if (foot) text(c, foot, M, y, tall ? 42 : 40, {font: TXT, weight: 400, alpha: (t - .5) * 3, max: W - 2 * M, lines: 1});
  y -= tall ? 72 : 62;
  if (line) {
    const size = tall ? 74 : 70; c.save(); c.font = `600 ${size}px ${CON}`; let n = 1, l = ''; for (const w of line.split(/\s+/)) { const q = l ? l + ' ' + w : w; if (l && c.measureText(q).width > W - 2 * M) { n++; l = w; } else l = q; } c.restore(); n = Math.min(n, 3);
    c.save(); c.shadowColor = '#000b'; c.shadowBlur = 18; text(c, line, M + (1 - ease((t - .25) / .5)) * 40, y - (n - 1) * size * 1.12, size, {max: W - 2 * M, lines: 3, alpha: (t - .25) * 3}); c.restore();
    y -= n * size * 1.12 + 22;
  }
  if (label) sign(c, label.name, M, y - (tall ? 82 : 78), line ? 50 : 62, {kind: label.kind, scale: pop((t - .2) / .45), max: W - 2 * M});
}

async function bitmap(src, max = 1300) {
  const r = await fetch(src); if (!r.ok) throw new Error(src);
  const b = await r.blob(), full = await createImageBitmap(b), k = Math.min(1, max / Math.max(full.width, full.height));
  const cv = Object.assign(document.createElement('canvas'), {width: Math.round(full.width * k), height: Math.round(full.height * k)});
  cv.getContext('2d').drawImage(full, 0, 0, cv.width, cv.height); full.close();
  const s = Object.assign(document.createElement('canvas'), {width: 24, height: 24}); s.getContext('2d').drawImage(cv, 0, 0, 24, 24);   // winzig = weichgezeichnet
  cv.blur = s; return cv;
}
const svgImage = async s => { const i = new Image(); i.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(s); await i.decode(); return i; };
function nailSvg(b) {
  const [m, d] = {1: ['#b87a45', '#4f2c0f'], 2: ['#c6cfd6', '#39444d'], 3: ['#ecbd34', '#523b00']}[b.level];
  return nail(b).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="496" ').replace(/(<svg[^>]*>)/, `$1<style>.plate{fill:${m};stroke:${d};stroke-width:2}.rim{fill:none;stroke:${d};stroke-width:1.6}.pin2{fill:${d}}.glyph{fill:none;stroke:${d};stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round}</style>`);
}

// Kartenausschnitte vorab als Standbilder holen: so ruckelt später nichts, auch bei langsamem Netz
class Atlas {
  constructor(W, H) {
    this.k = 2; this.W = W; this.H = H;
    this.el = Object.assign(document.createElement('div'), {style: `position:fixed;left:-${W}px;top:0;width:${W / 2}px;height:${H / 2}px;pointer-events:none`}); document.body.append(this.el);
    try { this.map = new gl.Map({container: this.el, style: mapStyle(DARK), pixelRatio: 2, interactive: false, attributionControl: false, fadeDuration: 0, center: [11, 50], zoom: 5, canvasContextAttributes: {preserveDrawingBuffer: true}}); this.map.on('error', () => {}); }
    catch { this.map = null; }
  }
  async shot(coords, maxZoom = 11.5) {
    const b = [Infinity, Infinity, -Infinity, -Infinity]; for (const [x, y] of coords) { b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y); b[2] = Math.max(b[2], x); b[3] = Math.max(b[3], y); }
    const tall = this.H > this.W, pad = tall ? {top: 210, bottom: 190, left: 60, right: 60} : {top: 90, bottom: 90, left: 330, right: 80};
    if (this.map) {
      this.map.fitBounds([[b[0], b[1]], [b[2], b[3]]], {padding: pad, maxZoom, duration: 0});
      await new Promise(ok => { const t = setTimeout(ok, 9000), done = () => { clearTimeout(t); ok(); }; this.map.once('idle', done); this.map.triggerRepaint(); });
      const blob = await new Promise(ok => this.map.getCanvas().toBlob(ok, 'image/jpeg', .9));
      const im = blob && await createImageBitmap(blob); this.good ||= this.map.areTilesLoaded() && this.map.isSourceLoaded('omt') && this.map.queryRenderedFeatures().length > 0;
      return {im: blob, size: im && (im.close(), true), to: coords.map(q => { const p = this.map.project([q[0], q[1]]); return [p.x * 2, p.y * 2]; })};
    }
    const k = Math.cos((b[1] + b[3]) / 2 * Math.PI / 180), w = this.W - 2 * (pad.left + pad.right), h = this.H - 2 * (pad.top + pad.bottom), s = Math.min(w / Math.max((b[2] - b[0]) * k, .01), h / Math.max(b[3] - b[1], .01));
    const ox = pad.left * 2 + (w - (b[2] - b[0]) * k * s) / 2, oy = pad.top * 2 + (h - (b[3] - b[1]) * s) / 2;
    return {im: null, to: coords.map(q => [ox + (q[0] - b[0]) * k * s, oy + (b[3] - q[1]) * s])};
  }
  close() { this.map?.remove(); this.el.remove(); }
}
// Linienzüge bis zum Anteil f zeichnen
function lines(c, paths, f, color, width, head) {
  const len = paths.map(p => { let s = 0; for (let i = 1; i < p.xy.length; i++) s += Math.hypot(p.xy[i][0] - p.xy[i - 1][0], p.xy[i][1] - p.xy[i - 1][1]); return s; });
  let left = len.reduce((a, b) => a + b, 0) * f, tip = null; c.save(); c.lineCap = c.lineJoin = 'round';
  const seg = [];
  for (const p of paths) {
    if (left <= 0) break; const pts = [p.xy[0]];
    for (let i = 1; i < p.xy.length && left > 0; i++) { const a = p.xy[i - 1], b = p.xy[i], d = Math.hypot(b[0] - a[0], b[1] - a[1]), k = d ? Math.min(1, left / d) : 1; pts.push([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]); left -= d; }
    seg.push({pts, air: p.air}); tip = pts.at(-1);
  }
  for (const [w, al] of [[width * 4.5, .16], [width * 2.3, .3], [width, 1]]) for (const s of seg) {
    c.globalAlpha = al; c.strokeStyle = color; c.lineWidth = w; c.setLineDash(s.air && al === 1 ? [width * 2.5, width * 2.5] : []); c.beginPath(); s.pts.forEach((q, i) => i ? c.lineTo(...q) : c.moveTo(...q)); c.stroke();
  }
  c.globalAlpha = 1; if (tip && head) { c.fillStyle = '#fff'; c.shadowColor = color; c.shadowBlur = width * 5; c.beginPath(); c.arc(...tip, width * 1.7, 0, 7); c.fill(); }
  c.restore();
}

export function compare(S) {
  const s = S.stats, rad = x => x * Math.PI / 180, dist = (a, b) => 12742 * Math.asin(Math.sqrt(Math.sin(rad(b[1] - a[1]) / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(rad(b[0] - a[0]) / 2) ** 2));
  const goals = [['Berlin', 13.4, 52.52], ['Wien', 16.37, 48.21], ['Paris', 2.35, 48.86], ['Rom', 12.5, 41.9], ['Barcelona', 2.17, 41.39], ['Athen', 23.73, 37.98], ['Lissabon', -9.14, 38.72], ['Reykjavík', -21.94, 64.15], ['Teneriffa', -16.5, 28.3], ['New York', -74, 40.71], ['Kapstadt', 18.42, -33.92], ['Tokio', 139.7, 35.68], ['Sydney', 151.2, -33.87]].map(g => [g[0], dist(S.home, [g[1], g[2]])]).sort((a, b) => a[1] - b[1]);
  const g = goals.filter(x => x[1] <= s.km).pop();
  return s.km > 40075 ? `${(s.km / 40075).toLocaleString('de-DE', {maximumFractionDigits: 1})}-mal um die Erde` : g ? `So weit wie die Luftlinie von zu Hause nach ${g[0]}` : 'Der Anfang ist gemacht';
}

export async function build({S, tracks, shapes, img, format, long, progress, compare}) {
  const W = format === 'quer' ? 1920 : 1080, H = format === 'quer' ? 1080 : 1920, tall = H > W, M = tall ? 80 : 110, scenes = [], credits = new Set(), kind = S.period?.kind || 'jahr', one = kind === 'reise', part = one || kind === 'monat';
  const from = S.period?.a ?? (S.preview ? 0 : new Date(S.year, 0, 1) / 1000), to = S.period?.b ?? new Date(S.year + 1, 0, 1) / 1000;
  await Promise.all(['600 60px "Barlow Condensed"', '400 40px Barlow', '600 40px Barlow'].map(f => document.fonts.load(f)));
  const add = (dur, draw, load) => scenes.push({dur, draw, load});
  const feats = [...tracks.features].sort((a, b) => a.properties.start - b.properties.start), byId = new Map(feats.map(f => [f.properties.id, f]));
  // Reisen nach Gewicht auswählen, gezeigt wird in zeitlicher Folge
  const trips = [...S.trips].sort((a, b) => (b.nights * 3 + b.photos.length + b.far / 80) - (a.nights * 3 + a.photos.length + a.far / 80)).slice(0, long ? 14 : 6).sort((a, b) => a.start - b.start);
  const spread = (l, n) => { if (l.length <= n) return l; const stars = l.filter(p => p.star).slice(0, n), rest = l.filter(p => !stars.includes(p)), k = n - stars.length; return [...stars, ...Array.from({length: k}, (_, i) => rest[Math.floor((i + .5) * rest.length / k)])].sort((a, b) => (a.ts || 0) - (b.ts || 0)); };
  const placeOf = id => S.places.find(p => p.id === id), note = x => { if (x?.img && x.credit) credits.add(x.credit.replace(', Wikimedia Commons', '')); };
  const lazy = src => { const a = {im: null}, load = async () => { a.im ||= await bitmap(src).catch(() => null); }; load.free = () => { a.im = null; }; return {a, load}; };
  const atlas = new Atlas(W, H), steps = trips.length + 3; let step = 0; const tick = t => progress?.(++step / steps, t);
  const back = c => { c.fillStyle = BG; c.fillRect(0, 0, W, H); };
  try {
    // Gesamtkarte
    const all = feats.filter(f => f.geometry.coordinates.length > 1); let total = null;
    if (all.length) {
      const flat = [S.home, ...all.flatMap(f => f.geometry.coordinates)], s = await atlas.shot(flat, 10); let i = 1;
      total = {...s, paths: all.map(f => { const n = f.geometry.coordinates.length, xy = s.to.slice(i, i + n); i += n; return {xy, air: f.properties.mode === 'flug', km: f.properties.km, t: f.properties.start}; }), home: s.to[0]};
    }
    tick('Karten werden gezeichnet');
    const mapLoad = s => { const a = {im: null}, load = async () => { if (s.im && !a.im) a.im = await createImageBitmap(s.im).catch(() => null); }; load.free = () => { a.im?.close?.(); a.im = null; }; return {a, load}; };
    // Vorspann
    const heroSrc = S.photos.find(p => p.star) || S.photos[0], heroTrip = S.trips.find(t => t.img), hero = heroSrc ? img(heroSrc.file) : heroTrip ? img(heroTrip.img) : null, h = hero && lazy(hero);
    if (!heroSrc) note(heroTrip);
    const t0 = S.trips[0], big = one ? S.period.label : kind === 'monat' ? S.period.label.split(' ')[0] : kind === 'vorschau' ? 'Vorschau' : String(S.year), probe0 = document.createElement('canvas').getContext('2d');
    let bs = tall ? 300 : 280; while (signSize(probe0, big, bs).w > W - 2 * M && bs > 60) bs *= .94;
    const under = one ? (date(from) === date(to) ? date(from, {day: 'numeric', month: 'long', year: 'numeric'}) : `${date(from)} bis ${date(to, {day: 'numeric', month: 'long', year: 'numeric'})}`) : kind === 'monat' ? S.period.label.split(' ')[1] : kind === 'vorschau' ? 'So wird euer Film' : 'Unser Reisejahr';
    add(3.8, (c, t, p) => {
      back(c); if (h?.a.im) { photo(c, h.a.im, W, H, p, 1); c.fillStyle = '#060c1ea8'; c.fillRect(0, 0, W, H); }
      const y = H * .5; c.fillStyle = '#7d8886'; const drop = (1 - ease(t / .7)) * -H * .6; c.fillRect(W / 2 - 9, y + drop, 18, H);
      sign(c, big, W / 2, y + 236 - bs * 1.62 + drop, bs, {align: 'center'});
      sign(c, under, W / 2, y + 262 + drop, tall ? 92 : 88, {align: 'center', kind: 'alltag', scale: pop((t - .7) / .5), max: W - 2 * M});
    }, h?.load);
    // Alle Wege
    if (total && !one) {
      const m = mapLoad(total), km = S.stats.km;
      add(long ? 7.5 : 6, (c, t, p) => {
        back(c); if (m.a.im) c.drawImage(m.a.im, 0, 0, W, H); shade(c, W, H, .32, .3); const f = io((p - .06) / .76); lines(c, total.paths, f, '#ffb13d', 5.5, f < 1);
        text(c, `${nf(km * f)} km`, tall ? W / 2 : M, tall ? 230 : 200, tall ? 190 : 170, {align: tall ? 'center' : 'left'});
        text(c, compare, tall ? W / 2 : M, tall ? 300 : 270, 44, {font: TXT, weight: 400, color: SOFT, align: tall ? 'center' : 'left', alpha: (p - .72) * 8, max: tall ? W - 160 : 560});
      }, m.load);
    }
    // Reisen
    for (const t of trips) {
      const fs = t.moves.map(m => byId.get(m.join('|'))).filter(f => f && f.geometry.coordinates.length > 1).sort((a, b) => a.properties.start - b.properties.start);
      if (fs.length) {
        const s = await atlas.shot(fs.flatMap(f => f.geometry.coordinates)); let i = 0; const m = mapLoad(s);
        const paths = fs.map(f => { const n = f.geometry.coordinates.length, xy = s.to.slice(i, i + n); i += n; return {xy, air: f.properties.mode === 'flug'}; });
        const wx = t.days.map(d => d.weather).filter(w => w?.max != null), warm = wx.length ? Math.max(...wx.map(w => w.max)) : null;
        const sub = [date(t.start) === date(t.end) ? date(t.start) : `${date(t.start)} bis ${date(t.end)}`, `${t.nights ? many(t.nights, 'Nacht', 'Nächte') + ', ' : ''}${nf(t.km)} km${warm != null ? `, bis ${Math.round(warm)} Grad`.replace('-', '−') : ''}`]; if (t.why) sub.push(t.why);
        const stops = [...new Set(t.places)].map(placeOf).filter(p => p && p.kind === 'sehenswert' && !p.hidden).slice(0, tall ? 4 : 5);
        add(long ? 4.6 : 3.8, (c, tt, p) => {
          back(c); if (m.a.im) { const z = 1 + .05 * p; c.save(); c.translate(W / 2, H / 2); c.scale(z, z); c.translate(-W / 2, -H / 2); c.drawImage(m.a.im, 0, 0, W, H); lines(c, paths, io((p - .08) / .7), '#ffb13d', 8, p < .8); c.restore(); }
          shade(c, W, H, .36, .34); sign(c, t.title, M, tall ? 130 : 110, tall ? 118 : 104, {scale: pop((tt - .15) / .5), max: tall ? W - 2 * M : 640});
          sub.forEach((s, k) => text(c, s, M, (tall ? 400 : 350) + k * 62, 48, {font: TXT, weight: k ? 400 : 600, alpha: (tt - .5 - k * .15) * 3}));
          let y = H - (tall ? 190 : 130); stops.forEach((s, k) => { sign(c, s.name, M, y, 46, {kind: 'sehenswert', scale: pop((tt - 1.1 - k * .25) / .4), max: tall ? W - 2 * M : 620}); y -= 92; });
        }, m.load);
      }
      tick(t.title);
      let pics = spread(t.photos, one ? 18 : long ? 5 : 2).map(f => ({src: img(f.file), label: placeOf(f.owner), ts: f.ts, line: f.text}));
      if (!pics.length) { const seen = new Set(), fall = [...t.places.map(placeOf).filter(p => p?.img && p.kind === 'sehenswert' && !p.hidden), t].filter(x => x.img && !seen.has(x.img) && seen.add(x.img)).slice(0, one ? 5 : long ? 3 : 1); fall.forEach(note); pics = fall.map(x => ({src: img(x.img), label: x === t ? {name: t.title, kind: 'stadt'} : x})); }
      pics.forEach((f, k) => { const l = lazy(f.src); add(long ? 3 : 2.6, (c, tt, p) => {
        photo(c, l.a.im, W, H, p, k % 2 ? -1 : 1); shade(c, W, H, 0, f.line || f.text ? .5 : .3);
        const named = f.label && !['ort', 'alltag'].includes(f.label.kind) && pics[k - 1]?.label !== f.label;
        const w = f.ts && t.days.find(d => date(noon(d.day)) === date(f.ts))?.weather; caption(c, W, H, M, tt, {label: named && f.label, line: f.line, foot: f.ts && `${date(f.ts, {weekday: 'long', day: 'numeric', month: 'long'})}${w?.max != null ? `, ${Math.round(w.max)} Grad`.replace('-', '−') : ''}`});
      }, l.load); });
    }
    // Ausflüge ohne Reise
    const inTrip = new Set(S.trips.flatMap(t => t.photos.map(p => p.id)));
    if (!one) spread(S.photos.filter(p => !inTrip.has(p.id)).sort((a, b) => a.ts - b.ts), kind === 'monat' ? 10 : long ? 8 : 3).forEach((f, k) => { const l = lazy(img(f.file)), p0 = placeOf(f.owner); add(long ? 3 : 2.6, (c, tt, p) => {
      photo(c, l.a.im, W, H, p, k % 2 ? -1 : 1); shade(c, W, H, 0, f.line || f.text ? .5 : .3); caption(c, W, H, M, tt, {label: p0 && p0.kind !== 'ort' && p0, line: f.text, foot: date(f.ts, {weekday: 'long', day: 'numeric', month: 'long'})}); }, l.load); });
    // Schilderwald
    const seen = new Set(), names = S.places.filter(p => !p.hidden && ['stadt', 'sehenswert'].includes(p.kind) && !seen.has(p.name) && seen.add(p.name)).sort((a, b) => a.visits[0].start - b.visits[0].start);
    if (names.length > 1) {
      const n = names.slice(-(long ? 34 : 22)), size = n.length > 24 ? 50 : n.length > 12 ? 60 : 78, probe = document.createElement('canvas').getContext('2d'), rows = []; let row = [], w = 0;
      for (const p of n) { const q = Math.min(signSize(probe, p.name, size).w, W - 2 * M); if (w + q > W - 2 * M && row.length) { rows.push({row, w}); row = []; w = 0; } row.push({p, q}); w += q + 24; } rows.push({row, w});
      const top = Math.max(tall ? 480 : 330, (H - rows.length * size * 2) / 2 + 120), dur = 2.4 + Math.min(4.5, n.length * .17);
      add(dur, (c, t) => {
        back(c); text(c, `${many(S.stats.towns, 'Ort', 'Orte')}${S.stats.sights ? `, ${many(S.stats.sights, 'Sehenswürdigkeit', 'Sehenswürdigkeiten')}` : ''}`, W / 2, tall ? 270 : 180, tall ? 100 : 104, {align: 'center', max: W - 2 * M, alpha: t * 3});
        let k = 0; rows.forEach((r, i) => { let x = (W - r.w + 24) / 2; for (const {p, q} of r.row) { sign(c, p.name, x, top + i * size * 2, size, {kind: p.kind, scale: pop((t - .35 - k * .15) / .4), rot: ((k * 37) % 7 - 3) * .007, max: W - 2 * M}); x += q + 24; k++; } });
      });
    }
    // Rubbelkarte
    const [st] = shapes, got = part ? S.fresh.states : S.regions.states, vb = st.viewBox.split(' ').map(Number);
    if (got.length) {
      const ps = st.items.map(i => ({on: got.indexOf(i.id), id: i.id, name: i.name, p: new Path2D(i.d)})), k = Math.min((tall ? W - 160 : 760) / vb[2], (tall ? 1180 : H - 160) / vb[3]), ox = tall ? (W - vb[2] * k) / 2 : W - vb[2] * k - 160, oy = tall ? 520 : (H - vb[3] * k) / 2;
      add(3.6 + got.length * .16, (c, t) => {
        back(c); const x = tall ? W / 2 : M, al = tall ? 'center' : 'left'; text(c, part ? many(got.length, 'neues Bundesland', 'neue Bundesländer') : many(got.length, 'Bundesland', 'Bundesländer'), x, tall ? 250 : 480, tall ? 130 : 118, {align: al, max: tall ? W : 860, alpha: t * 3});
        text(c, part ? got.map(i => st.items.find(s => s.id === i)?.name).join(', ') : S.regions.countries.length > 1 ? `und ${many(S.regions.countries.length, 'Land', 'Länder')}` : 'freigerubbelt', x, tall ? 340 : 560, 60, {font: TXT, weight: 400, color: SOFT, align: al, alpha: (t - .4) * 3});
        c.save(); c.translate(ox, oy); c.scale(k, k); c.lineWidth = 1.4; for (const s of ps) { const a = s.on < 0 ? 0 : clamp((t - .5 - s.on * .18) * 3); c.fillStyle = part && s.on < 0 && S.regions.states.includes(s.id) ? '#7a6a14' : '#1b2b57'; c.fill(s.p); if (a) { c.globalAlpha = a; c.fillStyle = GOLD; c.fill(s.p); c.globalAlpha = 1; } c.strokeStyle = BG; c.stroke(s.p); } c.restore();
      });
    }
    // Erste Male
    const firsts = new Map();   // dasselbe erste Mal zweier Kinder teilt sich ein Bild
    for (const f of S.firsts.filter(f => f.sure && f.ts >= from - 43200 && f.ts < to + 43200).sort((a, b) => a.ts - b.ts)) { const k = f.title + date(f.ts); if (firsts.has(k)) firsts.get(k).kids.push(f); else firsts.set(k, {...f, kids: [f]}); }
    for (const f of [...firsts.values()].slice(0, long ? 12 : 4)) {
      const l = f.img && lazy(img(f.img)); if (f.img && !f.own) note(S.places.find(p => p.id === f.owner));
      add(3.2, (c, t, p) => { back(c); if (l?.a.im) photo(c, l.a.im, W, H, p, 1); shade(c, W, H, .2, .6); const y = H - (tall ? 520 : 290);
        text(c, f.title, M, y, tall ? 110 : 100, {max: W - 2 * M, lines: 3, alpha: (t - .2) * 3}); text(c, `${f.kids.map(k => `${k.child}${k.age ? ` mit ${k.age}` : ''}`).join(', ')}. ${date(f.ts)}`, M, H - (tall ? 170 : 60), tall ? 46 : 48, {font: TXT, weight: 400, alpha: (t - .5) * 3, max: W - 2 * M, lines: 3}); }, l?.load);
    }
    // Abzeichen am Wanderstock
    const badges = (part ? S.fresh.badges : S.badges).filter(b => b.level).slice(0, tall ? 9 : 10);
    if (badges.length) {
      const pics = await Promise.all(badges.map(b => svgImage(nailSvg(b)).catch(() => null))), col = tall ? 3 : 5, nr = Math.ceil(badges.length / col), bw = tall ? 230 : 210, bh = bw * 1.24, gx = (W - 2 * M) / col, gy = tall ? 430 : 400, y0 = Math.max(tall ? 440 : 270, (H - nr * gy) / 2 + 90);
      add(2.6 + badges.length * .32, (c, t) => {
        back(c); text(c, part ? (badges.length > 1 ? 'Neue Abzeichen' : 'Neues Abzeichen') : `${badges.length} Abzeichen gesammelt`, W / 2, tall ? 260 : 170, tall ? 104 : 108, {align: 'center', max: W - 2 * M, alpha: t * 3});
        c.fillStyle = '#6b4a2b'; for (let r = 0; r < nr; r++) c.fillRect(0, y0 + r * gy + bh * .42, W * ease((t - .2 - r * .2) / .7), 26);
        badges.forEach((b, i) => { const r = Math.floor(i / col), n = Math.min(col, badges.length - r * col), x = W / 2 + (i % col - (n - 1) / 2) * gx, y = y0 + r * gy + bh / 2, s = pop((t - .7 - i * .3) / .35); if (s <= 0 || !pics[i]) return;
          c.save(); c.translate(x, y); c.scale(s, s); c.shadowColor = '#000a'; c.shadowBlur = 24; c.shadowOffsetY = 8; c.drawImage(pics[i], -bw / 2, -bh / 2, bw, bh); c.restore();
          text(c, b.title, x, y0 + r * gy + bh + 46, 38, {font: TXT, align: 'center', alpha: (t - .8 - i * .3) * 4}); text(c, LEVEL[b.level], x, y0 + r * gy + bh + 86, 32, {font: TXT, weight: 400, color: SOFT, align: 'center', alpha: (t - .8 - i * .3) * 4}); });
      });
    }
    // Rekorde
    const dw = S.trips.flatMap(t => t.days.filter(d => d.weather?.max != null).map(d => ({...d.weather, t}))), rec = [];
    if (S.stats.far) rec.push([`${nf(S.stats.far.km)} km`, `am weitesten weg${S.stats.far.name ? `: ${S.stats.far.name}` : ''}`]);
    if (S.stats.nights) rec.push([many(S.stats.nights, 'Nacht', 'Nächte'), 'in fremden Betten']);
    if (dw.length > 1) { const a = dw.reduce((x, y) => y.max > x.max ? y : x), b = dw.reduce((x, y) => y.min < x.min ? y : x); rec.push([`${Math.round(a.max)} Grad`.replace('-', '−'), one ? 'am wärmsten Tag' : `am wärmsten Tag: ${a.t.title}`], [`${Math.round(b.min)} Grad`.replace('-', '−'), one ? 'in der kältesten Nacht' : `in der kältesten Nacht: ${b.t.title}`]); }
    if (S.stats.modes.flug) rec.push([`${nf(S.stats.modes.flug)} km`, 'davon in der Luft']);
    if (rec.length) add(2.2 + rec.length * .75, (c, t) => { back(c); const rows = tall ? rec.length : Math.ceil(rec.length / 2), gap = tall ? 270 : 300, y0 = (H - (rows - 1) * gap) / 2;
      rec.forEach(([a, b], i) => { const x = tall ? M : M + (i % 2) * (W / 2 - 40), y = y0 + (tall ? i : Math.floor(i / 2)) * gap, k = ease((t - .15 - i * .55) / .6); text(c, a, x + (1 - k) * 60, y, tall ? 150 : 140, {alpha: k, color: i % 2 ? '#58d3ff' : '#ffb13d'}); text(c, b, x + (1 - k) * 60, y + 62, 46, {font: TXT, weight: 400, alpha: k, max: tall ? W - 2 * M : W / 2 - 160, lines: 1}); }); });
    tick('Fotos werden vorbereitet');
    // Abspann: Mosaik und Bildnachweise
    const mos = spread(S.photos.filter(p => p.thumb), 12), thumbs = (await Promise.all(mos.map(p => bitmap(img(p.thumb), 480).catch(() => null)))).filter(Boolean), cr = [...credits];
    add(5.5, (c, t, p) => {
      back(c); if (thumbs.length > 3) { const col = tall ? 3 : 6, q = W / col, n = Math.ceil(H / q) * col; for (let i = 0; i < n; i++) { c.save(); c.globalAlpha *= clamp((t - i * .05) * 3); cover(c, thumbs[i % thumbs.length], i % col * q + 4, Math.floor(i / col) * q + 4, q - 8, q - 8, 1.05); c.restore(); } c.fillStyle = '#060c1ec0'; c.fillRect(0, 0, W, H); }
      sign(c, one ? 'Schön war’s!' : kind === 'monat' ? 'Bis zum nächsten Mal!' : kind === 'vorschau' ? `Bis ${S.year + 1}!` : `Auf nach ${S.year + 1}!`, W / 2, H * .4, tall ? 130 : 140, {align: 'center', scale: pop((t - .5) / .5), max: W - 2 * M});
      text(c, `${cr.length ? `Bilder: ${cr.join('; ')} (Wikimedia Commons). ` : ''}Karte: OpenFreeMap, © OpenMapTiles, © OpenStreetMap-Mitwirkende. Relief: Mapzen/AWS. Wetter: Open-Meteo.com, CC BY 4.0.`, W / 2, H * (tall ? .74 : .72), cr.length > 14 ? 20 : 26, {font: TXT, weight: 400, color: SOFT, align: 'center', max: W - 2 * M, lines: 14, lh: 1.35, alpha: (t - .8) * 2});
    });
    tick('Fertig');
  } finally { atlas.close(); }
  let at = 0; for (const s of scenes) { s.at = at; at += s.dur - FADE; }
  const duration = at + FADE;
  return {W, H, duration, scenes: scenes.length, maps: atlas.good,
    async ready(t) {
      for (const s of scenes) if (s.done && (s.at + s.dur < t - 1 || s.at > t + 9)) { s.load.free(); s.done = false; s.busy = null; }   // Speicher schonen
      const l = scenes.filter(s => s.load && s.at < t + 5 && s.at + s.dur > t); if (l.every(s => s.done)) return;
      await Promise.all(l.filter(s => s.at < t + 1.5 || !s.busy).map(s => s.busy ||= s.load().finally(() => { s.done = true; }))); },
    isReady: t => scenes.every(s => !s.load || s.done || s.at > t + .05 || s.at + s.dur < t),
    draw(c, t) {
      for (const s of scenes) { const l = t - s.at; if (l < 0 || l > s.dur) continue; c.save(); c.globalAlpha = s === scenes[0] ? 1 : clamp(l / FADE); s.draw(c, l, l / s.dur); c.restore(); }
      const end = clamp((duration - t) / .5); if (end < 1) { c.fillStyle = `rgba(0,0,0,${1 - end})`; c.fillRect(0, 0, W, H); }
    }};
}

const TYPES = ['video/mp4;codecs=avc1.640028,mp4a.40.2', 'video/mp4;codecs=avc1.42E01F,mp4a.40.2', 'video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'];
export const videoType = () => typeof MediaRecorder === 'undefined' || !HTMLCanvasElement.prototype.captureStream ? null : TYPES.find(t => MediaRecorder.isTypeSupported(t)) || null;

// Abspieler; record = true nimmt in Echtzeit auf und liefert am Ende die Videodatei
export class Player {
  constructor(film, canvas, music) { Object.assign(this, {film, canvas, t: 0, on: false}); canvas.width = film.W; canvas.height = film.H; this.c = canvas.getContext('2d'); this.music = music; if (music) music.loop = true; }
  async seek(t) { this.t = clamp(t, 0, this.film.duration - .01); await this.film.ready(this.t); this.film.draw(this.c, this.t); this.onframe?.(this.t); }
  volume() { if (this.gain) this.gain.gain.value = clamp((this.film.duration - this.t) / 2.5) * clamp(this.t / .8 + .15); else if (this.music) this.music.volume = clamp((this.film.duration - this.t) / 2.5); }
  async play() {
    if (this.on) return; if (this.t >= this.film.duration - .05) this.t = 0; this.on = true; await this.film.ready(this.t); this.music?.play().catch(() => {}); let last = performance.now();
    return new Promise(done => { const step = now => {
      if (!this.on) return done(false); const wait = !this.film.isReady(this.t); this.film.ready(this.t);
      if (wait) { if (this.rec?.state === 'recording') this.rec.pause(); } else { if (this.rec?.state === 'paused') this.rec.resume(); this.t += Math.min(.1, (now - last) / 1000); }
      last = now; this.film.draw(this.c, Math.min(this.t, this.film.duration - .01)); this.volume(); this.onframe?.(this.t);
      if (this.t >= this.film.duration) { this.pause(); return done(true); } requestAnimationFrame(step);
    }; requestAnimationFrame(step); });
  }
  pause() { this.on = false; this.music?.pause(); }
  async record() {
    const type = videoType(); if (!type) throw new Error('nicht unterstützt');
    this.pause(); if (this.music) this.music.currentTime = 0; await this.seek(0); const stream = this.canvas.captureStream(30);
    if (this.music) { const ac = this.ac ||= new AudioContext(); await ac.resume(); this.src ||= ac.createMediaElementSource(this.music); this.gain = ac.createGain(); const out = ac.createMediaStreamDestination(); this.src.disconnect(); this.src.connect(this.gain); this.gain.connect(out); out.stream.getAudioTracks().forEach(t => stream.addTrack(t)); }
    const parts = [], rec = this.rec = new MediaRecorder(stream, {mimeType: type, videoBitsPerSecond: 7e6, audioBitsPerSecond: 16e4}); rec.ondataavailable = e => e.data.size && parts.push(e.data);
    const stopped = new Promise(ok => { rec.onstop = ok; }); rec.start(1000); const ok = await this.play(); rec.stop(); await stopped; this.rec = null; stream.getTracks().forEach(t => t.stop());
    return ok ? new Blob(parts, {type: type.split(';')[0]}) : null;
  }
}
