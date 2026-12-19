# Bild- und Fallkatalog für Klinik Trainer

Verzeichnis frei lizenzierter medizinischer Bilder, Biosignale und echter Patientenfälle.
**Die Bilder sind nicht gespeichert.** Jede Zeile beschreibt ein Bild oder einen Fall mit den Angaben der Quelle
(unverändert übernommen) und sagt, wo es liegt: Link zur Bildseite, Viewer oder Direkt-Download, oder Pfad im Download-Paket.

## Einstieg

1. `00_Uebersicht_Bild-und-Fallkatalog.xlsx` öffnen
   - **Datenbanken**: alle Quellen mit Umfang, Lizenz, Katalogdatei, Startseite
   - **Diagnose-Register**: deutscher Begriff → Datenbank, Anzahl, Katalogdatei, Spalte zum Filtern
   - **Fall-Quellen**, **Suchbegriffe DE-EN**, **Lizenzen**, **Offene Punkte**
2. `Datenbanken-Uebersicht.pdf`: Umfang und Inhalt jeder Datenbank zum Lesen
3. Katalogdateien: `Bilder/Bxx_….xlsx` und `Faelle/Fxx_….xlsx`
   - Blatt **Info**: Beschreibung, Umfang, Lizenz, Zitierpflicht, Download-Ort, Stand
   - zweites Blatt: eine Zeile pro Bild bzw. Fall, Filter in der Kopfzeile

## Lizenz-Spalte „Für Klinik Trainer nutzbar“

| Eintrag | Bedeutung |
|---|---|
| Ja | nutzbar, Quelle nennen |
| Ja (Share-Alike) | Bearbeitungen unter gleicher Lizenz weitergeben |
| Ja, aber nur unverändert (ND) | keine Pfeile, Markierungen oder Zuschnitte |
| Unklar | erst beim Rechteinhaber klären |
| Nein | nicht kommerziell nutzbar, nicht übernehmen |

Keine Rechtsberatung: im Zweifel die Lizenz am Original prüfen.

## Neu erzeugen oder erweitern

Die Skripte in `Skripte/` (Python 3) laden nur Metadaten und bauen daraus die Excel-Dateien.

- `kat.py`: gemeinsame Funktionen (Excel schreiben, ZIP-Inhaltsverzeichnis per HTTP-Range lesen, Lizenz einordnen)
- `bNN_….py`, `mc_multicare.py`: je Quelle ein Skript (Dateiname = Katalog-ID)
- `b00_uebersicht.py`: Übersicht und Diagnose-Register; `b99_pdf.py`: PDF (braucht Node mit Playwright)
- `quellen.py`, `de.py`, `suchbegriffe.py`: Stammliste, deutsche Übersetzungen, Suchbegriffe
- Zwischenablage für Downloads: Umgebungsvariable `KAT_DL`

Benötigt: `pandas`, `xlsxwriter`, `openpyxl`, `requests`, `pyarrow`, `wfdb`, `idc-index`.

Fortsetzbar: `b25_commons_fetch.py` (Wikimedia Commons, langsam wegen Abfragegrenzen) und
`b24_cdc_phil_fetch.py` (CDC PHIL) setzen beim nächsten Lauf dort fort, wo sie aufgehört haben.

Wikimedia Commons fortsetzen: `Skripte/zwischenstand/commons/` nach `$KAT_DL/commons/` kopieren,
dann `python3 b25_commons_fetch.py` (liest weiter) und `python3 b25_commons_build.py`, danach `b00_uebersicht.py` und `b99_pdf.py`.
