"""Servier Medical Art (CC BY 4.0): alle Illustrationen mit Titel, Kategorien, Schlagwörtern und Bild-Link (aus Sitemap + Bildseite)."""
import kat, pandas as pd, os, re, json, html
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'servier'); os.makedirs(D, exist_ok=True)
pages = []
for n in ['', '2', '3', '4', '5', '6']:
    r = kat.get(f'https://smart.servier.com/smart_image-sitemap{n}.xml')
    if r.status_code != 200: break
    pages += [u for u in re.findall(r'<loc>([^<]+)</loc>', r.text) if '/smart_image/' in u]
def one(u):
    c = os.path.join(D, re.sub(r'\W', '_', u.split('/smart_image/')[1]) + '.json')
    if os.path.exists(c): return json.load(open(c))
    h = kat.get(u).text
    a = lambda kind: [html.unescape(t.strip()) for t in re.findall(rf'<a [^>]*href="https://smart\.servier\.com/{kind}/[^"]*"[^>]*>([^<]+)</a>', h)]
    r = {'url': u, 'title': html.unescape((re.findall(r'<title>([^<]+)</title>', h) or [''])[0].replace(' - Servier Medical Art', '')),
         'img': (re.findall(r'property="og:image" content="([^"]+)"', h) or [None])[0],
         'desc': html.unescape((re.findall(r'property="og:description" content="([^"]+)"', h) or [''])[0]),
         'cat': list(dict.fromkeys(a('category'))), 'tag': list(dict.fromkeys(a('tag')))}
    json.dump(r, open(c, 'w')); return r
with ThreadPoolExecutor(8) as ex: R = list(ex.map(one, sorted(set(pages))))
B = pd.DataFrame({'Titel': [r['title'] for r in R], 'Kategorien': ['; '.join(r['cat']) for r in R], 'Schlagwörter (tags)': ['; '.join(r['tag']) for r in R],
  'Beschreibung laut Seite': [r['desc'] or None for r in R], 'Bildseite (Download PNG/PPT)': [r['url'] for r in R], 'Bilddatei (Vorschau/Original)': [r['img'] for r in R]}).sort_values(['Kategorien', 'Titel'])
info = [('Katalog-ID', 'B21'), ('Datenbank', 'Servier Medical Art (Les Laboratoires Servier)'),
 ('Was ist das?', 'Medizinische Zeichnungen zum Kombinieren (Organe, Zellen, Erreger, Geräte, Menschen, Abläufe), als PNG und PowerPoint.'),
 ('Umfang in diesem Katalog', f'{len(B):,} Bildseiten'.replace(',', '.')), ('Lizenz', 'CC BY 4.0, ausdrücklich auch kommerziell → nutzbar: Ja. Bildnachweis z. B. „Servier Medical Art, CC BY 4.0“.'),
 ('Startseite', 'https://smart.servier.com/'), ('So finde ich ein Bild', 'Spalten „Titel“, „Kategorien“ oder „Schlagwörter“ filtern (englisch), dann „Bildseite“ öffnen und dort herunterladen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Sitemaps smart_image-sitemap*.xml und die jeweilige Bildseite (Titel, Kategorie- und Schlagwort-Links, og:image)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B21_Servier-Medical-Art-Illustrationen.xlsx'), info, [dict(name='Illustrationen', df=B, url=['Bildseite (Download PNG/PPT)', 'Bilddatei (Vorschau/Original)'],
  widths={'Titel': 40, 'Kategorien': 45, 'Schlagwörter (tags)': 40, 'Beschreibung laut Seite': 40, 'Bildseite (Download PNG/PPT)': 60, 'Bilddatei (Vorschau/Original)': 70})])
import collections; cc = collections.Counter(c for r in R for c in r['cat'])
kat.register('B21', [(k, v, 'Kategorien', None) for k, v in cc.items()])
