"""MIT-BIH Arrhythmia (B17), CirCor DigiScope Herztöne (B18), CHB-MIT Kinder-EEG (B19) – PhysioNet-Spiegel auf AWS."""
import kat, pandas as pd, os, re, collections, wfdb
S3 = 'https://physionet-open.s3.amazonaws.com/'; D = os.path.join(kat.DL, 'physionet'); K = os.path.join(kat.KAT, 'Bilder')
f = lambda p: kat.dl(S3 + p, os.path.join(D, p.replace('/', '_')))
# ---------- B17 MIT-BIH ----------
BEAT = {'N': 'Normalschlag', 'L': 'Linksschenkelblock-Schlag', 'R': 'Rechtsschenkelblock-Schlag', 'A': 'Vorhof-Extrasystole', 'a': 'abweichend geleitete Vorhof-Extrasystole',
 'J': 'AV-Knoten-Extrasystole', 'S': 'supraventrikuläre Extrasystole', 'V': 'ventrikuläre Extrasystole', 'F': 'Fusionsschlag (Kammer + normal)', '!': 'Kammerflattern-Welle',
 'e': 'Vorhof-Ersatzschlag', 'j': 'AV-Knoten-Ersatzschlag', 'E': 'Kammer-Ersatzschlag', '/': 'Schrittmacher-Schlag', 'f': 'Fusion Schrittmacher + normal', 'Q': 'nicht zuordenbar', 'x': 'nicht übergeleitete P-Welle'}
RHY = {'(AB': 'Vorhof-Bigeminus', '(AFIB': 'Vorhofflimmern', '(AFL': 'Vorhofflattern', '(B': 'Kammer-Bigeminus', '(BII': 'AV-Block 2. Grades', '(IVR': 'idioventrikulärer Rhythmus',
 '(N': 'Sinusrhythmus', '(NOD': 'AV-Knoten-Rhythmus', '(P': 'Schrittmacher-Rhythmus', '(PREX': 'Präexzitation (WPW)', '(SBR': 'Sinusbradykardie', '(SVTA': 'supraventrikuläre Tachykardie',
 '(T': 'Kammer-Trigeminus', '(VFL': 'Kammerflattern', '(VT': 'Kammertachykardie'}
recs = [r.strip() for r in open(f('mitdb/1.0.0/RECORDS')) if r.strip()]; rows = []
for r in recs:
    for ext in ('hea', 'atr'): f(f'mitdb/1.0.0/{r}.{ext}')
    hea = open(os.path.join(D, f'mitdb_1.0.0_{r}.hea')).read().splitlines()
    com = [l[1:].strip() for l in hea if l.startswith('#')]
    leads = ', '.join(l.split()[-1] for l in hea[1:] if l and not l.startswith('#'))
    a = wfdb.rdann(os.path.join(D, f'mitdb_1.0.0_{r}'), 'atr')
    bc = collections.Counter(s for s in a.symbol if s in BEAT)
    rh = collections.Counter(n.strip('\x00') for n in a.aux_note if n.startswith('('))
    m = re.match(r'(\d+|\?+)\s+([MF?])', com[0]) if com else None
    rows.append({'Aufnahme': r, 'Alter': m.group(1) if m else None, 'Geschlecht': {'M': 'männlich', 'F': 'weiblich'}.get(m.group(2)) if m else None,
      'Medikamente (Kopfzeile)': com[1] if len(com) > 1 else None, 'Weitere Angaben der Quelle': ' | '.join(com[2:]) or None, 'Ableitungen': leads,
      'Rhythmen laut Annotation (deutsch)': '; '.join(f'{RHY.get(k, k)} ({k[1:]})' for k in rh),
      'Herzschläge nach Typ (Anzahl)': '; '.join(f'{BEAT[k]} ({k}): {v}' for k, v in bc.most_common()),
      'Pfad im Datensatz': f'mitdb/1.0.0/{r}  (.dat = Signal, .hea = Kopf, .atr = Annotation)', 'Direkter Download (.dat)': f'{S3}mitdb/1.0.0/{r}.dat'})
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B17'), ('Datenbank', 'MIT-BIH Arrhythmia Database (Version 1.0.0)'),
 ('Was ist das?', '48 Ausschnitte (je 30 Minuten, 2 Ableitungen) aus Langzeit-EKGs von 47 Personen (Boston, 1975–1979); jeder Herzschlag ist von Kardiologen markiert, dazu Rhythmus-Abschnitte (z. B. Vorhofflimmern, Kammertachykardie).'),
 ('Umfang laut Quelle', '48 Aufnahmen, rund 110.000 markierte Herzschläge'), ('Lizenz', 'Open Data Commons Attribution License v1.0 (ODC-BY 1.0) laut PhysioNet → nutzbar: Ja'),
 ('Zitieren', 'Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. IEEE Eng in Med and Biol 20(3):45–50 (2001). Plus PhysioNet (Goldberger et al. 2000).'),
 ('Startseite', 'https://physionet.org/content/mitdb/1.0.0/'), ('Download ohne Anmeldung (AWS)', 'https://physionet-open.s3.amazonaws.com/mitdb/1.0.0/'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Kopfdateien (.hea, Kommentarzeilen mit Alter/Geschlecht/Medikamenten) und Referenz-Annotationen (.atr), gezählt nach den Symbolen der Quelle')]
kat.write_book(f'{K}/B17_MIT-BIH-Arrhythmie-EKG.xlsx', info, [dict(name='Aufnahmen', df=B, url=['Direkter Download (.dat)'],
  widths={'Rhythmen laut Annotation (deutsch)': 50, 'Herzschläge nach Typ (Anzahl)': 70, 'Pfad im Datensatz': 50, 'Direkter Download (.dat)': 55, 'Weitere Angaben der Quelle': 40})])
rc = collections.Counter(); [rc.update(x.split('; ')) for x in B['Rhythmen laut Annotation (deutsch)'] if x]
kat.register('B17', [(k, v, 'Rhythmen laut Annotation (Anzahl Aufnahmen)', k) for k, v in rc.items()])
# ---------- B18 CirCor ----------
t = pd.read_csv(f('circor-heart-sound/1.0.3/training_data.csv'))
R = collections.defaultdict(list)
for l in open(f('circor-heart-sound/1.0.3/RECORDS')):
    l = l.strip()
    if l: R[l.split('/')[-1].split('_')[0]].append(l.split('/')[-1])
LOC = {'AV': 'Aortenklappe', 'PV': 'Pulmonalklappe', 'TV': 'Trikuspidalklappe', 'MV': 'Mitralklappe', 'Phc': 'andere Stelle'}
AGE = {'Neonate': 'Neugeborenes', 'Infant': 'Säugling', 'Child': 'Kind', 'Adolescent': 'Jugendliche(r)', 'Young Adult': 'junge(r) Erwachsene(r)'}
MUR = {'Present': 'Herzgeräusch vorhanden', 'Absent': 'kein Herzgeräusch', 'Unknown': 'unklar'}
cols = {c: c for c in t.columns}
B = pd.DataFrame({'Patient-ID': t['Patient ID'], 'Altersgruppe': t['Age'], 'Altersgruppe deutsch': t['Age'].map(AGE), 'Geschlecht': t['Sex'],
 'Größe (cm)': t['Height'], 'Gewicht (kg)': t['Weight'], 'Schwanger': t['Pregnancy status'].map({True: 'ja', False: 'nein'}),
 'Herzgeräusch (Murmur)': t['Murmur'], 'Herzgeräusch deutsch': t['Murmur'].map(MUR), 'Ort des Geräuschs': t['Murmur locations'],
 'Am lautesten an': t['Most audible location'], 'Systolisch: Zeitpunkt': t['Systolic murmur timing'], 'Systolisch: Form': t['Systolic murmur shape'],
 'Systolisch: Lautstärke (Grad)': t['Systolic murmur grading'], 'Systolisch: Tonhöhe': t['Systolic murmur pitch'], 'Systolisch: Klang': t['Systolic murmur quality'],
 'Diastolisch: Zeitpunkt': t['Diastolic murmur timing'], 'Diastolisch: Form': t['Diastolic murmur shape'], 'Diastolisch: Lautstärke (Grad)': t['Diastolic murmur grading'],
 'Diastolisch: Tonhöhe': t['Diastolic murmur pitch'], 'Diastolisch: Klang': t['Diastolic murmur quality'], 'Klinisches Ergebnis (Outcome)': t['Outcome'],
 'Abhörstellen (Recording locations)': t['Recording locations:'],
 'Tonaufnahmen (.wav) im Ordner training_data/': [', '.join(x + '.wav' for x in R.get(str(p), [])) for p in t['Patient ID']],
 'Ordner (Download ohne Anmeldung)': S3 + 'circor-heart-sound/1.0.3/training_data/'})
info = [('Katalog-ID', 'B18'), ('Datenbank', 'The CirCor DigiScope Phonocardiogram Dataset (Version 1.0.3)'),
 ('Was ist das?', 'Herzton-Aufnahmen (digitales Stethoskop) von Kindern und Jugendlichen in Nordost-Brasilien (Screening-Kampagnen 2014 und 2015), an bis zu 4 Abhörstellen; Herzgeräusche von Experten beschrieben (Zeitpunkt, Form, Lautstärke, Tonhöhe, Klang).'),
 ('Umfang laut Quelle', f'Öffentlicher Teil: {len(t)} Patienten, {sum(len(v) for v in R.values()):,} Aufnahmen (der Gesamtdatensatz hat 5.272 Aufnahmen von 1.568 Patienten; der Rest ist nicht öffentlich)'.replace(',', '.')),
 ('Lizenz', 'Open Data Commons Attribution License v1.0 (ODC-BY 1.0) laut LICENSE.txt → nutzbar: Ja'),
 ('Zitieren', 'Oliveira J, Renna F, Costa PD, et al. The CirCor DigiScope Dataset: From Murmur Detection to Murmur Classification. IEEE J Biomed Health Inform 26(6):2524–2535 (2022). Plus PhysioNet.'),
 ('Startseite', 'https://physionet.org/content/circor-heart-sound/1.0.3/'),
 ('Abkürzungen', 'AV = Aortenklappe, PV = Pulmonalklappe, TV = Trikuspidalklappe, MV = Mitralklappe, Phc = andere Stelle. Lautstärke I/VI bis VI/VI nach Levine.'),
 ('So finde ich eine Aufnahme', 'Spalte „Herzgeräusch deutsch“ und „Systolisch: …“ filtern; Datei aus „Tonaufnahmen“ im Ordner-Link öffnen (Ordner-Link + Dateiname).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'training_data.csv und RECORDS (PhysioNet-Spiegel auf AWS)')]
kat.write_book(f'{K}/B18_CirCor-Herztoene-Kinder.xlsx', info, [dict(name='Patienten', df=B, url=['Ordner (Download ohne Anmeldung)'],
  widths={'Tonaufnahmen (.wav) im Ordner training_data/': 50, 'Ordner (Download ohne Anmeldung)': 70})])
kat.register('B18', [(f'Murmur {k}', int(v), 'Herzgeräusch (Murmur)', MUR.get(k)) for k, v in t['Murmur'].value_counts().items()] +
  [(f'Systolic murmur: {k}', int(v), 'Systolisch: Zeitpunkt', None) for k, v in t['Systolic murmur timing'].value_counts().items()])
# ---------- B19 CHB-MIT ----------
info_s = {}
for l in open(f('chbmit/1.0.0/SUBJECT-INFO')).read().splitlines()[1:]:
    p = l.split()
    if len(p) >= 3: info_s[p[0]] = (p[1], p[2])
rows = []
for c in sorted({r.split('/')[0] for r in open(f('chbmit/1.0.0/RECORDS')).read().split()}):
    txt = open(f(f'chbmit/1.0.0/{c}/{c}-summary.txt'), errors='replace').read()
    for blk in txt.split('File Name:')[1:]:
        fn = blk.split()[0]
        st = re.findall(r'Seizure(?: \d+)? Start Time:\s*(\d+)', blk); en = re.findall(r'Seizure(?: \d+)? End Time:\s*(\d+)', blk)
        g = info_s.get(c, info_s.get(c[:5], (None, None)))
        rows.append({'EEG-Datei': fn, 'Patient (Fall)': c, 'Geschlecht': {'F': 'weiblich', 'M': 'männlich'}.get(g[0], g[0]), 'Alter (Jahre)': g[1],
          'Beginn (Uhrzeit)': (re.search(r'File Start Time:\s*(\S+)', blk) or [None, None])[1], 'Ende (Uhrzeit)': (re.search(r'File End Time:\s*(\S+)', blk) or [None, None])[1],
          'Anzahl Anfälle in Datei': len(st), 'Anfälle (Sekunde Beginn–Ende)': '; '.join(f'{a}–{b} s' for a, b in zip(st, en)) or None,
          'Pfad im Datensatz': f'chbmit/1.0.0/{c}/{fn}', 'Direkter Download (.edf)': f'{S3}chbmit/1.0.0/{c}/{fn}'})
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B19'), ('Datenbank', 'CHB-MIT Scalp EEG Database (Version 1.0.0)'),
 ('Was ist das?', 'EEG-Aufzeichnungen (Elektroenzephalografie, Hirnströme über die Kopfhaut) von Kindern und Jugendlichen mit schwer behandelbarer Epilepsie am Boston Children’s Hospital, nach Absetzen der Medikamente; Beginn und Ende jedes Anfalls sind markiert. Format EDF.'),
 ('Umfang laut Quelle', f'{len(B)} EEG-Dateien von 23 Patienten (24 Fälle), {int(B["Anzahl Anfälle in Datei"].sum())} markierte Anfälle'),
 ('Lizenz', 'Open Data Commons Attribution License v1.0 (ODC-BY 1.0) laut PhysioNet → nutzbar: Ja'),
 ('Zitieren', 'Shoeb AH. Application of Machine Learning to Epileptic Seizure Onset Detection and Treatment. PhD thesis, MIT, 2009. Plus PhysioNet (Goldberger et al. 2000).'),
 ('Startseite', 'https://physionet.org/content/chbmit/1.0.0/'), ('Hinweis', 'chb21 ist dieselbe Patientin wie chb01, 1,5 Jahre später (laut Quelle).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'SUBJECT-INFO, RECORDS und chbXX-summary.txt je Patient (PhysioNet-Spiegel auf AWS)')]
kat.write_book(f'{K}/B19_CHB-MIT-EEG-Epilepsie-Kinder.xlsx', info, [dict(name='EEG-Dateien', df=B, url=['Direkter Download (.edf)'],
  widths={'Anfälle (Sekunde Beginn–Ende)': 30, 'Pfad im Datensatz': 35, 'Direkter Download (.edf)': 70})])
kat.register('B19', [('seizure (EEG-Datei mit Anfall)', int((B['Anzahl Anfälle in Datei'] > 0).sum()), 'Anzahl Anfälle in Datei', 'epileptischer Anfall im EEG')])
