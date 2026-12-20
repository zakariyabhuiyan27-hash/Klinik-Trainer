"""B42: Abbildungen aus frei nutzbaren Fallberichten 2024–2026 (PMC Open Access), eine Zeile pro Abbildung, Dateien je Jahr."""
import kat, pandas as pd, os, glob, json
meta = {}
for f in glob.glob(os.path.join(kat.DL, 'epmc', '*.jsonl')):
    for l in open(f):
        x = json.loads(l)
        if x.get('pmcid') and str(x.get('year', '')).isdigit() and int(x['year']) >= 2024: meta[x['pmcid']] = x
F = pd.DataFrame([json.loads(l) for l in open(os.path.join(kat.DL, 'pmcfig', 'figs.jsonl'))]).drop_duplicates(['pmcid', 'fig_id', 'img'])
m = lambda k: F['pmcid'].map(lambda p: (meta.get(p) or {}).get(k))
S3 = 'https://pmc-oa-opendata.s3.amazonaws.com/'
B = pd.DataFrame({'Bild-Datei': F['img'], 'Abbildung': F['label'], 'Bildunterschrift (aus dem Artikel)': F['caption'], 'PMCID': F['pmcid'],
 'Titel des Fallberichts': m('title'), 'Jahr': F['year'], 'Fachzeitschrift': m('journal'), 'Lizenz laut Europe PMC': m('lic'), 'Für Klinik Trainer nutzbar': m('lic').map(kat.nutzbar),
 'Bild direkt (PMC-Spiegel auf AWS)': [S3 + f'{a}/{b}' if isinstance(b, str) else None for a, b in zip(F['folder'], F['img'])],
 'Abbildung im Artikel (PMC)': [f'https://pmc.ncbi.nlm.nih.gov/articles/{p}/' + (f'#{i}' if isinstance(i, str) else '') for p, i in zip(F['pmcid'], F['fig_id'])]})
B = B.sort_values(['Jahr', 'PMCID', 'Abbildung'])
B['Datei'] = B['Jahr'].clip(upper=2026)   # Heftjahr 2027 (online schon 2026) zur Datei 2026
narts = len(json.load(open(os.path.join(kat.DL, 'epmc_2024plus_ok.json'))))
for y in sorted(B['Datei'].unique()):
    df = B[B['Datei'] == y].drop(columns='Datei')
    info = [('Katalog-ID', f'B42 (Jahr {y}' + (', inkl. Heftjahr 2027' if y == 2026 else '') + ')'), ('Datenbank', 'Abbildungen aus frei zugänglichen Fallberichten in PubMed Central (PMC Open Access), ab 2024'),
     ('Was ist das?', 'Ergänzt MultiCaRe (B30, Fallberichte bis 2023): jede Abbildung aus Fallberichten der Jahre 2024–2026 mit kommerziell nutzbarer Lizenz, mit der Bildunterschrift aus dem Artikel, Titel, Zeitschrift und Direktlink zur Bilddatei.'),
     ('Umfang', f'{len(df):,} Abbildungen in dieser Datei; alle Jahre: {len(B):,} Abbildungen aus {B.PMCID.nunique():,} Fallberichten (geprüft wurden {narts:,} Fallberichte mit nutzbarer Lizenz)'.replace(',', '.')),
     ('Lizenz', 'Nur Artikel mit CC0, CC BY, CC BY-SA oder CC BY-ND (Spalte „Lizenz“). Bei CC BY-ND nichts ins Bild einzeichnen. Abbildungen können Rechte Dritter enthalten (Hinweis in der Bildunterschrift beachten).'),
     ('Zitieren', 'Autoren, Titel, Zeitschrift und Lizenz des Fallberichts (Link „Abbildung im Artikel“).'),
     ('So finde ich ein Bild', 'Bildunterschrift oder Titel filtern (englisch, Textfilter „enthält“, z. B. „pneumothorax“), dann „Bild direkt“ oder „Abbildung im Artikel“ öffnen.'),
     ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'PMC-Open-Access-Spiegel auf AWS (Bucket pmc-oa-opendata): Ordnerliste und JATS-XML je Artikel, nur <fig>-Elemente; Lizenz, Titel und Zeitschrift aus Europe PMC (F02)')]
    kat.write_book(os.path.join(kat.KAT, 'Bilder', f'B42_{y}_Fallbericht-Bilder-PMC-{y}.xlsx'), info, [dict(name='Abbildungen', df=df, url=['Bild direkt (PMC-Spiegel auf AWS)', 'Abbildung im Artikel (PMC)'],
      widths={'Bild-Datei': 30, 'Bildunterschrift (aus dem Artikel)': 90, 'Titel des Fallberichts': 50, 'Fachzeitschrift': 28, 'Bild direkt (PMC-Spiegel auf AWS)': 60, 'Abbildung im Artikel (PMC)': 60})])
print('ohne Bilddatei:', int(B['Bild-Datei'].isna().sum()), 'ohne Bildunterschrift:', int(B['Bildunterschrift (aus dem Artikel)'].isna().sum()))
