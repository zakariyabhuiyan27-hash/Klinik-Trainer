"""F02: alle frei zugänglichen Fallberichte (Europe PMC, alle Jahre), eine Zeile pro Artikel, aufgeteilt nach Jahren."""
import kat, pandas as pd, os, glob, json, collections
D = os.path.join(kat.DL, 'epmc'); seen = {}
for f in sorted(glob.glob(f'{D}/*.jsonl')):
    for l in open(f):
        x = json.loads(l); k = x.get('pmcid') or f"{x.get('src')}:{x.get('id')}"
        seen.setdefault(k, x)
A = pd.DataFrame(seen.values())
mc = set(pd.read_parquet(os.path.join(kat.DL, 'multicare', 'metadata.parquet'), columns=['article_id'])['article_id'])
j = lambda v: '; '.join(str(x) for x in v if x) if isinstance(v, list) and v else None
link = lambda r: f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/" if r.get('pmcid') else f"https://europepmc.org/article/{r.get('src')}/{r.get('id')}"
A['Jahr'] = pd.to_numeric(A['year'], errors='coerce')
B = pd.DataFrame({'PMCID': A['pmcid'], 'PMID': A['pmid'], 'Titel des Fallberichts': A['title'], 'Jahr': A['Jahr'], 'Fachzeitschrift': A['journal'], 'Autoren (erste drei)': A['authors'],
 'Zusammenfassung (Anfang, ca. 300 Zeichen)': A['abs'], 'MeSH-Begriffe': A['mesh'].map(j), 'Haupt-MeSH': A['mesh_major'].map(j), 'Schlüsselwörter': A['kw'].map(j),
 'Lizenz laut Europe PMC': A['lic'], 'Für Klinik Trainer nutzbar': A['lic'].map(kat.nutzbar), 'Schon in F01 (MultiCaRe, mit Einzelfällen)': A['pmcid'].isin(mc).map({True: 'ja', False: 'nein'}),
 'Link zum Artikel': A.apply(link, axis=1), 'DOI': A['doi']}).sort_values(['Jahr', 'PMCID'])
info0 = [('Datenbank', 'Europe PMC – alle frei zugänglichen Fallberichte (Publikationstyp „Case Reports“, Open Access)'),
 ('Was ist das?', 'Eine Zeile pro Fallbericht (Artikel) mit Titel, Jahr, Zeitschrift, Anfang der Zusammenfassung, MeSH-Begriffen, Schlüsselwörtern, Lizenz und Link. Ein Artikel kann mehrere Patienten enthalten. Für 1990–2023 gibt es in F01 (MultiCaRe) zusätzlich Einzelfälle mit Alter, Geschlecht und Falltext.'),
 ('Lizenz', 'Je Artikel (Spalte „Lizenz laut Europe PMC“). Nur „Ja“ übernehmen; NC-Artikel höchstens als Anregung lesen. Leere Lizenz = im Artikel nachsehen.'),
 ('Zitieren', 'Jeweiliger Fallbericht (Autoren, Titel, Zeitschrift, DOI, Lizenz). Suche über Europe PMC (https://europepmc.org).'),
 ('So finde ich einen Fall', 'Spalten Titel, MeSH-Begriffe oder Schlüsselwörter filtern (englisch, Textfilter „enthält“), dann „Link zum Artikel“ öffnen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Europe-PMC-REST-Schnittstelle, Abfrage PUB_TYPE:"Case Reports" AND OPEN_ACCESS:y, je Erscheinungsjahr; Felder unverändert, Zusammenfassung gekürzt')]
TEILE = [('a', 0, 2009), ('b', 2010, 2015), ('c', 2016, 2019), ('d', 2020, 2022), ('e', 2023, 2024), ('f', 2025, 2026)]
for t, a, b in TEILE:
    df = B[(B['Jahr'].fillna(0) >= a) & (B['Jahr'].fillna(0) <= b)] if a else B[B['Jahr'].fillna(0) <= b]
    info = [('Katalog-ID', f'F02{t} (Teil {t.upper()}: Jahre {"bis " + str(b) if not a else str(a) + "–" + str(b)})')] + info0[:2] + \
           [('Umfang', f'{len(df):,} Fallberichte in dieser Datei; alle Teile zusammen: {len(B):,} (davon nutzbar „Ja“: {int(B["Für Klinik Trainer nutzbar"].str.startswith("Ja").sum()):,})'.replace(',', '.'))] + info0[2:]
    kat.write_book(os.path.join(kat.KAT, 'Faelle', f'F02{t}_Fallberichte-EuropePMC-{("bis-" + str(b)) if not a else f"{a}-{b}"}.xlsx'), info, [dict(name='Fallberichte', df=df, url=['Link zum Artikel'],
      widths={'Titel des Fallberichts': 60, 'Zusammenfassung (Anfang, ca. 300 Zeichen)': 70, 'MeSH-Begriffe': 45, 'Haupt-MeSH': 35, 'Schlüsselwörter': 40, 'Link zum Artikel': 48, 'Fachzeitschrift': 30})])
cnt = collections.Counter(m for v in A['mesh_major'] if isinstance(v, list) for m in v)
kat.register('F02', [(k, v, 'Haupt-MeSH', None) for k, v in cnt.most_common(600)])
