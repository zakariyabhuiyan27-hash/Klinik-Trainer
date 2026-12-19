"""OpenStax Anatomy and Physiology 2e (CC BY 4.0): alle Abbildungen mit Kapitel, Abschnitt, Bildunterschrift und Bilddatei."""
import kat, pandas as pd, os, re, html
R = '/home/user/openstax/osbooks-anatomy-physiology'
col = open(f'{R}/collections/anatomy-and-physiology-2e.collection.xml', encoding='utf-8').read()
txt = lambda s: ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', s or '')).split())
def slug(t): return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')
import xml.etree.ElementTree as ET
NS = {'col': 'http://cnx.rice.edu/collxml', 'md': 'http://cnx.rice.edu/mdml'}
chapters = []
def walk(el):
    for sc in el.findall('col:content/col:subcollection', NS) + el.findall('col:subcollection', NS):
        mods = [m.get('document') for m in sc.findall('col:content/col:module', NS)]
        if mods: chapters.append((sc.findtext('md:title', '', NS), mods))
        walk(sc)
walk(ET.fromstring(col))
rows = []
for chap, (ctitle, mods) in enumerate(chapters, 1):
    sec = 0
    for m in mods:
        f = f'{R}/modules/{m}/index.cnxml'
        if not os.path.exists(f): continue
        x = open(f, encoding='utf-8').read(); mt = txt((re.findall(r'<title>(.*?)</title>', x) or [''])[0])
        intro = 'class="introduction"' in x or mt.lower() == 'introduction'
        if not intro: sec += 1
        page = f'{chap}-introduction' if intro else f'{chap}-{sec}-{slug(mt)}'
        for n, fig in enumerate(re.findall(r'<figure\b(.*?)</figure>', x, re.S), 1):
            fid = (re.findall(r'^\s*[^>]*id="([^"]+)"', fig) or [None])[0]
            for src in re.findall(r'<image[^>]*src="([^"]+)"', fig)[:1]:
                rows.append({'Kapitel': f'{chap} {ctitle}', 'Abschnitt': ('Einleitung' if intro else f'{chap}.{sec} ') + ('' if intro else mt),
                  'Abbildung (Position im Abschnitt)': n, 'Bildunterschrift laut Buch (mit Bildnachweis)': txt((re.findall(r'<caption>(.*?)</caption>', fig, re.S) or [''])[0]),
                  'Alternativtext (alt)': txt((re.findall(r'<media[^>]*alt="([^"]*)"', fig) or [''])[0]) or None, 'Abbildungs-ID': fid,
                  'Bilddatei': src.split('/')[-1], 'Bilddatei (GitHub)': 'https://github.com/openstax/osbooks-anatomy-physiology/blob/main/media/' + src.split('/')[-1],
                  'Buchseite (openstax.org)': f'https://openstax.org/books/anatomy-and-physiology-2e/pages/{page}', 'Modul': m})
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B22'), ('Datenbank', 'OpenStax Anatomy and Physiology 2e (Rice University)'),
 ('Was ist das?', 'Freies Lehrbuch der Anatomie und Physiologie mit Zeichnungen, Fotos und Mikroskopbildern. Die Bildunterschrift enthält oft den Bildnachweis („credit: …“).'),
 ('Umfang in diesem Katalog', f'{len(B):,} Abbildungen in {B["Kapitel"].nunique()} Kapiteln'.replace(',', '.')),
 ('Lizenz', 'CC BY 4.0 → nutzbar: Ja. Achtung: Abbildungen mit Fremdnachweis („credit: …“, z. B. Wikimedia, Fotografen) können eigene Rechte haben → Bildnachweis prüfen.'),
 ('Zitieren', 'Betts JG, Young KA, Wise JA, et al. Anatomy and Physiology 2e. OpenStax, Houston (Texas) 2022. https://openstax.org/details/books/anatomy-and-physiology-2e'),
 ('Startseite', 'https://openstax.org/details/books/anatomy-and-physiology-2e'),
 ('So finde ich ein Bild', 'Bildunterschrift oder Kapitel filtern (englisch), dann „Buchseite“ öffnen oder die Bilddatei über GitHub herunterladen.'),
 ('Hinweis', 'Die Buchseiten-Links sind nach dem Adressschema von openstax.org aus Kapitelnummer und Abschnittstitel gebildet (von hier aus nicht aufrufbar, daher nicht geprüft). Die GitHub-Bildlinks zeigen auf die Originaldateien.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Quelltext des Buchs (CNXML) im öffentlichen GitHub-Repository openstax/osbooks-anatomy-physiology')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B22_OpenStax-Anatomie-Physiologie-Abbildungen.xlsx'), info, [dict(name='Abbildungen', df=B, url=['Bilddatei (GitHub)', 'Buchseite (openstax.org)'],
  widths={'Kapitel': 35, 'Abschnitt': 40, 'Bildunterschrift laut Buch (mit Bildnachweis)': 80, 'Alternativtext (alt)': 40, 'Bilddatei (GitHub)': 60, 'Buchseite (openstax.org)': 60})])
kat.register('B22', [(k, int(v), 'Kapitel', None) for k, v in B['Kapitel'].value_counts().items()])
