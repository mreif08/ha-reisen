// Liest Aufnahmezeit und GPS aus JPEG-Dateien, sonst die Zeit aus dem Dateinamen.
export async function photoInfo(file) {
  const out = {src: `${file.name}|${file.size}`};
  try { Object.assign(out, parse(new DataView(await file.slice(0, 262144).arrayBuffer()))); } catch { /* beschädigte oder fehlende Aufnahmedaten */ }
  if (!out.local) {
    const m = file.name.match(/(20\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?([0-2]\d|3[01])(?:[-_. T]+(?:at )?([01]\d|2[0-3])[-_.:h]?([0-5]\d)[-_.:m]?([0-5]\d)?)?/);
    if (m) {
      const day = `${m[1]}-${m[2]}-${m[3]}`, t = m[4] ? `${m[4]}:${m[5]}:${m[6] || '00'}` : '13:00:00';   // WhatsApp nennt nur den Tag
      if (/^PXL_/.test(file.name) && m[4]) out.utc = `${day}T${t}`; else out.local = `${day}T${t}`;
    }
  }
  return out;
}
export function parse(v) {
  if (v.getUint16(0) !== 0xFFD8) return {};
  let p = 2;
  while (p + 4 < v.byteLength) {
    const m = v.getUint16(p), len = v.getUint16(p + 2);
    if (m === 0xFFE1 && v.getUint32(p + 4) === 0x45786966) return tiff(v, p + 10);
    if ((m & 0xFF00) !== 0xFF00 || m === 0xFFDA) break;
    p += 2 + len;
  }
  return {};
}
function tiff(v, base) {
  const le = v.getUint16(base) === 0x4949, u16 = o => v.getUint16(base + o, le), u32 = o => v.getUint32(base + o, le);
  const SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8};
  const dir = o => {
    const d = {}, n = u16(o);
    for (let i = 0; i < n; i++) {
      const e = o + 2 + i * 12, type = u16(e + 2), count = u32(e + 4), at = (SIZE[type] || 1) * count > 4 ? u32(e + 8) : e + 8;
      d[u16(e)] = {text: () => { let s = ''; for (let k = 0; k < count; k++) { const c = v.getUint8(base + at + k); if (!c) break; s += String.fromCharCode(c); } return s.trim(); },
        num: () => u32(e + 8), rat: () => Array.from({length: count}, (_, k) => u32(at + k * 8) / (u32(at + k * 8 + 4) || 1))};
    }
    return d;
  };
  const main = dir(u32(4)), out = {};
  const ex = main[0x8769] ? dir(main[0x8769].num()) : {}, gps = main[0x8825] ? dir(main[0x8825].num()) : {};
  const t = (ex[0x9003] || ex[0x9004] || main[0x0132])?.text(), m = t?.match(/^(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d)/);
  if (m && +m[1] > 1990) out.local = `${m[1]}-${m[2]}-${m[3]}T${m[4]}`;
  const z = ex[0x9011]?.text(); if (/^[+-]\d\d:\d\d$/.test(z || '')) out.offset = z;
  if (gps[2] && gps[4]) {
    const deg = r => r[0] + r[1] / 60 + r[2] / 3600, lat = deg(gps[2].rat()), lon = deg(gps[4].rat());
    if (isFinite(lat) && isFinite(lon) && (lat || lon)) { out.lat = gps[1]?.text() === 'S' ? -lat : lat; out.lon = gps[3]?.text() === 'W' ? -lon : lon; }
  }
  return out;
}
export async function shrink(file, max, q) {   // verkleinert und entfernt dabei alle Aufnahmedaten
  const b = await createImageBitmap(file, {imageOrientation: 'from-image'}), k = Math.min(1, max / Math.max(b.width, b.height));
  const c = Object.assign(document.createElement('canvas'), {width: Math.round(b.width * k), height: Math.round(b.height * k)});
  c.getContext('2d').drawImage(b, 0, 0, c.width, c.height); b.close();
  return new Promise((ok, no) => c.toBlob(x => x ? ok(x) : no(new Error('leer')), 'image/jpeg', q));
}
