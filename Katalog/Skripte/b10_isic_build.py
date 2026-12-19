"""ISIC Archive: Excel aus den API-Metadaten (nur CC-0 und CC-BY). Zwei Dateien: Dermatoskopie/klinisch und Ganzkörper-Kacheln (TBP)."""
import kat, de, pandas as pd, os, json
D = os.path.join(kat.DL, 'isic'); rows = []
for f in ['CC-0', 'CC-BY']:
    for l in open(f'{D}/{f}.jsonl'):
        x = json.loads(l); c = x['metadata'].get('clinical', {}); a = x['metadata'].get('acquisition', {})
        dx = [c.get(f'diagnosis_{i}') for i in range(1, 6)]; spec = next((d for d in reversed(dx) if d), None)
        site = ' > '.join(s for s in [c.get(f'anatom_site_{i}') for i in range(1, 6)] + [c.get('anatom_site_special')] if s)
        rows.append({'ISIC-ID': x['isic_id'], 'Bildart (image_type)': a.get('image_type'), 'Diagnose (genaueste Stufe)': spec, 'Diagnose deutsch': de.de(spec),
          'Diagnose-Hierarchie (diagnosis_1 > … > 5)': ' > '.join(d for d in dx if d) or None, 'gut-/bösartig (diagnosis_1)': c.get('diagnosis_1'),
          'melanozytär': {True: 'ja', False: 'nein'}.get(c.get('melanocytic')), 'Diagnose gesichert durch': c.get('diagnosis_confirm_type'),
          'Alter (ca.)': c.get('age_approx'), 'Geschlecht': c.get('sex'), 'Körperstelle': site or None, 'Fitzpatrick-Hauttyp': c.get('fitzpatrick_skin_type'),
          'Größter Durchmesser (mm)': c.get('clin_size_long_diam_mm'), 'Melanomdicke (mm)': c.get('mel_thick_mm'), 'Dermatoskopie-Art': a.get('dermoscopic_type'),
          'Patient-ID': c.get('patient_id'), 'Läsions-ID': c.get('lesion_id'), 'Lizenz': x['copyright_license'], 'Urheber (attribution, für Bildnachweis)': x.get('attribution'),
          'Bildseite im ISIC-Archiv': f"https://api.isic-archive.com/images/{x['isic_id']}/"})
A = pd.DataFrame(rows).sort_values('ISIC-ID'); tbp = A['Bildart (image_type)'].fillna('').str.startswith('TBP')
base = [('Datenbank', 'ISIC Archive (International Skin Imaging Collaboration)'), ('Lizenz', 'Je Bild. In diesem Katalog nur CC-0 und CC-BY (CC-BY-NC weggelassen) → nutzbar: Ja. Bei CC-BY den Urheber aus der Spalte „Urheber“ nennen.'),
 ('Zitieren', 'ISIC Archive, https://www.isic-archive.com/ + Urheber des Bildes (Spalte „Urheber“) + Lizenz.'), ('Startseite', 'https://www.isic-archive.com/'),
 ('So finde ich ein Bild', 'Spalte „Diagnose deutsch“ oder „Diagnose (genaueste Stufe)“ filtern, dann „Bildseite im ISIC-Archiv“ öffnen (dort Download).'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', 'Offizielle ISIC-API (api.isic-archive.com/api/v2/images/search, Abfrage copyright_license:CC-0 bzw. CC-BY)')]
for kid, fn, df, what in [('B10', 'B10_ISIC-Dermatoskopie-und-klinische-Hautbilder.xlsx', A[~tbp], 'Dermatoskopie-Bilder (Auflichtmikroskopie der Haut), klinische Nah- und Übersichtsfotos sowie konfokale Mikroskopie (RCM)'),
                          ('B11', 'B11_ISIC-Ganzkoerper-Kacheln-TBP.xlsx', A[tbp], 'Ausschnitte (Kacheln) aus 3D-Ganzkörperfotografie (TBP, total body photography), meist nur mit gut-/bösartig-Angabe')]:
    info = [('Katalog-ID', kid)] + base[:1] + [('Was ist das?', what), ('Umfang in diesem Katalog', f'{len(df):,} Bilder (gesamtes Archiv: 581.002, davon 333.084 mit CC-0 oder CC-BY)'.replace(',', '.'))] + base[1:]
    kat.write_book(os.path.join(kat.KAT, 'Bilder', fn), info, [dict(name='Bilder', df=df, url=['Bildseite im ISIC-Archiv'],
      widths={'Diagnose (genaueste Stufe)': 30, 'Diagnose deutsch': 40, 'Diagnose-Hierarchie (diagnosis_1 > … > 5)': 60, 'Körperstelle': 35, 'Urheber (attribution, für Bildnachweis)': 45, 'Bildseite im ISIC-Archiv': 52})])
    kat.register(kid, [(k, int(v), 'Diagnose (genaueste Stufe)', de.de(k)) for k, v in df['Diagnose (genaueste Stufe)'].value_counts().items()])
