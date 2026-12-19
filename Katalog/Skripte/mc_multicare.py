"""MultiCaRe (Zenodo 10079370, CC BY 4.0): echte Fälle aus PMC-Fallberichten + Bilder mit Bildunterschriften."""
import kat, pandas as pd, os
D = os.path.join(kat.DL, 'multicare')
md = pd.json_normalize(pd.read_parquet(f'{D}/metadata.parquet')['article_metadata'])
j = lambda x: '; '.join(x) if x is not None and len(x) else None
for c in ['mesh_terms', 'major_mesh_terms', 'keywords', 'authors']: md[c] = md[c].map(j)
md = md.set_index('pmcid')
cl = pd.read_csv(f'{D}/captions_and_labels.csv')
nimg = cl.groupby('patient_id').size()
cs = pd.read_parquet(f'{D}/cases.parquet')
cs = pd.DataFrame([dict(article_id=a, **c) for a, L in zip(cs['article_id'], cs['cases']) for c in L])
m = md.reindex(cs['article_id'])
F = pd.DataFrame({
 'Fall-ID (case_id)': cs['case_id'].values,
 'PMCID': cs['article_id'].values,
 'Titel des Fallberichts': m['title'].values,
 'Alter (Jahre; 0 = unter 1 Jahr)': pd.to_numeric(cs['age'], errors='coerce').values,
 'Geschlecht (gender)': cs['gender'].values,
 'Fallbeginn (erste ca. 400 Zeichen des Falltexts)': cs['case_text'].map(kat.anfang).values,
 'Schlüsselwörter (keywords)': m['keywords'].values,
 'MeSH-Begriffe (mesh_terms)': m['mesh_terms'].values,
 'Haupt-MeSH (major_mesh_terms)': m['major_mesh_terms'].values,
 'Fachzeitschrift': m['journal'].values,
 'Jahr': pd.to_numeric(m['year'], errors='coerce').values,
 'Lizenz des Artikels': m['license'].values,
 'Für Klinik Trainer nutzbar': m['license'].map(kat.nutzbar).values,
 'Bilder zu diesem Fall im MultiCaRe-Datensatz': cs['case_id'].map(nimg).fillna(0).astype(int).values,
 'Fälle im selben Artikel': m['case_amount'].values,
 'Link Artikel (PMC)': ['https://pmc.ncbi.nlm.nih.gov/articles/%s/' % a for a in cs['article_id']],
 'DOI': m['doi'].values, 'PMID': m['pmid'].values,

}).sort_values('Fall-ID (case_id)')
info = [
 ('Katalog-ID', 'F01 (Fälle) / B30 (Bilder) – MultiCaRe'),
 ('Datenbank', 'The MultiCaRe Dataset: A Multimodal Case Report Dataset with Clinical Cases, Labeled Images and Captions from Open Access PMC Articles, Version 1.0'),
 ('Was ist das?', 'Echte Patientenfälle aus frei zugänglichen Fallberichten (PubMed Central, 1990–2023). Jeder Artikel kann mehrere Fälle enthalten; jeder Fall hat eine eigene Fall-ID. Bilder stammen aus den Artikeln, mit Bildunterschrift und automatisch vergebenen Labels.'),
 ('Umfang laut Quelle', f'{len(cs):,} Fälle aus {md.shape[0]:,} Artikeln; {len(cl):,} Bilder (Teilbilder einzeln)'.replace(',', '.')),
 ('Lizenz des Datensatzes', 'CC BY 4.0 (Zusammenstellung). ABER: Jeder Fall und jedes Bild hat zusätzlich die Lizenz seines Ursprungsartikels (Spalte „Lizenz des Artikels“). Nur „Ja“ ist für Klinik Trainer kommerziell nutzbar; „Nein (nur nicht-kommerziell)“ nur als Anregung lesen, nicht übernehmen.'),
 ('Zitieren', 'Nievas Offidani, M., & Delrieux, C. (2023). The MultiCaRe Dataset (1.0). Zenodo. https://doi.org/10.5281/zenodo.10079370 – plus den jeweiligen Ursprungsartikel (Autoren, Titel, Zeitschrift, Lizenz).'),
 ('Startseite', 'https://zenodo.org/records/10079370'),
 ('So finde ich einen Fall', 'Blatt „Fälle“: Spalten Titel, Schlüsselwörter oder MeSH-Begriffe filtern (Textfilter „enthält“, englische Begriffe, z. B. „pneumonia“). Den Fall dann über „Link Artikel (PMC)“ öffnen. Den vollständigen Falltext gibt es im Artikel oder in cases.parquet des Datensatzes.'),
 ('So finde ich ein Bild', 'Datei „B30_MultiCaRe-Bilder“: Bildunterschrift oder Labels filtern. Das Bild steckt im Artikel (Link) und im Datensatz in der ZIP-Datei laut Spalte „Pfad im Datensatz“ (z. B. PMC3.zip → PMC3/PMC351/Datei.jpg).'),
 ('Stand der Abfrage', kat.STAND),
 ('Quelle der Metadaten', 'metadata.parquet, cases.parquet, captions_and_labels.csv von Zenodo-Record 10079370 (unverändert übernommen, nur Textanfang gekürzt)'),
 ('Volltext eines Falls', 'Im Artikel (Link) oder im Datensatz: cases.parquet, Eintrag mit der Fall-ID (Feld case_text).'),
 ('Hinweis', 'Alter und Geschlecht wurden von den Datensatz-Autoren automatisch aus dem Text gezogen und können falsch sein. „NO-CC CODE“ = frei zugänglich, aber Lizenz nicht maschinenlesbar → im Artikel nachsehen.'),
]
kat.write_book(os.path.join(kat.KAT, 'Faelle', 'F01_MultiCaRe-Faelle.xlsx'), info,
  [dict(name='Fälle', df=F, url=['Link Artikel (PMC)'], widths={'Titel des Fallberichts': 50, 'Fallbeginn (erste ca. 400 Zeichen des Falltexts)': 80,
   'Schlüsselwörter (keywords)': 35, 'MeSH-Begriffe (mesh_terms)': 40, 'Link Artikel (PMC)': 45, 'Fall-ID (case_id)': 17, 'PMCID': 13})])
# ---- Bilder (nur kommerziell nutzbare Lizenzen) ----
cl['ok'] = cl['license'].map(kat.nutzbar)
b = cl[cl['ok'].str.startswith('Ja')].copy()
ma = md.reindex(b['patient_id'].str.split('_').str[0])
B = pd.DataFrame({
 'Bild-Datei (file)': b['file'].values,
 'Pfad im Datensatz (ZIP → Ordner/Datei)': [f'{f[:4]}.zip → {f[:4]}/{f[:6]}/{f}' for f in b['file']],
 'Fall-ID': b['patient_id'].values,
 'PMCID': ma.index.values,
 'Bildunterschrift (caption)': b['caption'].values,
 'Bildart (image_type)': b['image_type'].map(kat.uniq_list).values,
 'Technik (image_technique)': b['image_technique'].map(kat.uniq_list).values,
 'Ansicht (image_view)': b['image_view'].map(kat.uniq_list).values,
 'Körperregion/Organ (site)': b['site'].map(kat.uniq_list).values,
 'Seite (laterality)': b['laterality'].map(kat.uniq_list).values,
 'Befundart (finding)': b['finding'].map(kat.uniq_list).values,
 'Färbung/Test (pathology_test)': b['pathology_test'].map(kat.uniq_list).values,
 'Titel des Fallberichts': ma['title'].values,
 'Lizenz': b['license'].values, 'Für Klinik Trainer nutzbar': b['ok'].values,
 'Originalbild im Artikel (main_image)': b['main_image'].values,
 'Link Artikel (PMC)': ['https://pmc.ncbi.nlm.nih.gov/articles/%s/' % a for a in ma.index],
}).sort_values('Bild-Datei (file)')
info_b = info[:4] + [('In diesem Katalog', f'Nur Bilder mit kommerziell nutzbarer Lizenz (CC BY, CC BY-SA, CC0, CC BY-ND): {len(B):,} von {len(cl):,}. Bilder aus NC-Artikeln sind bewusst weggelassen.'.replace(',', '.'))] + info[4:]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B30_MultiCaRe-Bilder.xlsx'), info_b,
  [dict(name='Bilder', df=B, url=['Link Artikel (PMC)'], widths={'Bild-Datei (file)': 40, 'Pfad im Datensatz (ZIP → Ordner/Datei)': 50,
   'Bildunterschrift (caption)': 80, 'Titel des Fallberichts': 45, 'Link Artikel (PMC)': 45})])
reg = []
for col, lab in [('image_type', 'Bildart (image_type)'), ('image_technique', 'Technik (image_technique)'), ('site', 'Körperregion/Organ (site)'), ('pathology_test', 'Färbung/Test (pathology_test)')]:
    for k, v in kat.label_counts(b[col].map(kat.uniq_list), '; ').items(): reg.append((k, int(v), lab))
kat.register('B30', reg)
