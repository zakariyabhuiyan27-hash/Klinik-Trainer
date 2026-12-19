"""Wikimedia Commons: Excel aus der rücksichtsvoll gelesenen Kategorie-Liste (nur freie Lizenzen; NC und ohne erkannte Lizenz weggelassen)."""
import kat, pandas as pd, os, json, collections
D = os.path.join(kat.DL, 'commons'); R = [json.loads(l) for l in open(f'{D}/commons.jsonl')]
st = json.load(open(f'{D}/state.json')) if os.path.exists(f'{D}/state.json') else {'queue': [], 'seen_c': []}
A = pd.DataFrame(R); A['ok'] = A['lic'].map(lambda l: kat.nutzbar(l) if l else 'Unklar')
U = A[A['ok'].str.startswith('Ja')].sort_values(['root', 'cat', 'title'])
B = pd.DataFrame({'Datei (Titel auf Commons)': U['title'].str[5:], 'Gefunden in Kategorie': U['cat'], 'Oberkategorie (Startpunkt)': U['root'],
 'Alle Kategorien der Datei': U['cats'].map(lambda c: '; '.join(c)), 'Lizenz(en) laut Commons': U['lic'], 'Für Klinik Trainer nutzbar': U['ok'], 'Dateiseite auf Commons': U['url']})
info = [('Katalog-ID', 'B25'), ('Datenbank', 'Wikimedia Commons – Dateien in medizinischen Kategorien'),
 ('Was ist das?', 'Freie Mediensammlung; hier Dateien aus medizinischen Kategorien (u. a. Radiopaedia-Bilder, Krankheiten, Dermatologie, Bildgebung, Histopathologie, Endoskopie, Augenheilkunde, Anatomie-Tafeln aus Gray’s Anatomy, medizinische Illustrationen). Dateinamen und Kategorien beschreiben den Inhalt.'),
 ('Umfang in diesem Katalog', f'{len(B):,} Dateien mit freier Lizenz (von {len(A):,} gelesenen); {len(st["seen_c"]):,} Kategorien gelesen, {len(st["queue"]):,} noch nicht gelesen (Teilstand, Fortsetzung mit dem Skript möglich)'.replace(',', '.')),
 ('Lizenz', 'Je Datei (aus den Lizenzkategorien der Datei gelesen). Mehrere Lizenzen = Auswahl möglich. Vor Nutzung Dateiseite öffnen: Urheber und genaue Lizenz stehen dort und müssen genannt werden. Bei CC BY-SA bearbeitete Fassung wieder unter CC BY-SA.'),
 ('Zitieren', 'Urheber, Titel, Lizenz mit Link, „via Wikimedia Commons“ (Angaben auf der Dateiseite).'), ('Startseite', 'https://commons.wikimedia.org/wiki/Category:Medicine'),
 ('So finde ich ein Bild', 'Spalte „Datei“ oder „Alle Kategorien“ filtern (englisch, z. B. „pneumothorax“), dann „Dateiseite“ öffnen.'),
 ('Hinweis', 'Wikimedia begrenzt automatische Abfragen stark; deshalb wurde langsam gelesen (Breitensuche über die Kategorien, flache Ebenen zuerst). Die Sammlung ist dadurch nicht vollständig.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'MediaWiki-API von Commons: Kategoriemitglieder, sichtbare Kategorien, Lizenzkategorien')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B25_Wikimedia-Commons-Medizin.xlsx'), info, [dict(name='Dateien', df=B, url=['Dateiseite auf Commons'],
  widths={'Datei (Titel auf Commons)': 60, 'Gefunden in Kategorie': 40, 'Alle Kategorien der Datei': 70, 'Lizenz(en) laut Commons': 30, 'Dateiseite auf Commons': 70})])
kat.register('B25', [(k, v, 'Gefunden in Kategorie', None) for k, v in collections.Counter(U['cat']).most_common(500)])
