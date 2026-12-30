# Reisen für Home Assistant

Ein Reisetagebuch als Home-Assistant-App: Karte mit Routen und Heatmap, automatisch erkannte Reisen, besuchte Orte mit Bildern, Rubbelkarte und Jahresrückblick. Dazu Fotos, die sich von selbst zuordnen, Wetter je Reisetag, erste Male der Kinder und Abzeichen zum Sammeln. Tagsüber hell, nach Sonnenuntergang dunkel.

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
| `kinder` | Name und Geburtstag (JJJJ-MM-TT) je Kind, für erste Male und „Kinder dabei?“ |
| `sammelgebiet`, `kreise` | Name und Landkreise einer Region zum Sammeln. Kreisfreie Städte als „Stadt München“. |

## Fotos

Unter **Fotos** beliebig viele Bilder auswählen. Aufnahmezeit und Standortverlauf ergeben den Ort; Bilder von zu Hause, doppelte und solche ohne Datum bleiben draußen. Sie werden im Browser verkleinert (rund 0,5 MB je Foto) und ohne Aufnahmedaten gespeichert.

## Notizbuch und Bildtexte

Unter **Sammlung → Notizbuch** steht, wer wo wohnt, was ein Ort bedeutet und welcher Anlass es war. Daraus sowie aus Ort, Wetter, Feiertagen, Geburtstagen und ersten Malen schreibt die App zu jedem Foto einen kurzen Text für den Film. Das geschieht nach festen Regeln in der App, ohne KI-Dienst. Jeder Text lässt sich am Foto ändern oder leeren.

## Filme

Im **Rückblick** entsteht aus Wegen, Reisen, Fotos, ersten Malen und Abzeichen ein Film, hochkant oder quer, auf Wunsch mit eigener Musik. „Als Video speichern“ nimmt ihn in Echtzeit auf und legt ihn in der App ab.

Nach jeder Reise (am Tag nach der Rückkehr), jedem Monat und jedem Jahr fragt die App, ob ein H.264-Video entstehen soll, und zeigt, an welchen Tagen und von welchen Orten noch Fotos fehlen. Kommen später Fotos dazu, fragt sie nach dem Erneuern. `film_abfrage: false` erstellt ohne Rückfrage, `benachrichtigen` meldet neue Fragen aufs Handy. Dafür läuft in der App ein unsichtbarer Browser mit niedriger Priorität; nichts geht an einen Videodienst. `filme_automatisch: false` schaltet das ab, `film_format` wählt hochkant oder quer.

### Jellyfin

1. Freigabe von Jellyfin in Home Assistant unter **Einstellungen > System > Speicher** als Netzwerkspeicher mit der Verwendung **Medien** hinzufügen, zum Beispiel mit dem Namen `jellyfin`.
2. In der App `jellyfin_ordner: jellyfin` und `film_format: beide` setzen.
3. In Jellyfin zwei Bibliotheken vom Typ „Heimvideos und -bilder“ für die Ordner `reisen-hochkant` und `reisen-quer` anlegen.

Fertige Filme werden mit Titelbild und Beschreibung kopiert, erneuerte ersetzt, in der App gelöschte entfernt. Ist die Freigabe nicht erreichbar, holt die App es später nach.

## Kinder

Sind alle Erwachsenen am selben Ort, gelten die Kinder als dabei. Ist nur eine Person unterwegs, fragt die App nach. Reisen und einzelne Besuche lassen sich jederzeit umstellen.

## Datenschutz

Der Standortverlauf bleibt in der App und ist nur über die Anmeldung von Home Assistant erreichbar. Diese Dienste sehen einzelne Koordinaten oder Kartenausschnitte:

- [OpenFreeMap](https://openfreemap.org) und AWS Terrain Tiles: Kartenausschnitt, den der Browser zeigt
- [Nominatim](https://nominatim.org): Ortsnamen zu Aufenthalten, bei Zuhause und Zonen nur gerundet
- [Open-Meteo](https://open-meteo.com): Wetter zu Reisetagen, Koordinaten auf rund 10 km gerundet
- Wikipedia, Wikidata und Wikimedia Commons: Sehenswürdigkeiten und Bilder

## Quellen

Wetterdaten: Open-Meteo.com (CC BY 4.0). Kartendaten © OpenStreetMap-Mitwirkende, © OpenMapTiles. Kartenbibliothek: MapLibre GL JS (BSD-3-Clause). Schrift: Barlow (OFL-1.1). Bundesländer: [svg-maps](https://github.com/VictorCazanave/svg-maps) (CC BY 4.0, Koordinaten gerundet). Länder: Natural Earth über world-atlas.
