"""COVID-19 Image Data Collection (Cohen et al., GitHub ieee8023/covid-chestxray-dataset): Röntgen/CT mit Fallnotizen; nur Bilder mit kommerziell nutzbarer Lizenz."""
import kat, pandas as pd, os
R = '/home/user/ieee8023/covid-chestxray-dataset'
d = pd.read_csv(f'{R}/metadata.csv'); d['ok'] = d['license'].map(kat.nutzbar); u = d[d['ok'].str.startswith('Ja')].copy()
P = {'Pneumonia': 'Pneumonie', 'Viral': 'viral', 'Bacterial': 'bakteriell', 'Fungal': 'durch Pilze', 'Lipoid': 'Lipidpneumonie', 'Aspiration': 'Aspiration',
     'COVID-19': 'COVID-19', 'SARS': 'SARS', 'MERS-CoV': 'MERS', 'Tuberculosis': 'Tuberkulose', 'No Finding': 'kein Befund', 'Streptococcus': 'Streptokokken',
     'Pneumocystis': 'Pneumocystis', 'Klebsiella': 'Klebsiellen', 'Legionella': 'Legionellen', 'Mycoplasma': 'Mykoplasmen', 'Chlamydophila': 'Chlamydien',
     'E.Coli': 'E. coli', 'Staphylococcus': 'Staphylokokken', 'Varicella': 'Varizellen', 'Influenza': 'Influenza', 'Herpes ': 'Herpes', 'Nocardia': 'Nokardien', 'Aspergillosis': 'Aspergillose'}
de_f = lambda f: ', '.join(P.get(x, x) for x in str(f).split('/')) if isinstance(f, str) else None
yn = {'Y': 'ja', 'N': 'nein'}
B = pd.DataFrame({'Bild-Datei': u['filename'], 'Patient-ID': u['patientid'], 'Befund (finding)': u['finding'], 'Befund deutsch': u['finding'].map(de_f),
 'Tag seit Krankheitsbeginn (offset)': u['offset'], 'Alter': u['age'], 'Geschlecht': u['sex'], 'Aufnahmerichtung (view)': u['view'], 'Modalität': u['modality'],
 'PCR positiv': u['RT_PCR_positive'].map(yn), 'Überlebt': u['survival'].map(yn), 'Intensivstation': u['went_icu'].map(yn), 'Intubiert': u['intubated'].map(yn),
 'Sauerstoffbedarf': u['needed_supplemental_O2'].map(yn), 'Temperatur (°C)': u['temperature'], 'Sauerstoffsättigung (%)': u['pO2_saturation'],
 'Leukozyten': u['leukocyte_count'], 'Neutrophile': u['neutrophil_count'], 'Lymphozyten': u['lymphocyte_count'],
 'Fallnotiz laut Quelle (clinical_notes)': u['clinical_notes'], 'Weitere Notizen': u['other_notes'], 'Ort': u['location'], 'Datum': u['date'],
 'Lizenz': u['license'], 'Für Klinik Trainer nutzbar': u['ok'], 'Ursprungsquelle (url)': u['url'], 'DOI': u['doi'],
 'Pfad im Datensatz': u['folder'] + '/' + u['filename'], 'Bild auf GitHub': 'https://github.com/ieee8023/covid-chestxray-dataset/blob/master/' + u['folder'] + '/' + u['filename']})
info = [('Katalog-ID', 'B31 (enthält auch Fälle mit Fallnotizen)'), ('Datenbank', 'COVID-19 Image Data Collection (Cohen JP, Morrison P, Dao L, et al.)'),
 ('Was ist das?', 'Röntgen-Thorax- und CT-Bilder von Patienten mit COVID-19 und anderen Pneumonien (viral, bakteriell, Pilze, Tuberkulose), gesammelt aus Veröffentlichungen und Webseiten, mit Fallnotizen und Verlaufsangaben (Intensivstation, Intubation, Überleben).'),
 ('Umfang', f'{len(d)} Bilder insgesamt; in diesem Katalog nur {len(B)} Bilder mit kommerziell nutzbarer Lizenz (CC BY, CC BY-SA, Apache 2.0). NC-Bilder weggelassen.'),
 ('Lizenz', 'Je Bild (Spalte „Lizenz“), entspricht der Lizenz der Ursprungsquelle (Spalte „Ursprungsquelle“). Bildnachweis: Ursprungsquelle nennen.'),
 ('Zitieren', 'Cohen JP, Morrison P, Dao L, Roth K, Duong TQ, Ghassemi M. COVID-19 Image Data Collection: Prospective Predictions Are the Future. MELBA 2020. https://github.com/ieee8023/covid-chestxray-dataset'),
 ('Startseite', 'https://github.com/ieee8023/covid-chestxray-dataset'), ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'metadata.csv im GitHub-Repository (unverändert übernommen)')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B31_COVID-19-Image-Data-Collection.xlsx'), info, [dict(name='Bilder', df=B, url=['Ursprungsquelle (url)', 'Bild auf GitHub'],
  widths={'Bild-Datei': 35, 'Befund (finding)': 30, 'Befund deutsch': 35, 'Fallnotiz laut Quelle (clinical_notes)': 80, 'Weitere Notizen': 40, 'Ursprungsquelle (url)': 50, 'Bild auf GitHub': 60})])
kat.register('B31', [(k, int(v), 'Befund (finding)', de_f(k)) for k, v in u['finding'].value_counts().items()])
