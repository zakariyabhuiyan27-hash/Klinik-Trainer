"""CAMELYON16/17 (Radboud UMC, CC0): Ganzschnittbilder von Wächter-Lymphknoten bei Brustkrebs."""
import kat, pandas as pd, os
D = os.path.join(kat.DL, 'camelyon'); U = 'https://camelyon-dataset.s3.amazonaws.com/'
ref = pd.read_csv(kat.dl(U + 'CAMELYON16/evaluation/reference.csv', f'{D}/c16_reference.csv'))
ref = {r.image[:-4]: (r.type, r['class'], r.center) for _, r in ref.iterrows()}
st = pd.read_csv(f'{D}/CAMELYON17_stages.csv')
pst = {r.patient[:-4]: r.stage for r in st.itertuples() if r.patient.endswith('.zip')}
nst = {r.patient: (r.stage, r.center) for r in st.itertuples() if r.patient.endswith('.tif')}
NDE = {'negative': 'keine Metastase', 'itc': 'isolierte Tumorzellen (ITC, unter 0,2 mm)', 'micro': 'Mikrometastase (0,2–2 mm)', 'macro': 'Makrometastase (über 2 mm)',
       'Normal': 'keine Metastase (Normalgewebe)', 'Tumor': 'Metastase vorhanden'}
PDE = {'pN0': 'pN0 (keine Lymphknotenmetastase)', 'pN0(i+)': 'pN0(i+) (nur isolierte Tumorzellen)', 'pN1mi': 'pN1mi (nur Mikrometastasen)',
       'pN1': 'pN1 (Metastasen in 1–3 Lymphknoten)', 'pN2': 'pN2 (Metastasen in 4–9 Lymphknoten)'}
rows = []
for ds in ['CAMELYON16', 'CAMELYON17']:
    keys = [l.split('\t') for l in open(f'{D}/{ds}_keys.tsv') if '/images/' in l]
    ann = {l.split('\t')[0].split('/')[-1][:-4] for l in open(f'{D}/{ds}_keys.tsv') if '/annotations/' in l}
    for k, size in keys:
        f = k.split('/')[-1]; n = f[:-4]
        if ds == 'CAMELYON16':
            t, c, center = ref.get(n, (None, None, None)); pat = None
            lab = f'{t} / {c}' if t else None; labde = NDE.get(c, 'ohne Label') if c else 'ohne Label'
        else:
            s, c = nst.get(f, (None, None)); lab = s; labde = NDE.get(s) if s else 'ohne Label (Testteil)'; center = c
            pat = pst.get(f.split('_node')[0])
        rows.append({'Bild-Datei': f, 'Datensatz': ds, 'Befund laut Quelle': lab, 'Befund deutsch': labde,
            'pN-Stadium des Patienten (nur CAMELYON17)': (pat + ' = ' + PDE.get(pat, '')) if pat else None,
            'Zentrum (laut Quelle)': center, 'Tumor eingezeichnet (XML)': 'ja' if n in ann else 'nein',
            'Dateigröße (GB)': round(int(size) / 1e9, 2), 'Pfad (AWS-Bucket)': 's3://camelyon-dataset/' + k, 'Direkter Download': U + k})
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B12'), ('Datenbank', 'CAMELYON16 und CAMELYON17 (Radboud University Medical Center, Nijmegen)'),
 ('Was ist das?', 'Ganzschnittbilder (vollständig eingescannte HE-Schnitte, Hämatoxylin-Eosin-Färbung) von Wächter-Lymphknoten bei Brustkrebs. Gesucht wird, ob Metastasen (Absiedlungen des Brustkrebses) im Lymphknoten sind. Format: großes TIFF (mehrere GB, mit ASAP oder QuPath öffnen).'),
 ('Umfang laut Quelle', 'CAMELYON16: 399 Bilder (159 normal, 111 Tumor, 129 Test). CAMELYON17: 1.000 Bilder von 200 Patientinnen aus 5 Zentren; 500 davon mit Lymphknoten-Label.'),
 ('Lizenz', 'CC0 (laut license.txt im Bucket) → nutzbar: Ja'),
 ('Zitieren', 'Ehteshami Bejnordi B, et al. JAMA 2017;318(22):2199–2210 (CAMELYON16); Bándi P, et al. IEEE TMI 2019 (CAMELYON17). Quelle: Computational Pathology Group, Radboud UMC.'),
 ('Startseite / Download', 'https://registry.opendata.aws/camelyon/ (freier Download ohne Anmeldung, z. B. mit „aws s3 cp --no-sign-request“ oder direktem Link)'),
 ('So finde ich ein Bild', 'Spalte „Befund deutsch“ filtern (z. B. „Makrometastase“), dann „Direkter Download“ öffnen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Dateiliste des AWS-Buckets camelyon-dataset, CAMELYON16/evaluation/reference.csv, CAMELYON17/stages.csv')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B12_CAMELYON-Lymphknoten-Histologie.xlsx'), info,
  [dict(name='Bilder', df=B, url=['Direkter Download'], widths={'Befund deutsch': 40, 'pN-Stadium des Patienten (nur CAMELYON17)': 45, 'Pfad (AWS-Bucket)': 55, 'Direkter Download': 75})])
kat.register('B12', [(k, int(v), 'Befund deutsch', k) for k, v in B['Befund deutsch'].value_counts().items()])
