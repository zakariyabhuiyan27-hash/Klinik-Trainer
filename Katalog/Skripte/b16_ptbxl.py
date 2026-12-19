"""PTB-XL 1.0.3 (PhysioNet, CC BY 4.0): 21.799 12-Kanal-EKGs von 18.869 Patienten mit Befundtext und SCP-Codes."""
import kat, de, pandas as pd, os, ast
D = os.path.join(kat.DL, 'physionet'); S3 = 'https://physionet-open.s3.amazonaws.com/ptb-xl/1.0.3/'
d = pd.read_csv(f'{D}/ptbxl_ptbxl_database.csv'); s = pd.read_csv(f'{D}/ptbxl_scp_statements.csv', index_col=0)
codes = d['scp_codes'].map(ast.literal_eval)
fmt = lambda c: '; '.join(f'{k} ({v:g} %)' for k, v in c.items())
sup = lambda c: '; '.join(sorted({s.loc[k, 'diagnostic_class'] for k in c if k in s.index and isinstance(s.loc[k, 'diagnostic_class'], str)}))
yn = lambda x: None if pd.isna(x) else str(x)
B = pd.DataFrame({'EKG-ID (ecg_id)': d['ecg_id'], 'Patient-ID': d['patient_id'].astype(int), 'Alter': d['age'], 'Geschlecht': d['sex'].map({0: 'männlich', 1: 'weiblich'}),
 'Größe (cm)': d['height'], 'Gewicht (kg)': d['weight'], 'Befundtext laut Quelle (report, oft deutsch)': d['report'],
 'SCP-Codes (Wahrscheinlichkeit in %)': codes.map(fmt), 'SCP-Codes deutsch': codes.map(lambda c: '; '.join(de.SCP_DE.get(k, k) for k in c)),
 'Diagnose-Oberklasse': codes.map(sup), 'Diagnose-Oberklasse deutsch': codes.map(lambda c: '; '.join(de.SUPER_DE.get(x, x) for x in sup(c).split('; ') if x)),
 'Herzachse (heart_axis)': d['heart_axis'], 'Infarktstadium 1': d['infarction_stadium1'], 'Infarktstadium 2': d['infarction_stadium2'],
 'Extraschläge (extra_beats)': d['extra_beats'].map(yn), 'Schrittmacher (pacemaker)': d['pacemaker'].map(yn), 'Grundlinienschwankung': d['baseline_drift'].map(yn),
 'Rauschen (static_noise)': d['static_noise'].map(yn), 'Elektrodenproblem': d['electrodes_problems'].map(yn), 'Von Mensch geprüft (validated_by_human)': d['validated_by_human'].map({True: 'ja', False: 'nein'}),
 'Aufnahmedatum': d['recording_date'], 'Gerät': d['device'],
 'Pfad 500 Hz (Datensatz)': 'ptb-xl/1.0.3/' + d['filename_hr'], 'Pfad 100 Hz (Datensatz)': 'ptb-xl/1.0.3/' + d['filename_lr'],
 'Direkter Download Kopfdatei (.hea, 500 Hz)': S3 + d['filename_hr'] + '.hea'})
info = [('Katalog-ID', 'B16'), ('Datenbank', 'PTB-XL, a large publicly available electrocardiography dataset (Version 1.0.3)'),
 ('Was ist das?', '12-Kanal-Ruhe-EKGs (je 10 Sekunden) aus der Physikalisch-Technischen Bundesanstalt (PTB), von bis zu zwei Kardiologen befundet. Befundtexte meist auf Deutsch. Diagnosen als SCP-ECG-Codes mit Wahrscheinlichkeit.'),
 ('Umfang laut Quelle', f'{len(d):,} EKGs von {d.patient_id.nunique():,} Patienten'.replace(',', '.')), ('Lizenz', 'CC BY 4.0 (LICENSE.txt) → nutzbar: Ja'),
 ('Zitieren', 'Wagner P, Strodthoff N, Bousseljot RD, et al. PTB-XL, a large publicly available electrocardiography dataset. Scientific Data 7, 154 (2020). Plus PhysioNet: Goldberger AL, et al. Circulation 2000;101(23):e215–e220.'),
 ('Startseite', 'https://physionet.org/content/ptb-xl/1.0.3/'), ('Download ohne Anmeldung (AWS)', 'https://physionet-open.s3.amazonaws.com/ptb-xl/1.0.3/'),
 ('So finde ich ein EKG', 'Spalte „SCP-Codes deutsch“ oder „Diagnose-Oberklasse deutsch“ filtern (z. B. „Vorhofflimmern“). Jede Aufnahme besteht aus .hea (Kopf) und .dat (Signal) mit dem Pfad ohne Endung. Zum Ansehen als EKG-Streifen plotten (z. B. Python-Paket wfdb).'),
 ('Spalten Rauschen/Extraschläge', 'Freitext-Anmerkungen der Quelle zur Signalqualität bzw. zu Extraschlägen (leer = nichts angegeben).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'ptbxl_database.csv und scp_statements.csv (PhysioNet-Spiegel auf AWS)')]
S = s.reset_index().rename(columns={'index': 'SCP-Code'}); S.insert(1, 'Bedeutung deutsch', S['SCP-Code'].map(de.SCP_DE))
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B16_PTB-XL-EKG.xlsx'), info, [
 dict(name='EKGs', df=B, url=['Direkter Download Kopfdatei (.hea, 500 Hz)'], widths={'Befundtext laut Quelle (report, oft deutsch)': 50, 'SCP-Codes (Wahrscheinlichkeit in %)': 30,
   'SCP-Codes deutsch': 50, 'Diagnose-Oberklasse deutsch': 35, 'Pfad 500 Hz (Datensatz)': 40, 'Pfad 100 Hz (Datensatz)': 40, 'Direkter Download Kopfdatei (.hea, 500 Hz)': 75}),
 dict(name='SCP-Codes erklärt', df=S, widths={'Bedeutung deutsch': 50, 'description': 45})])
cnt = codes.explode().value_counts()
kat.register('B16', [(f'{k} – {s.loc[k, "description"] if k in s.index else ""}', int(v), 'SCP-Codes (Wahrscheinlichkeit in %)', de.SCP_DE.get(k)) for k, v in cnt.items()])
