import * as gl from './lib/maplibre-gl.mjs';
import {LIGHT, DARK, mapStyle} from './style.js';

const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const empty = {type: 'FeatureCollection', features: []};
let map, c = LIGHT, data = {tracks: empty, heat: empty}, ids = [], opt = {heat: false, three: false, fotos: true}, focus = null, markers = [], lives = [], onPlace;

const colors = () => ids.length ? ['match', ['get', 'who'], ...ids.flatMap((p, i) => [p, c.who[i % 3]]), c.who[0]] : c.who[0];

function layers() {
  map.addSource('tracks', {type: 'geojson', data: data.tracks});
  map.addSource('heat', {type: 'geojson', data: data.heat});
  map.addSource('run', {type: 'geojson', data: empty});
  const before = 'l-water', round = {'line-cap': 'round', 'line-join': 'round'};
  const ground = ['!=', ['get', 'mode'], 'flug'], w = k => ['interpolate', ['linear'], ['zoom'], 5, 1.6 * k, 10, 3 * k, 15, 6 * k];
  map.addLayer({id: 'heat', type: 'heatmap', source: 'heat', paint: {
    'heatmap-weight': ['interpolate', ['linear'], ['get', 'n'], 1, .25, 12, 1],
    'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 5, .35, 12, 1.3],
    'heatmap-radius': ['interpolate', ['exponential', 1.6], ['zoom'], 5, 5, 10, 13, 15, 40],
    'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, c.heat[0], .15, c.heat[1], .4, c.heat[2], .7, c.heat[3], 1, c.heat[4]]}}, before);
  if (c.glow) map.addLayer({id: 'glow', type: 'line', source: 'tracks', filter: ground, layout: round, paint: {'line-color': colors(), 'line-width': w(4.5), 'line-blur': w(4), 'line-opacity': c.glow}}, before);
  else map.addLayer({id: 'glow', type: 'line', source: 'tracks', filter: ground, layout: round, paint: {'line-color': '#fff', 'line-width': w(1.9), 'line-opacity': .9}}, before);
  map.addLayer({id: 'route', type: 'line', source: 'tracks', filter: ground, layout: round, paint: {'line-color': colors(), 'line-width': w(1)}}, before);
  map.addLayer({id: 'air', type: 'line', source: 'tracks', filter: ['==', ['get', 'mode'], 'flug'], layout: {'line-join': 'round'}, paint: {'line-color': colors(), 'line-width': w(.9), 'line-dasharray': [2, 1.6]}}, before);
  map.addLayer({id: 'run', type: 'line', source: 'run', layout: round, paint: {'line-color': c.who[0], 'line-width': w(1.7)}}, before);
  if (opt.three) map.setTerrain({source: 'dem', exaggeration: 1.6});
  apply();
}

function apply() {
  if (!map.getLayer('route')) return;
  map.setLayoutProperty('heat', 'visibility', opt.heat ? 'visible' : 'none');
  const on = focus ? ['in', ['get', 'id'], ['literal', focus]] : null;
  const o = (full, faint) => on ? ['case', on, full, faint] : full;
  const k = opt.heat && !focus ? 0 : 1;
  map.setPaintProperty('route', 'line-opacity', o(k, .15));
  map.setPaintProperty('air', 'line-opacity', o(k, .15));
  map.setPaintProperty('glow', 'line-opacity', o(k * (c.glow || .9), 0));
}

export const reduced = calm;
export function init(el, dark, home, pick) {
  c = dark ? DARK : LIGHT; onPlace = pick;
  map = new gl.Map({container: el, style: mapStyle(c), center: home, zoom: 8, maxPitch: 75, attributionControl: false, pitchWithRotate: true});
  map.addControl(new gl.AttributionControl({compact: true}), 'bottom-left');
  map.on('style.load', layers);
  map.on('moveend', declutter);
  map.on('error', e => console.warn('Karte:', e.error?.message));
  return map;
}
export function look(dark) { c = dark ? DARK : LIGHT; map.setStyle(mapStyle(c), {diff: false}); }
export function setData(tracks, heat, people) {
  ids = people;
  data = {tracks, heat: {type: 'FeatureCollection', features: heat.map(h => ({type: 'Feature', properties: {n: h[2]}, geometry: {type: 'Point', coordinates: [h[0], h[1]]}}))}};
  if (!map.getSource('tracks')) return;
  map.getSource('tracks').setData(data.tracks); map.getSource('heat').setData(data.heat);
  for (const l of ['route', 'air', ...(c.glow ? ['glow'] : [])]) map.setPaintProperty(l, 'line-color', colors());
  apply();
}
export function toggle(k) {
  opt[k] = !opt[k];
  if (k === 'fotos') { declutter(); return opt[k]; }
  if (k === 'three') {
    map.setTerrain(opt.three ? {source: 'dem', exaggeration: 1.6} : null);
    map.easeTo({pitch: opt.three ? 62 : 0, bearing: opt.three ? -18 : 0, duration: calm ? 0 : 1200});
  } else apply();
  return opt[k];
}
export function setFocus(list) { focus = list; if (map.getSource('run')) map.getSource('run').setData(empty); apply(); }
export const feature = id => data.tracks.features.find(f => f.properties.id === id);

export function setPlaces(places, photos, img, onPhoto) {
  markers.forEach(m => m.m.remove());
  const rank = {sehenswert: 0, stadt: 1, alltag: 3, ort: 4};
  markers = places.filter(p => !p.hidden && p.kind !== 'ort').sort((a, b) => rank[a.kind] - rank[b.kind] || b.visits.length - a.visits.length).map(p => {
    const el = document.createElement('button'); el.className = 'pin'; el.title = p.name; el.setAttribute('aria-label', p.name);
    if (p.kind === 'sehenswert' && p.img) { const b = document.createElement('span'); b.className = 'bubble'; b.style.backgroundImage = `url("${img(p.img)}")`; el.append(b); }
    else { const s = document.createElement('span'); s.className = 'sign ' + p.kind; s.textContent = p.name; const t = document.createElement('span'); t.className = 'post'; el.append(s, t); }
    el.onclick = e => { e.stopPropagation(); onPlace(p.id); };
    return {p, el, m: new gl.Marker({element: el, anchor: 'bottom'}).setLngLat([p.lon, p.lat]).addTo(map)};
  });
  let last = null;   // dicht beieinander aufgenommene Fotos nur einmal zeigen
  markers.push(...photos.filter(f => f.lon != null && !(last && Math.hypot(f.lon - last.lon, f.lat - last.lat) < .0004) && (last = f)).slice(0, 400).map(f => {
    const el = document.createElement('button'); el.className = 'pin shot'; el.setAttribute('aria-label', 'Foto ansehen'); el.style.backgroundImage = `url("${img(f.thumb || f.file)}")`;
    el.onclick = e => { e.stopPropagation(); onPhoto(f.id); };
    return {p: {kind: 'foto', lon: f.lon, lat: f.lat, name: ''}, el, m: new gl.Marker({element: el}).setLngLat([f.lon, f.lat]).addTo(map)};
  }));
  declutter();
}
function declutter() {
  const taken = [], zoom = map.getZoom();
  for (const {p, el} of markers) {
    const q = map.project([p.lon, p.lat]), foto = p.kind === 'foto', big = foto || p.kind === 'sehenswert' && p.img, w = big ? 60 : p.name.length * 7.5 + 22, h = big ? 60 : 44;
    const r = [q.x - w / 2, q.y - h, q.x + w / 2, q.y];
    const ok = (!foto || opt.fotos && zoom > 7) && (p.kind !== 'alltag' || zoom > 11) && !taken.some(t => r[0] < t[2] && r[2] > t[0] && r[1] < t[3] && r[3] > t[1]);
    el.style.display = ok ? '' : 'none';
    if (ok) taken.push(r);
  }
}
export function setLive(people) {
  lives.forEach(m => m.remove());
  lives = people.filter(p => p.lon != null).map((p, i) => {
    const el = document.createElement('div'); el.className = 'live'; el.style.borderColor = c.who[p.i % 3]; el.title = p.name;
    if (p.picture) el.style.backgroundImage = `url("${p.picture}")`; else el.textContent = p.name[0];
    return new gl.Marker({element: el, offset: [i * 22 - 11 * (people.length - 1), 0]}).setLngLat([p.lon, p.lat]).addTo(map);
  });
}
export function fit(coords, max = 13) {
  if (!coords.length) return;
  const b = new gl.LngLatBounds(); coords.forEach(q => b.extend(q));
  map.fitBounds(b, {padding: {top: 74, bottom: document.getElementById('player').hidden ? 50 : 110, left: 50, right: 135}, maxZoom: max, pitch: map.getPitch(), duration: calm ? 0 : 1100});
}
export const fly = (lon, lat, zoom = 13) => map.flyTo({center: [lon, lat], zoom: Math.max(zoom, map.getZoom()), duration: calm ? 0 : 1400});
export const resize = () => map.resize();

let runner;
export function run(path, i, follow) {
  const s = map.getSource('run'); if (!s) return;
  if (!path) { s.setData(empty); runner?.remove(); runner = null; return; }
  const k = Math.floor(i), a = path[k], b = path[Math.min(k + 1, path.length - 1)], f = i - k;
  const here = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  s.setData({type: 'Feature', properties: {}, geometry: {type: 'LineString', coordinates: [...path.slice(0, k + 1).map(p => p.slice(0, 2)), here]}});
  if (!runner) { const el = document.createElement('div'); el.className = 'runner'; runner = new gl.Marker({element: el}).setLngLat(here).addTo(map); }
  runner.setLngLat(here);
  if (follow && !calm) map.jumpTo({center: here});
}
export const zoomTo = z => map.jumpTo({zoom: z});
