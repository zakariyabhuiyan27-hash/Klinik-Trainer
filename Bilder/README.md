# Klinik Trainer – Bildarchiv

Kuratierte Bilder aus den frei nutzbaren Datenbanken der Liste
„Klinik Trainer – Frei nutzbare medizinische Datenbanken.xlsx“. Jede Quelle wurde vor der Nutzung
am Original geprüft. Bei Quellen mit „Je Datei prüfen“ wurde jede einzelne Datei geprüft.

**Glossar:** `../Klinik Trainer – Bildglossar.xlsx`. Es beschreibt jedes Bild im Detail:
was zu sehen ist, Lernhinweise, Quelle, Lizenz, Bildnachweis und Bearbeitung.
Maschinenlesbar steht dasselbe in `bildindex.csv` (UTF-8, Semikolon).

## Krankheitsabdeckung

`Krankheitsabdeckung.xlsx` zeigt für eine Zielliste von 133 häufigen, prüfungsrelevanten Krankheiten,
welche schon mit Bild im Archiv sind (mit KT-IDs) und wo noch kein frei nutzbares Bild gefunden wurde.

## Katalog aller zugänglichen Bilder

`katalog/` listet je Datenbank **alle** öffentlich zugänglichen Bilder (rund 418.000 Zeilen aus 17 Datensätzen):
Diagnose (Original und deutsch), Patienten-ID, Merkmale wie Alter, Geschlecht, Seite, Projektion oder Hauttyp,
Lizenz und Download-Weg. Bilder, die schon im Archiv liegen, tragen ihre KT-ID. Details und Downloadwege:
`katalog/README.md`. Die Kataloge stammen aus den Datensatz-Metadaten und sind nicht einzeln gesichtet.

## Aufbau

- Ordner: `<Nr>_<Datenbank>`. Die Nummer entspricht der Zeile in der Datenbankliste.
- Dateiname: `KT-<Nummer>_<Modalität>_<Befund>_<Quelle>.<png|jpg>`, z. B.
  `KT-0001_Roentgen-Thorax_Pneumothorax_NIH-CXR14.png`. Die KT-Nummer ist die feste Bild-ID.
- In jeder Datei sind eingebettet: KT-ID, Titel, Beschreibung, Urheber, Lizenz, Bildnachweis und Quelle.
  Bei PNG als iTXt und XMP, bei JPEG als EXIF und XMP. Ursprüngliche Kamera- und GPS-Daten wurden entfernt.

## Pflichten bei der Nutzung

1. Den **Bildnachweis** (Spalte im Glossar) auf jeder Fallseite anzeigen.
2. Eigene Bearbeitungen kennzeichnen. Bei **CC BY-SA** die bearbeitete Fassung wieder unter CC BY-SA
   veröffentlichen. Bei **CC BY-ND** gar nicht bearbeiten.
3. Visible Human: „Courtesy of the U.S. National Library of Medicine“ sichtbar angeben und keine
   Unterstützung durch die NLM andeuten.
4. Keine Re-Identifizierung von Patientinnen und Patienten versuchen.
5. Bilder mit **ACHTUNG** (im Glossar rot, Dateiname endet auf „-VERPIXELN“) zeigen Gesichtsanteile.
   Sie erst nach dem Verpixeln verwenden und dann als bearbeitet kennzeichnen („Gesichtsanteile verpixelt“).
6. Beschreibungen und Befunde vor der Veröffentlichung ärztlich gegenlesen. Die Beschreibungen sind
   KI-gestützt erstellt und visuell geprüft, aber nicht ärztlich freigegeben.

Keine Rechtsberatung. Lizenzen können sich ändern.
