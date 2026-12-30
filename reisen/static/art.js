// Wettersymbole und Stocknägel (Abzeichen)
const svg = (p, c = '') => `<svg class="ico ${c}" viewBox="0 0 48 48" aria-hidden="true">${p}</svg>`;
const CLOUD = '<path d="M14 34a8 8 0 0 1 0-16 11 11 0 0 1 21-1 8.5 8.5 0 0 1 0 17z"/>', SMALL = '<path d="M14 27a7 7 0 0 1 0-14 10 10 0 0 1 19-1 7.5 7.5 0 0 1 0 15z"/>';
const SUN = '<circle cx="24" cy="24" r="8"/><path d="M24 5v6M24 37v6M5 24h6M37 24h6M10.5 10.5l4 4M33.5 33.5l4 4M37.5 10.5l-4 4M14.5 33.5l-4 4"/>';
const W = [[[0], 'sonnig', SUN], [[1, 2], 'heiter', '<path d="M17 9V4M7 13 4 10M4 22h-1M27 13l3-3"/><path d="M10 22a8 8 0 0 1 14-7"/><path d="M17 38a7 7 0 0 1 0-14 10 10 0 0 1 19-1 7.5 7.5 0 0 1 0 15z"/>'], [[3], 'bewölkt', CLOUD],
  [[45, 48], 'Nebel', '<path d="M8 14h32M12 22h28M8 30h30M14 38h24"/>'], [[51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82], 'Regen', SMALL + '<path d="M15 33l-2 7M24 33l-2 7M33 33l-2 7"/>'],
  [[71, 73, 75, 77, 85, 86], 'Schnee', SMALL + '<path d="M15 34v7M12 36l6 3M18 36l-6 3M32 34v7M29 36l6 3M35 36l-6 3"/>'], [[95, 96, 99], 'Gewitter', SMALL + '<path d="M25 29l-5 8h7l-4 8"/>']];
export function weather(w) {
  if (!w || w.max == null) return '';
  const x = W.find(e => e[0].includes(w.code)) || W[2], g = n => `${Math.round(n)}°`.replace('-', '−').replace('−0', '0');
  return `<span class="wx" title="${x[1]}${w.rain >= .5 ? `, ${String(w.rain).replace('.', ',')} mm Niederschlag` : ''}">${svg(x[2])}<span>${x[1]}, ${g(w.max)} / ${g(w.min)}</span></span>`;
}
const I = {
  km: '<path d="M16 42 21 6M32 42 27 6M24 11v4M24 21v5M24 32v7"/>', orte: '<rect x="7" y="10" width="34" height="17" rx="2"/><path d="M24 27v16"/>', naechte: '<path d="M31 7a17 17 0 1 0 10 25A15 15 0 0 1 31 7z"/>',
  laender: '<circle cx="24" cy="24" r="17"/><path d="M7 24h34M24 7c9 10 9 24 0 34-9-10-9-24 0-34"/>', bundesland: '<path d="M7 12l11-4 12 4 11-4v28l-11 4-12-4-11 4zM18 8v28M30 12v28"/>',
  burg: '<path d="M9 42V16h6v5h5v-5h8v5h5v-5h6v26zM20 42v-9a4 4 0 0 1 8 0v9"/>', museum: '<path d="M6 18 24 7l18 11zM11 22v13M20 22v13M28 22v13M37 22v13M7 40h34"/>',
  tiere: '<path d="M24 24c7 0 12 8 10 13s-7 2-10 2-8 3-10-2 3-13 10-13z"/><circle cx="11" cy="21" r="3.5"/><circle cx="19" cy="12" r="3.5"/><circle cx="29" cy="12" r="3.5"/><circle cx="37" cy="21" r="3.5"/>',
  berg: '<path d="M4 40 18 12l9 16 5-8 12 20zM13 22l5 4 4-5"/>', wasser: '<path d="M6 16c6-6 12 6 18 0s12 6 18 0M6 26c6-6 12 6 18 0s12 6 18 0M6 36c6-6 12 6 18 0s12 6 18 0"/>', kirche: '<path d="M24 4v11M20 8h8M15 42V24l9-9 9 9v18zM24 42v-8"/>',
  park: '<circle cx="24" cy="20" r="14"/><path d="M24 6v28M10 20h28M14 10l20 20M34 10 14 30M24 20 14 44M24 20l10 24"/>', flug: '<path d="M24 4c2 0 3 3 3 8v7l15 9v4l-15-5v9l5 4v3l-8-2-8 2v-3l5-4v-9L6 32v-4l15-9v-7c0-5 1-8 3-8z"/>',
  sonne: SUN, regen: '<path d="M6 24a18 18 0 0 1 36 0zM24 24v14a4 4 0 0 1-8 0M24 6V3"/>', frost: '<path d="M24 5v38M8 14l32 20M40 14 8 34M19 8l5 5 5-5M19 40l5-5 5 5"/>',
  fotos: '<path d="M6 14h11l3-5h8l3 5h11v25H6z"/><circle cx="24" cy="26" r="7"/>', kreise: '<path d="M24 43C14 30 10 24 10 18a14 14 0 0 1 28 0c0 6-4 12-14 25z"/><circle cx="24" cy="18" r="5"/>'};
export const LEVEL = ['', 'Bronze', 'Silber', 'Gold'];
// Stocknagel: gewölbtes Blechschild mit zwei Nägeln, wie am Wanderstock
export const nail = b => `<svg class="nail l${b.level}" viewBox="0 0 100 124" aria-hidden="true"><path class="plate" d="M50 3C68 12 84 13 95 11c-3 20-2 34 0 51 2 26-17 48-45 59C22 110 3 88 5 62c2-17 3-31 0-51 11 2 27 1 45-8z"/>
  <path class="rim" d="M50 12c15 7 27 9 36 8-2 15-1 28 0 42 1 21-14 39-36 49-22-10-37-28-36-49 1-14 2-27 0-42 9 1 21-1 36-8z"/><circle class="pin2" cx="50" cy="9" r="2.6"/><circle class="pin2" cx="50" cy="115" r="2.6"/>
  <svg x="22" y="28" width="56" height="56" viewBox="0 0 48 48" class="glyph">${I[b.key] || I.orte}</svg></svg>`;
