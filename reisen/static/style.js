// Eigener Kartenstil auf OpenMapTiles-Daten (OpenFreeMap)
export const LIGHT = {land:'#e5ece1',water:'#9fcbdc',wood:'#c6dabd',grass:'#d6e4cb',park:'#cbdfc0',town:'#d9dcd6',road:'#ffffff',major:'#fdf6cf',case:'#b9c7bd',rail:'#a5b0aa',building:'#cfd4cd',border:'#7d8f86',text:'#22423a',halo:'#f4f8f2',watertext:'#2f6f87',shade:'#3f5a4c',lit:'#ffffff',sky:'#bfdde8',
  who:['#c4164e','#1c4fa8','#1b7f5c'],glow:0,heat:['rgba(28,79,168,0)','#7fa6dc','#5b4bb5','#c4164e','#ffd800']};
export const DARK = {land:'#0d1836',water:'#060c1e',wood:'#10203f',grass:'#0f1d3b',park:'#112241',town:'#16244c',road:'#22345f',major:'#33497f',case:'#0a1330',rail:'#22345f',building:'#182852',border:'#5269a6',text:'#a9baE2',halo:'#0a1330',watertext:'#4d6cae',shade:'#030818',lit:'#24376b',sky:'#0b1a44',
  who:['#ffb13d','#58d3ff','#8af0b4'],glow:.55,heat:['rgba(255,120,40,0)','#5b2a86','#c4356b','#ff9a3d','#fff3c4']};

const z = (...s) => ['interpolate', ['exponential', 1.5], ['zoom'], ...s];
const cls = (...c) => ['match', ['get', 'class'], c, true, false];

export function mapStyle(c) {
  const v = (id, type, layer, paint, more = {}) => ({id, type, source: 'omt', 'source-layer': layer, paint, ...more});
  const name = ['coalesce', ['get', 'name:de'], ['get', 'name:latin'], ['get', 'name']];
  const label = (id, layer, size, font, more, color = c.text) => v(id, 'symbol', layer,
    {'text-color': color, 'text-halo-color': c.halo, 'text-halo-width': 1.4},
    {...more, layout: {'text-field': name, 'text-font': [font], 'text-size': size, 'text-max-width': 8, ...(more.layout || {})}});
  return {
    version: 8,
    glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sources: {
      omt: {type: 'vector', url: 'https://tiles.openfreemap.org/planet'},
      dem: {type: 'raster-dem', tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'], tileSize: 256, maxzoom: 13, encoding: 'terrarium',
        attribution: 'Relief: Mapzen/AWS Terrain Tiles'},
    },
    sky: {'sky-color': c.sky, 'horizon-color': c.halo, 'fog-color': c.land, 'sky-horizon-blend': .6, 'horizon-fog-blend': .7, 'fog-ground-blend': .85},
    layers: [
      {id: 'bg', type: 'background', paint: {'background-color': c.land}},
      v('cover-grass', 'fill', 'landcover', {'fill-color': c.grass, 'fill-opacity': .7}, {filter: cls('grass', 'farmland', 'wetland')}),
      v('cover-wood', 'fill', 'landcover', {'fill-color': c.wood, 'fill-opacity': .85}, {filter: cls('wood')}),
      v('park', 'fill', 'park', {'fill-color': c.park, 'fill-opacity': .35}),
      v('town', 'fill', 'landuse', {'fill-color': c.town, 'fill-opacity': .8}, {filter: cls('residential', 'commercial', 'industrial', 'retail', 'suburb')}),
      {id: 'relief', type: 'hillshade', source: 'dem', paint: {'hillshade-shadow-color': c.shade, 'hillshade-highlight-color': c.lit, 'hillshade-accent-color': c.shade, 'hillshade-exaggeration': z(4, .55, 9, .42, 14, .15)}},
      v('water', 'fill', 'water', {'fill-color': c.water}),
      v('river', 'line', 'waterway', {'line-color': c.water, 'line-width': z(7, .5, 14, 4)}, {filter: cls('river', 'canal')}),
      v('building', 'fill', 'building', {'fill-color': c.building}, {minzoom: 14}),
      v('rail', 'line', 'transportation', {'line-color': c.rail, 'line-width': z(9, .4, 15, 1.6)}, {minzoom: 9, filter: cls('rail')}),
      v('road-s', 'line', 'transportation', {'line-color': c.road, 'line-width': z(11, .4, 16, 7)}, {minzoom: 11, filter: cls('minor', 'service', 'tertiary', 'track'), layout: {'line-cap': 'round'}}),
      v('road-m', 'line', 'transportation', {'line-color': c.road, 'line-width': z(7, .5, 16, 12)}, {minzoom: 7, filter: cls('primary', 'secondary'), layout: {'line-cap': 'round'}}),
      v('road-c', 'line', 'transportation', {'line-color': c.case, 'line-width': z(5, 1, 16, 19)}, {minzoom: 5, filter: cls('motorway', 'trunk')}),
      v('road-l', 'line', 'transportation', {'line-color': c.major, 'line-width': z(5, .4, 16, 15)}, {minzoom: 5, filter: cls('motorway', 'trunk')}),
      v('border-s', 'line', 'boundary', {'line-color': c.border, 'line-width': z(4, .4, 10, 1.2), 'line-dasharray': [3, 2], 'line-opacity': .6}, {filter: ['all', ['==', ['get', 'admin_level'], 4], ['!=', ['get', 'maritime'], 1]]}),
      v('border-c', 'line', 'boundary', {'line-color': c.border, 'line-width': z(3, .8, 10, 2.4)}, {filter: ['all', ['==', ['get', 'admin_level'], 2], ['!=', ['get', 'maritime'], 1]]}),
      label('l-water', 'water_name', 13, 'Noto Sans Italic', {}, c.watertext),
      label('l-peak', 'mountain_peak', 11, 'Noto Sans Regular', {minzoom: 11}),
      label('l-village', 'place', z(10, 10, 15, 16), 'Noto Sans Regular', {minzoom: 10, filter: cls('village', 'suburb')}),
      label('l-town', 'place', z(7, 10, 14, 19), 'Noto Sans Regular', {minzoom: 7, filter: cls('town')}),
      label('l-city', 'place', z(4, 11, 12, 24), 'Noto Sans Bold', {minzoom: 4, filter: cls('city'), layout: {'symbol-sort-key': ['get', 'rank']}}),
      label('l-country', 'place', z(3, 11, 7, 20), 'Noto Sans Bold', {maxzoom: 7, filter: cls('country')}, c.border),
    ],
  };
}
