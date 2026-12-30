# Reisen für Home Assistant

Ein Reisetagebuch als Home-Assistant-App: Karte mit Routen und Heatmap, automatisch erkannte Reisen, besuchte Orte mit Bildern, Rubbelkarte und Jahresrückblick. Tagsüber hell, nach Sonnenuntergang dunkel.

## Installation

1. In Home Assistant unter **Einstellungen > Apps > App-Store** dieses Repository hinzufügen: `https://github.com/mreif08/ha-reisen`
2. **Reisen** installieren und starten.

Als Quelle dienen Personen mit Standort, zum Beispiel aus der Companion-App. Home Assistant hebt den Verlauf nur einige Tage auf, die App legt ihn dauerhaft in ihrem eigenen Speicher ab und sichert ihn mit jedem Home-Assistant-Backup der App.

## Einstellungen

| Option | Bedeutung |
| --- | --- |
| `start` | Ab diesem Tag wird gezählt. Davor läuft eine Vorschau, die zum Start geleert wird. |
| `personen` | Personen-Entitäten. Leer: alle Personen mit Standort. |
| `reise_ab_km` | Ab dieser Entfernung gilt ein Ausflug als Reise. Mit Übernachtung immer. |

## Datenschutz

Der Standortverlauf bleibt in der App und ist nur über die Anmeldung von Home Assistant erreichbar. Diese Dienste sehen einzelne Koordinaten oder Kartenausschnitte:

- [OpenFreeMap](https://openfreemap.org) und AWS Terrain Tiles: Kartenausschnitt, den der Browser zeigt
- [Nominatim](https://nominatim.org): Ortsnamen zu Aufenthalten, bei Zuhause und Zonen nur gerundet
- Wikipedia, Wikidata und Wikimedia Commons: Sehenswürdigkeiten und Bilder

## Quellen

Kartendaten © OpenStreetMap-Mitwirkende, © OpenMapTiles. Kartenbibliothek: MapLibre GL JS (BSD-3-Clause). Schrift: Barlow (OFL-1.1). Bundesländer: [svg-maps](https://github.com/VictorCazanave/svg-maps) (CC BY 4.0, Koordinaten gerundet). Länder: Natural Earth über world-atlas.
