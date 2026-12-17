# Klinik Trainer – Blickdiagnosen-Modus

Der Modus läuft im Klinik Trainer unter `#blick`. Er nutzt echte Bilder aus dem Drive-Ordner
„Klinik Trainer – Bildarchiv“ (frei lizenzierte medizinische Datenbanken, einzeln lizenzgeprüft)
und eine Wissensbasis nach dem 10-Punkte-Schema.

## Dateien

| Datei | Inhalt |
|---|---|
| `blick-kern.js` | Daten laden, Lernstand (im Speicher des Trainers unter `blick`), FSRS-Wiederholung, Freitext-Erkennung, Antwortoptionen, Bildbetrachter, Lösung nach dem 10-Punkte-Schema |
| `blick-modi.js` | Trainings-Engine und alle Modi, Startdialog mit Filtern |
| `blick-seiten.js` | Router und Seiten: Start, Fachbereiche, Lernkarten, Dashboard, Bildatlas, Top 100, Bild des Tages, Semester, Fehler/Favoriten, Anki-Export, Bildnachweise |
| `blick.css` | Gestaltung (nutzt die Farben und Schriften des Trainers) |
| `bilder.json` | ein Bild je Zeile: Datei, Diagnose, Schwierigkeit, Befund, Merkmale, Hinweise, strukturierte Beschreibung, Expertentext, Lernhinweise, Bildnachweis, Lizenz, Befundregion |
| `diagnosen.json` | eine Diagnose je Zeile: Name, Synonyme, Fachbereiche, Krankheitsgruppe, Studienabschnitt, Merkmale, Pathophysiologie, Differenzialdiagnosen mit Abgrenzung, Klinik, Diagnostik, Therapie, Prüfungswissen, Merksatz, Fallkette |
| `extras.json` | Vergleichssets, Stadien-Reihen, Top-100-Liste, Schemata (Illustrationen) |
| `b/`, `t/` | Bilder (WebP, max. 1400 px) und Vorschaubilder (max. 480 px) mit neutralen Dateinamen, ohne Metadaten |
| `werkzeuge/` | Skripte, mit denen die Daten aus dem Drive-Archiv gebaut wurden, und das Inhaltsschema |

## Modi

Blickdiagnose (Multiple Choice oder Freitext, Hinweise, Sicherheit), Differenzialdiagnosen,
Speed Challenge (Highscore, Bestzeit), Experten-Modus, Klinischer Fall (Bild → Diagnose → Diagnostik →
Therapie), Bildbeschreibung (mit KI-Bewertung, wenn verfügbar), Vergleich, Prüfungssimulation,
Progressive Reveal, Odd One Out, Diagnose-Duell (zwei Personen an einem Gerät), Fehlerdetektiv,
Hinweiskette, Befund lokalisieren, OSCE-Station (Diktat, Bewertungsbogen, KI-Prüferin), Verlauf & Stadien.
Dazu Bild des Tages, Tägliche Challenge, Top 100, Semesterpfade, Fehlerliste mit FSRS-Wiederholung,
Favoriten, Dashboard mit Kompetenzprofil und Kalibrierung der diagnostischen Sicherheit, Anki-Export.

## Pflichten aus den Lizenzen

- Bildnachweis steht in jeder Lösung und gesammelt unter `#blick-quellen`.
- Bearbeitungen (eingezeichnete Befundrahmen) sind am Bild vermerkt.
- Bilder mit erkennbaren Gesichtsanteilen (im Glossar „ACHTUNG“) sind ausgeschlossen, bis sie verpixelt sind.
- Keine Re-Identifizierung. Keine Rechtsberatung.

## Inhaltsstatus

Bildbeschreibungen stammen aus dem Bildglossar (KI-gestützt, visuell geprüft). Erklärtexte, Fallketten,
Vergleiche und Hinweise sind KI-gestützt erstellt und automatisch auf Vollständigkeit geprüft, aber noch
**nicht fachärztlich freigegeben**. Vor einer Veröffentlichung ärztlich gegenlesen.

## Neu bauen

```
python3 werkzeuge/convert.py <arbeit>/drive <arbeit>/web       # Bilder → WebP, neutrale Namen
python3 werkzeuge/regions.py <arbeit>/drive                    # Befundregionen aus markierten Bildpaaren
python3 werkzeuge/prep_groups.py <arbeit>/drive <arbeit>/kb    # Eingaben je Fachgruppe
python3 werkzeuge/validate_kb.py G1 <arbeit>/kb                # Wissensbasis prüfen (je Gruppe)
python3 werkzeuge/resolve_extras.py <arbeit>                   # Top 100 und Schemata zuordnen
python3 werkzeuge/build_blick.py <arbeit> <repo>               # bilder.json, diagnosen.json, extras.json, b/, t/
```
`<arbeit>/drive` enthält `bildindex.csv` und die entpackten ZIP-Pakete unter `raw/`.
