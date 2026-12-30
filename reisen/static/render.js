// Läuft im unsichtbaren Browser der App: malt den Film Bild für Bild und schickt die Bilder an ffmpeg.
import {build, compare} from './film.js';
const token = location.hash.slice(1), post = (what, body) => fetch(`render/${token}/${what}`, {method: 'POST', body}).then(r => { if (!r.ok) throw new Error(what + ' ' + r.status); return r; });
const get = u => fetch(u).then(r => { if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); });
try {
  const job = await get(`render/${token}/auftrag`), q = `?who=alle&key=${encodeURIComponent(job.key)}`;
  const [S, tracks, ...shapes] = await Promise.all([get('api/state' + q), get('api/tracks' + q), get('static/states.json'), get('static/europe.json')]);
  const film = await build({S, tracks, shapes, img: f => 'bilder/' + f, format: job.format, long: job.long, compare: S.period.kind === 'jahr' ? compare(S) : ''});
  const cv = document.querySelector('canvas'); cv.width = film.W; cv.height = film.H; const c = cv.getContext('2d', {alpha: false}), n = Math.floor(film.duration * job.fps);
  await post('start', JSON.stringify({frames: n, maps: film.maps}));
  let sent = Promise.resolve();
  for (let i = 0; i < n; i++) {
    const t = i / job.fps; await film.ready(t); film.draw(c, t);
    const b = await new Promise(ok => cv.toBlob(ok, 'image/jpeg', .93)); await sent; sent = post('bild', b); sent.catch(() => {});
  }
  await sent; await post('ende', '{}');
} catch (e) { await post('ende', JSON.stringify({error: String(e.message || e)})).catch(() => {}); }
