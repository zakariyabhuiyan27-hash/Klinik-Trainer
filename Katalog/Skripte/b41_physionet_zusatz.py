"""PhysioNet-Zusatz: PTB Diagnostic ECG (mit klinischen Angaben je Aufnahme), LUDB, Challenge 2017 (Vorhofflimmern), Challenge 2016 (Herztöne)."""
import kat, pandas as pd, os, re, io
from concurrent.futures import ThreadPoolExecutor
S3 = 'https://physionet-open.s3.amazonaws.com/'; D = os.path.join(kat.DL, 'physionet', 'zusatz'); os.makedirs(D, exist_ok=True)
g = lambda p: kat.dl(S3 + p, os.path.join(D, p.replace('/', '_')))
# PTB Diagnostic
recs = [r.strip() for r in open(g('ptbdb/1.0.0/RECORDS')) if r.strip()]
with ThreadPoolExecutor(12) as ex: heas = list(ex.map(lambda r: open(g(f'ptbdb/1.0.0/{r}.hea'), errors='replace').read(), recs))
RDE = {'Myocardial infarction': 'Myokardinfarkt (Herzinfarkt)', 'Healthy control': 'gesunde Kontrollperson', 'Cardiomyopathy': 'Kardiomyopathie (Herzmuskelerkrankung)',
       'Heart failure (NYHA 2)': 'Herzinsuffizienz NYHA 2', 'Heart failure (NYHA 3)': 'Herzinsuffizienz NYHA 3', 'Heart failure (NYHA 4)': 'Herzinsuffizienz NYHA 4',
       'Bundle branch block': 'Schenkelblock', 'Dysrhythmia': 'Herzrhythmusstörung', 'Hypertrophy': 'Hypertrophie (Wandverdickung)', 'Valvular heart disease': 'Herzklappenerkrankung',
       'Myocarditis': 'Myokarditis (Herzmuskelentzündung)', 'Palpitation': 'Herzklopfen', 'Stable angina': 'stabile Angina pectoris', 'Unstable angina': 'instabile Angina pectoris', 'n/a': 'keine Angabe'}
P = []
for r, h in zip(recs, heas):
    kv = {}
    for l in h.splitlines():
        m = re.match(r'#\s*([^:]+):\s*(.*)', l)
        if m and m.group(2).strip(): kv[m.group(1).strip()] = m.group(2).strip()
    reason = kv.get('Reason for admission')
    P.append({'Aufnahme': r, 'Patient': r.split('/')[0], 'Alter': kv.get('age'), 'Geschlecht': kv.get('sex'), 'Aufnahmegrund (Reason for admission)': reason,
      'Aufnahmegrund deutsch': RDE.get(reason), 'Akuter Infarkt: Lokalisation': kv.get('Acute infarction (localization)'), 'Früherer Infarkt: Lokalisation': kv.get('Former infarction (localization)'),
      'Weitere Diagnosen': kv.get('Additional diagnoses'), 'Raucher': kv.get('Smoker'), 'Alle klinischen Angaben laut Kopfdatei': ' | '.join(f'{k}: {v}' for k, v in kv.items() if k not in ('age', 'sex')),
      'Direkter Download (.dat)': f'{S3}ptbdb/1.0.0/{r}.dat'})
P = pd.DataFrame(P)
# LUDB
L = pd.read_csv(g('ludb/1.0.1/ludb.csv')); L.insert(0, 'Pfad im Datensatz', 'ludb/1.0.1/data/' + L.iloc[:, 0].astype(str))
lud_lic = open(g('ludb/1.0.1/LICENSE.txt')).read().strip().splitlines()[0]
# Challenge 2017
C7 = pd.read_csv(g('challenge-2017/1.0.0/REFERENCE-v3.csv'), header=None, names=['Aufnahme', 'Label'])
C7['Bedeutung'] = C7['Label'].map({'N': 'normaler Sinusrhythmus', 'A': 'Vorhofflimmern', 'O': 'anderer Rhythmus', '~': 'zu verrauscht zum Beurteilen'})
C7['Pfad im Datensatz'] = 'challenge-2017/1.0.0/training/' + C7['Aufnahme']; C7['Direkter Download (.mat)'] = S3 + 'challenge-2017/1.0.0/training/' + C7['Aufnahme'] + '.mat'
# Challenge 2016
C6 = []
for s in 'abcdef':
    try:
        t = pd.read_csv(io.StringIO(kat.get(f'{S3}challenge-2016/1.0.0/training-{s}/REFERENCE.csv').text), header=None, names=['Aufnahme', 'Label'])
        t['Teil'] = f'training-{s}'; C6.append(t)
    except Exception: pass
C6 = pd.concat(C6); C6['Bedeutung'] = C6['Label'].map({-1: 'normal', 1: 'auffällig (krankhaft)'})
C6['Direkter Download (.wav)'] = S3 + 'challenge-2016/1.0.0/' + C6['Teil'] + '/' + C6['Aufnahme'] + '.wav'
info = [('Katalog-ID', 'B41'), ('Inhalt', 'Vier weitere frei zugängliche PhysioNet-Datenbanken, je ein Blatt.'),
 ('PTB Diagnostic ECG Database', f'{len(P)} 12-Kanal-EKGs (plus 3 Frank-Ableitungen) von {P.Patient.nunique()} Personen (PTB Berlin) mit klinischer Zusammenfassung je Aufnahme: Aufnahmegrund (z. B. Herzinfarkt mit Lokalisation), weitere Diagnosen, Vorgeschichte, Medikamente, Herzkatheter- und Echobefund. Startseite: https://physionet.org/content/ptbdb/1.0.0/ – Zitieren: Bousseljot R, Kreiseler D, Schnabel A. Biomed Tech 1995;40(S1):317. Lizenz: im AWS-Spiegel keine LICENSE.txt; auf der Webseite bestätigen (klassische PhysioBank-Datenbanken stehen meist unter ODC-BY 1.0).'),
 ('LUDB (Lobachevsky University Electrocardiography Database)', f'{len(L)} 12-Kanal-EKGs (10 s) mit Rhythmus, Herzachse, Leitungsstörungen, Hypertrophie, Ischämie u. a.; Wellen (P, QRS, T) von Kardiologen markiert. Lizenz laut LICENSE.txt: {lud_lic}. Startseite: https://physionet.org/content/ludb/1.0.1/ – Zitieren: Kalyakulina AI, et al. IEEE Access 2020;8:186181–186190.'),
 ('PhysioNet/CinC Challenge 2017', f'{len(C7):,} kurze Einkanal-EKGs (Handgerät AliveCor, 9–60 s), eingeteilt in normal, Vorhofflimmern, anderer Rhythmus, verrauscht. Startseite: https://physionet.org/content/challenge-2017/1.0.0/ – Lizenz auf der Webseite bestätigen.'.replace(',', '.')),
 ('PhysioNet/CinC Challenge 2016', f'{len(C6):,} Herzton-Aufnahmen (Phonokardiogramme) aus 6 Quellen, eingeteilt in normal oder auffällig. Startseite: https://physionet.org/content/challenge-2016/1.0.0/ – Lizenz auf der Webseite bestätigen.'.replace(',', '.')),
 ('Für Klinik Trainer nutzbar', 'LUDB laut Lizenzdatei; die anderen drei: Lizenz auf der jeweiligen Webseite bestätigen, bevor Material übernommen wird.'),
 ('Zitieren (alle)', 'Datenbank laut Webseite + Goldberger AL, et al. PhysioBank, PhysioToolkit, and PhysioNet. Circulation 2000;101(23):e215–e220.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'PhysioNet-Spiegel auf AWS: RECORDS und Kopfdateien (PTB), ludb.csv, REFERENCE-v3.csv (2017), REFERENCE.csv je Teil (2016)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B41_PhysioNet-Zusatz-PTB-LUDB-Challenges.xlsx'), info, [
 dict(name='PTB Diagnostic EKG', df=P, url=['Direkter Download (.dat)'], widths={'Aufnahmegrund (Reason for admission)': 30, 'Aufnahmegrund deutsch': 35, 'Weitere Diagnosen': 40, 'Alle klinischen Angaben laut Kopfdatei': 90, 'Direkter Download (.dat)': 70}),
 dict(name='LUDB EKG', df=L), dict(name='Challenge 2017 Vorhofflimmern', df=C7, url=['Direkter Download (.mat)'], widths={'Direkter Download (.mat)': 75}),
 dict(name='Challenge 2016 Herztöne', df=C6, url=['Direkter Download (.wav)'], widths={'Direkter Download (.wav)': 75})])
kat.register('B41', [(k, int(v), 'PTB: Aufnahmegrund (Reason for admission)', RDE.get(k)) for k, v in P['Aufnahmegrund (Reason for admission)'].value_counts().items()] +
  [(f'Challenge 2017: {k}', int(v), 'Challenge 2017: Label', b) for (k, b), v in C7.groupby(['Label', 'Bedeutung']).size().items()] +
  [(f'Challenge 2016: {b}', int(v), 'Challenge 2016: Label', 'Herzton ' + b) for b, v in C6['Bedeutung'].value_counts().items()])
