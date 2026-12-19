"""CDC PHIL: Excel aus den gelesenen Detailseiten (nur gemeinfreie Bilder; urheberrechtlich geschützte weggelassen)."""
import kat, pandas as pd, os, json, collections
rows = {}
for l in open(os.path.join(kat.DL, 'phil', 'phil.jsonl')):
    x = json.loads(l)
    if not x.get('missing'): rows[x['pid']] = x
A = pd.DataFrame(sorted(rows.values(), key=lambda x: x['pid']))
pd_ = A['copyright'].fillna('').str.contains('public domain', case=False) & ~A['copyright'].fillna('').str.contains('copyright protected', case=False)
U = A[pd_]
GEN = {'Diseases', 'Organisms', 'Anatomy', 'Persons', 'Geographic Locations', 'Age Groups', 'Viruses', 'Bacteria', 'Eukaryota', 'Phenomena and Processes',
       'Analytical, Diagnostic and Therapeutic Techniques and Equipment', 'Health Care', 'Chemicals and Drugs', 'Information Science', 'Disciplines and Occupations'}
B = pd.DataFrame({'PHIL-ID': U['pid'], 'Bildunterschrift laut CDC (Caption)': U['caption'],
 'MeSH-Begriffe der CDC (Schlagwort-Baum)': U['mesh'].map(lambda m: '; '.join(t for t in m if t not in GEN)), 'Bildquelle (Content Provider)': U['provider'],
 'Fotograf (Photo Credit)': U['credit'].replace('', None), 'Jahr': U['date'], 'Rechte': 'gemeinfrei (Public Domain); Bildnachweis „CDC/Fotograf“ erbeten',
 'Bildseite (Download auch in hoher Auflösung)': 'https://phil.cdc.gov/Details.aspx?pid=' + U['pid'].astype(str)})
info = [('Katalog-ID', 'B24'), ('Datenbank', 'CDC Public Health Image Library (PHIL), Centers for Disease Control and Prevention, USA'),
 ('Was ist das?', 'Fotos, Mikroskop- und Elektronenmikroskop-Bilder sowie Illustrationen zu Infektionskrankheiten und öffentlicher Gesundheit (Hautbefunde, Erreger, Überträger, Labor, historische Bilder). Jedes Bild hat eine ausführliche Bildunterschrift und MeSH-Schlagwörter.'),
 ('Umfang in diesem Katalog', f'{len(B):,} gemeinfreie Bilder; {int((~pd_).sum()):,} urheberrechtlich geschützte Bilder weggelassen; gelesen wurden die Bildnummern 1 bis {int(A.pid.max()):,}'.replace(',', '.')),
 ('Lizenz', 'Gemeinfrei (Public Domain) → nutzbar: Ja. Bildnachweis erbeten: „CDC/[Fotograf]“ und Hinweis auf die CDC-Webseite als Quelle (Text der CDC: Redistribution must credit CDC and, where known, the individual photographer).'),
 ('Startseite', 'https://phil.cdc.gov/'),
 ('So finde ich ein Bild', 'Bildunterschrift oder MeSH-Begriffe filtern (englisch, z. B. „measles“, „Koplik“), dann „Bildseite“ öffnen; dort gibt es das Bild in hoher Auflösung.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Detailseite jedes Bildes (Felder Caption, Content Provider, Creation Date, Photo Credit, MeSH, Copyright Restrictions), unverändert übernommen; sehr allgemeine MeSH-Oberbegriffe weggelassen')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B24_CDC-PHIL-Infektiologie-Bilder.xlsx'), info, [dict(name='Bilder', df=B, url=['Bildseite (Download auch in hoher Auflösung)'],
  widths={'Bildunterschrift laut CDC (Caption)': 90, 'MeSH-Begriffe der CDC (Schlagwort-Baum)': 60, 'Bildquelle (Content Provider)': 30, 'Bildseite (Download auch in hoher Auflösung)': 48})])
cnt = collections.Counter(t for m in U['mesh'] for t in set(m) if t not in GEN)
kat.register('B24', [(k, v, 'MeSH-Begriffe der CDC (Schlagwort-Baum)', None) for k, v in cnt.most_common(400)])
