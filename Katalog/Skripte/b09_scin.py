"""SCIN (Skin Condition Image Network, Google/Stanford): 5.033 Fälle mit bis zu 3 Fotos, Diagnosen durch Dermatologen."""
import kat, de, pandas as pd, os, ast
D = os.path.join(kat.DL, 'scin'); G = 'https://storage.googleapis.com/dx-scin-public-data/'
c = pd.read_csv(f'{D}/scin_cases.csv'); l = pd.read_csv(f'{D}/scin_labels.csv'); d = c.merge(l, on='case_id', how='left')
def flags(r, pre):
    return '; '.join(k[len(pre):].replace('_', ' ') for k in d.columns if k.startswith(pre) and r[k] == 'YES') or None
def top(x):
    try: w = ast.literal_eval(x)
    except Exception: return None
    return max(w, key=w.get) if w else None
lab = d['weighted_skin_condition_label'].map(top)
rows = {'Fall-ID': d['case_id'].astype(str),
 'Hauptdiagnose (höchstes Gewicht)': lab, 'Hauptdiagnose deutsch': lab.map(de.de),
 'Diagnosen der Dermatologen mit Gewicht (weighted_skin_condition_label)': d['weighted_skin_condition_label'],
 'Diagnosen der Dermatologen (Liste)': d['dermatologist_skin_condition_on_label_name'], 'Sicherheit je Diagnose (1–5)': d['dermatologist_skin_condition_confidence'],
 'Kategorie laut Teilnehmer (related_category)': d['related_category'], 'Dauer (condition_duration)': d['condition_duration'], 'Altersgruppe': d['age_group'], 'Geschlecht bei Geburt': d['sex_at_birth'],
 'Fitzpatrick-Hauttyp (selbst angegeben)': d['fitzpatrick_skin_type'], 'Fitzpatrick-Hauttyp (Dermatologe 1)': d['dermatologist_fitzpatrick_skin_type_label_1'],
 'Körperstellen': [flags(r, 'body_parts_') for _, r in d.iterrows()], 'Beschaffenheit': [flags(r, 'textures_') for _, r in d.iterrows()],
 'Beschwerden an der Haut': [flags(r, 'condition_symptoms_') for _, r in d.iterrows()], 'Allgemeine Beschwerden': [flags(r, 'other_symptoms_') for _, r in d.iterrows()]}
for i in (1, 2, 3):
    rows[f'Bild {i}: Aufnahmeart'] = d[f'image_{i}_shot_type']; rows[f'Bild {i}: Link'] = d[f'image_{i}_path'].map(lambda p: G + p if isinstance(p, str) else None)
B = pd.DataFrame(rows)
info = [('Katalog-ID', 'B09'), ('Datenbank', 'SCIN – Skin Condition Image Network (Google Research und Stanford Medicine)'),
 ('Was ist das?', 'Fotos häufiger Hauterkrankungen, von Betroffenen in den USA selbst mit dem Handy aufgenommen (2023), mit Angaben zu Beschwerden, Dauer und Körperstelle. Bis zu 3 Dermatologen haben pro Fall Diagnosen mit Sicherheit (1–5) vergeben; daraus ein gewichtetes Label. Viele Hauttypen (Fitzpatrick I–VI).'),
 ('Umfang laut Quelle', f'{len(B):,} Fälle mit über 10.000 Bildern; {lab.notna().sum():,} Fälle mit Dermatologen-Diagnose'.replace(',', '.')),
 ('Lizenz', 'SCIN Data Use License (verbietet kommerzielle Nutzung nicht) → nutzbar: Ja, aber Lizenztext vor Nutzung lesen. Re-Identifizierung verboten; Persönlichkeitsrechte der abgebildeten Personen sind nicht mitlizenziert.'),
 ('Zitieren', 'Ward A, Li J, Wang J, et al. Creating an Empirical Dermatology Dataset Through Crowdsourcing With Web Search Advertisements. JAMA Network Open 2024;7(11):e2446615. Datensatz: https://github.com/google-research-datasets/scin'),
 ('Startseite', 'https://github.com/google-research-datasets/scin'), ('Download ohne Anmeldung', 'https://storage.googleapis.com/dx-scin-public-data/ (jedes Bild per Link einzeln abrufbar)'),
 ('So finde ich ein Bild', 'Spalte „Hauptdiagnose deutsch“ oder „Diagnosen der Dermatologen …“ filtern (englisch, z. B. „Psoriasis“), dann „Bild 1: Link“ öffnen.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'scin_cases.csv und scin_labels.csv (Google Cloud Storage); Herkunftsangaben (race/ethnicity) bewusst weggelassen')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B09_SCIN-Hautbilder.xlsx'), info, [dict(name='Fälle', df=B, url=['Bild 1: Link', 'Bild 2: Link', 'Bild 3: Link'],
  widths={'Hauptdiagnose deutsch': 40, 'Diagnosen der Dermatologen mit Gewicht (weighted_skin_condition_label)': 50, 'Diagnosen der Dermatologen (Liste)': 40,
          'Körperstellen': 30, 'Beschwerden an der Haut': 35, 'Bild 1: Link': 65, 'Bild 2: Link': 65, 'Bild 3: Link': 65})])
kat.register('B09', [(k, int(v), 'Hauptdiagnose (höchstes Gewicht)', de.de(k)) for k, v in lab.value_counts().items()])
