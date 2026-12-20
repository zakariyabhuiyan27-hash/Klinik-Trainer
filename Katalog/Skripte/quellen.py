"""Stammliste aller Quellen für Übersicht (Excel) und PDF. Inhalt/Lizenz/Fach der bekannten Quellen kommen aus der Quellenliste
„Klinik Trainer – Frei nutzbare medizinische Datenbanken.xlsx“; hier stehen Katalog-ID, Einheit, Status und Ergänzungen."""
ORIG = {  # Name in der Quellenliste -> Katalog-ID
 'NIH ChestX-ray14': 'B01', 'FracAtlas': 'B02', 'TotalSegmentator CT-Datensatz': 'B03', 'Medical Segmentation Decathlon': 'B04',
 'Kermany: OCT und Kinder-Röntgen-Thorax (Version 2)': 'B05', 'FETAL_PLANES_DB': 'B06', 'HC18 (fetaler Kopfumfang)': 'B07', 'PAD-UFES-20': 'B08', 'SCIN (Google)': 'B09',
 'ISIC Archive': 'B10', 'CAMELYON16/17': 'B12', 'NCT-CRC-HE-100K': 'B13', 'PBC Blutzellen (Acevedo)': 'B14', 'HyperKvasir': 'B15', 'PTB-XL': 'B16',
 'MIT-BIH Arrhythmia Database': 'B17', 'CirCor DigiScope (Herztöne)': 'B18', 'CHB-MIT Scalp EEG Database': 'B19', 'Visible Human Project (NLM)': 'B20',
 'Servier Medical Art': 'B21', 'OpenStax Anatomy & Physiology 2e': 'B22', 'NIH BioArt Source': 'B23', 'CDC Public Health Image Library (PHIL)': 'B24',
 'Wikimedia Commons': 'B25', 'OpenNeuro': 'B26', 'TCIA (The Cancer Imaging Archive)': 'B27', 'PhysioNet (offene Datenbanken)': 'B28',
 'Montgomery- und Shenzhen-Tuberkulose-Röntgen (NLM)': 'B29', 'GRAZPEDWRI-DX': 'B32', 'Open-i (NLM)': 'B33', 'PMC Open Access Subset': 'B34', 'IDRiD': 'B35',
 'The POCUS Atlas': 'B36', 'BUSI (Brust-Ultraschall)': 'B37', 'BIMCV-COVID19': 'B38'}
EINHEIT = {'B01': 'Bilder', 'B02': 'Bilder', 'B03': 'CT-Untersuchungen', 'B04': 'CT-/MRT-Untersuchungen', 'B06': 'Bilder', 'B07': 'Bilder', 'B09': 'Fälle (mit bis zu 3 Bildern)',
 'B10': 'Bilder', 'B11': 'Bilder', 'B12': 'Ganzschnittbilder', 'B13': 'Bildausschnitte', 'B15': 'Bilder (+ 374 Videos, 1.000 Polypen-Masken)', 'B16': 'EKGs', 'B17': 'EKG-Aufnahmen',
 'B18': 'Patienten (Herzton-Aufnahmen)', 'B19': 'EEG-Dateien', 'B21': 'Illustrationen', 'B22': 'Abbildungen', 'B24': 'Bilder', 'B25': 'Dateien', 'B26': 'Datensätze',
 'B27': 'Untersuchungen (Studien)', 'B28': 'Datenbanken', 'B30': 'Bilder', 'B31': 'Bilder mit Fallnotizen', 'B32': 'Bilder', 'B40': 'Datensätze', 'B41': 'EKG- und Herzton-Aufnahmen', 'F01': 'Fälle', 'F02': 'Fallberichte (Artikel)', 'B42': 'Abbildungen'}
ZAEHLBLATT = {'B41': '*', 'B04': 'Fälle', 'B15': 'Bilder mit Befund', 'B16': 'EKGs', 'B27': 'Untersuchungen'}
NEU = {  # Quellen, die nicht in der Quellenliste stehen
 'B11': ('Dermatologie', 'ISIC Archive – Ganzkörper-Kacheln (TBP)', 'Ja (nur CC-0/CC-BY übernommen)', 'Ausschnitte aus 3D-Ganzkörperfotografie der Haut, meist nur mit gut-/bösartig-Angabe', 'Je Bild: CC-0 oder CC-BY', 'https://www.isic-archive.com/'),
 'B30': ('Alle Fächer (Fallberichte)', 'MultiCaRe – Bilder aus Fallberichten', 'Ja (nur nutzbare Lizenzen übernommen)', 'Abbildungen aus frei zugänglichen Fallberichten (PubMed Central 1990–2023) mit Bildunterschrift und Labels (Bildart, Körperregion, Färbung)', 'Je Artikel; hier nur CC BY, CC BY-SA, CC BY-ND, CC0', 'https://zenodo.org/records/10079370'),
 'F01': ('Alle Fächer (echte Fälle)', 'MultiCaRe – Fälle aus Fallberichten', 'Je Fall prüfen (Spalte „nutzbar“)', 'Echte Patientenfälle aus 75.382 Fallberichten (PubMed Central 1990–2023) mit Titel, Alter, Geschlecht, MeSH-Begriffen, Schlüsselwörtern, Falltext-Anfang und Link', 'Datensatz CC BY 4.0; je Fall die Lizenz des Ursprungsartikels', 'https://zenodo.org/records/10079370'),
 'F02': ('Alle Fächer (echte Fälle)', 'Europe PMC – alle frei zugänglichen Fallberichte', 'Je Fall prüfen (Spalte „nutzbar“)', 'Alle frei zugänglichen Fallberichte (Publikationstyp Case Reports) aller Jahre bis 2026: Titel, Jahr, Zeitschrift, Anfang der Zusammenfassung, MeSH-Begriffe, Schlüsselwörter, Lizenz, Link; Hinweis, ob schon in F01', 'Je Artikel (Lizenz laut Europe PMC)', 'https://europepmc.org/'),
 'B42': ('Alle Fächer (Fallberichte)', 'PMC – Bilder aus Fallberichten ab 2024', 'Ja (nur nutzbare Lizenzen übernommen)', 'Jede Abbildung aus frei nutzbaren Fallberichten 2024–2026 mit Bildunterschrift, Titel, Zeitschrift und Direktlink (ergänzt MultiCaRe bis 2023)', 'Je Artikel; hier nur CC0, CC BY, CC BY-SA, CC BY-ND', 'https://pmc.ncbi.nlm.nih.gov/'),
 'B31': ('Pneumologie, Infektiologie (Röntgen, CT)', 'COVID-19 Image Data Collection', 'Ja (nur nutzbare Lizenzen übernommen)', 'Röntgen- und CT-Bilder bei COVID-19 und anderen Pneumonien mit Fallnotizen und Verlaufsangaben', 'Je Bild (Ursprungsquelle); hier nur CC BY, CC BY-SA, Apache 2.0', 'https://github.com/ieee8023/covid-chestxray-dataset'),
 'B41': ('Kardiologie (EKG, Herztöne)', 'PhysioNet-Zusatz: PTB Diagnostic, LUDB, Challenge 2016/2017', 'Je Datenbank prüfen', 'PTB Diagnostic ECG (549 EKGs mit klinischer Zusammenfassung: Aufnahmegrund, Infarktlokalisation, Diagnosen, Medikamente), LUDB (200 EKGs mit Diagnosen), Challenge 2017 (8.528 Einkanal-EKGs: normal/Vorhofflimmern/anderer Rhythmus), Challenge 2016 (3.240 Herztöne: normal/auffällig)', 'LUDB: ODC-BY 1.0 laut Lizenzdatei; übrige auf der Webseite bestätigen', 'https://physionet.org/'),
 'B40': ('Alle Fächer', 'Weitere Datensätze (automatisch gefunden, ungeprüft)', 'Je Datensatz prüfen', 'Weitere frei lizenzierte Datensätze auf Zenodo und figshare, gefunden mit medizinischen Suchbegriffen', 'Je Datensatz; hier nur freie Lizenzen', 'https://zenodo.org/ und https://figshare.com/'),
}
STATUS = {  # Katalog-ID -> (Status, Grund/Hinweis)
 'B05': ('nur Datenbank-Eintrag', 'Mendeley Data blockiert automatische Datei-Downloads von diesem Server (Fehler 403). Dateiliste lässt sich am eigenen Rechner im Browser laden (ChestXRay2017.zip, OCT2017.tar.gz).'),
 'B08': ('nur Datenbank-Eintrag', 'Mendeley Data blockiert automatische Downloads (403). Datei metadata.csv (316 KB) im Browser laden; dann kann der Katalog mit einem Skript erzeugt werden.'),
 'B14': ('nur Datenbank-Eintrag', 'Mendeley Data blockiert automatische Downloads (403). Datei PBC_dataset_normal_DIB.zip im Browser laden.'),
 'B20': ('nur Datenbank-Eintrag', 'Server der NLM (data.lhncbc.nlm.nih.gov) blockiert automatische Abrufe (403).'),
 'B23': ('nur Datenbank-Eintrag', 'Die Bilddaten kommen über 3d.nih.gov, das in dieser Umgebung nicht freigeschaltet ist.'),
 'B29': ('nur Datenbank-Eintrag', 'Server der NLM (data.lhncbc.nlm.nih.gov) blockiert automatische Abrufe (403); Lizenz ohnehin unklar.'),
 'B33': ('nur Datenbank-Eintrag', 'Suchmaschine über Millionen Abbildungen aus PMC-Artikeln; Einzelkatalog nicht sinnvoll. Fallbericht-Bilder sind über MultiCaRe (B30) erfasst.'),
 'B34': ('über F01, F02 und B30 erfasst', 'Fallberichte: alle Jahre als Artikel in F02 (Europe PMC), 1990–2023 zusätzlich als Einzelfälle in F01 und Bilder in B30 (MultiCaRe). Übrige Artikeltypen (Studien, Übersichten) nicht katalogisiert.'),
 'B35': ('nur Datenbank-Eintrag', 'IEEE DataPort verlangt eine Anmeldung zum Download.'),
 'B36': ('nur Datenbank-Eintrag', 'Lizenz unklar (keine offene Lizenz gefunden).'), 'B37': ('nur Datenbank-Eintrag', 'Lizenz unklar.'), 'B38': ('nur Datenbank-Eintrag', 'Lizenz unklar („Other“).'),
 'B24': ('jedes Bild einzeln', 'Nur gemeinfreie Bilder; urheberrechtlich geschützte weggelassen.'), 'B25': ('Teilstand', 'Wikimedia begrenzt automatische Abfragen; Fortsetzung mit dem Skript möglich.'),
 'B26': ('jeder Datensatz einzeln', 'Eine Zeile pro Datensatz (nicht pro Bild).'), 'B27': ('jede Untersuchung einzeln', 'Eine Zeile pro Untersuchung (Studie); nur CC-BY-Sammlungen.'),
 'B28': ('jede Datenbank einzeln', 'Eine Zeile pro Datenbank; vier wichtige Datenbanken einzeln in B16–B19.'), 'B32': ('jedes Bild einzeln', 'LIZENZ UNKLAR – vor Nutzung klären.'),
 'B42': ('jede Abbildung einzeln', 'Eine Datei je Jahr (B42_2024, B42_2025, B42_2026).'),
 'F02': ('jeder Fallbericht einzeln', 'Eine Zeile pro Artikel, nach Jahren auf 6 Dateien F02a–F02f verteilt.'),
 'B40': ('Liste, ungeprüft', 'Automatische Suche; Inhalte und Lizenzen vor Nutzung prüfen.'),
}
