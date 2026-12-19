"""NCI Imaging Data Commons (IDC, enthält die öffentlichen TCIA-Sammlungen): eine Zeile pro Untersuchung (Studie),
nur Lizenzen CC BY 3.0/4.0. Quelle: offizieller IDC-Index (Python-Paket idc-index-data)."""
import kat, pandas as pd, os, idc_index_data
P = os.path.dirname(idc_index_data.__file__)
i = pd.read_parquet(f'{P}/idc_index.parquet'); col = pd.read_parquet(f'{P}/collections_index.parquet')
i = i[~i['license_short_name'].str.contains('NC|National', regex=True)]
u = lambda s: '; '.join(sorted({str(x) for x in s if isinstance(x, str) and x.strip()}))
def short(s, n=400):
    s = u(s); return s if len(s) <= n else s[:n].rsplit(';', 1)[0] + ' …'
g = i.groupby('StudyInstanceUID', sort=False)
S = g.agg(collection_id=('collection_id', 'first'), PatientID=('PatientID', 'first'), PatientAge=('PatientAge', 'first'), PatientSex=('PatientSex', 'first'),
          StudyDate=('StudyDate', 'first'), StudyDescription=('StudyDescription', 'first'), mods=('Modality', u), body=('BodyPartExamined', u),
          series=('SeriesInstanceUID', 'count'), inst=('instanceCount', 'sum'), mb=('series_size_MB', 'sum'), lic=('license_short_name', u),
          doi=('source_DOI', u), sdesc=('SeriesDescription', short)).reset_index()
cm = col.set_index('collection_id')
S = S.sort_values(['collection_id', 'PatientID', 'StudyDate'])
age = S['PatientAge'].map(lambda a: int(a[:-1]) if isinstance(a, str) and a[:-1].isdigit() and a.endswith('Y') else None)
B = pd.DataFrame({'Sammlung (collection_id)': S['collection_id'], 'Krebsart der Sammlung': S['collection_id'].map(cm['cancer_types']),
 'Tumorlage der Sammlung': S['collection_id'].map(cm['tumor_locations']), 'Patient-ID': S['PatientID'], 'Alter (Jahre, DICOM)': age,
 'Geschlecht (DICOM)': S['PatientSex'], 'Untersuchungsdatum (anonymisiert verschoben)': S['StudyDate'], 'Untersuchungsbeschreibung': S['StudyDescription'],
 'Modalitäten (CT, MR, PT, CR, DX, MG, US, SM = Mikroskopie …)': S['mods'], 'Körperregion (BodyPartExamined)': S['body'],
 'Serien (Beschreibungen)': S['sdesc'], 'Anzahl Serien': S['series'], 'Anzahl Bilder (Instanzen)': S['inst'], 'Größe (MB)': S['mb'].round(1),
 'Lizenz': S['lic'], 'Quelle (DOI)': S['doi'], 'StudyInstanceUID (für Download)': S['StudyInstanceUID'],
 'Im Browser ansehen (IDC-Viewer)': [('https://viewer.imaging.datacommons.cancer.gov/slim/studies/' if 'SM' in m.split('; ') else
     'https://viewer.imaging.datacommons.cancer.gov/v3/viewer/?StudyInstanceUIDs=') + s for s, m in zip(S['StudyInstanceUID'], S['mods'])]})
C = pd.DataFrame({'Sammlung (collection_id)': col['collection_id'], 'Name': col['collection_name'], 'Krebsart': col['cancer_types'], 'Tumorlage': col['tumor_locations'],
 'Personen (subjects)': col['subjects'], 'Art': col['species'], 'Beschreibung laut Quelle': col['description'].map(lambda x: ' '.join(str(x).split())),
 'Lizenz(en)': col['sources'].map(lambda s: '; '.join(sorted({x['license']['license_short_name'] for x in s if x.get('license')}))),
 'Zitierhinweis': col['sources'].map(lambda s: ' || '.join(' '.join(str(x.get('citation', '')).replace('<i>', '').replace('</i>', '').replace('&amp;', '&').split()) for x in s)),
 'DOI-Link': col['sources'].map(lambda s: s[0].get('source_url') if len(s) else None),
 'Untersuchungen nutzbar (in diesem Katalog)': col['collection_id'].map(S.groupby('collection_id').size()).fillna(0).astype(int)})
C['Für Klinik Trainer nutzbar'] = C['Lizenz(en)'].map(lambda l: 'Ja' if l and 'NC' not in l and 'National' not in l else ('teilweise (nur CC-BY-Teile)' if 'CC BY ' in l + ' ' and ('NC' in l) else 'Nein'))
info = [('Katalog-ID', 'B27'), ('Datenbank', 'NCI Imaging Data Commons (IDC) – enthält die öffentlichen Sammlungen von The Cancer Imaging Archive (TCIA) und weitere'),
 ('Was ist das?', 'Tumor-Bildgebung (CT, MRT, PET, Mammografie, Röntgen, Ultraschall, digitale Pathologie) aus vielen Studien, im DICOM-Format, frei herunterladbar und direkt im Browser ansehbar.'),
 ('Umfang in diesem Katalog', f'{len(B):,} Untersuchungen von {B[["Sammlung (collection_id)", "Patient-ID"]].drop_duplicates().shape[0]:,} Personen aus {B["Sammlung (collection_id)"].nunique()} Sammlungen (nur Lizenz CC BY 3.0/4.0); Sammlungen mit NC-Lizenz weggelassen'.replace(',', '.')),
 ('Lizenz', 'Je Sammlung bzw. Serie (Spalte „Lizenz“). Hier nur CC BY 3.0 und CC BY 4.0 → nutzbar: Ja (Namensnennung: Sammlung mit DOI und TCIA/IDC zitieren).'),
 ('Zitieren', 'Sammlung laut Blatt „Sammlungen“ (Zitierhinweis) + Fedorov A, et al. National Cancer Institute Imaging Data Commons. RadioGraphics 2023;43(12):e230180. + Clark K, et al. The Cancer Imaging Archive (TCIA). J Digit Imaging 2013;26(6):1045–1057.'),
 ('Startseite', 'https://portal.imaging.datacommons.cancer.gov/'),
 ('So finde ich ein Bild', 'Blatt „Untersuchungen“: Krebsart/Tumorlage und Modalität filtern (z. B. „Lung“ + „CT“), dann „Im Browser ansehen“ öffnen. Download: Python-Paket idc-index (Befehl: idc download <StudyInstanceUID>) oder über das IDC-Portal.'),
 ('Hinweis', 'Diagnosen je Person stehen nicht im Bildindex, sondern in den klinischen Tabellen der Sammlung (TCIA-Seite der Sammlung, DOI-Link). Die Krebsart gilt für die ganze Sammlung.'),
 ('Stand der Abfrage', kat.STAND), ('Quelle der Metadaten', f'idc-index-data Version {idc_index_data.__version__} (idc_index.parquet, collections_index.parquet), je Studie zusammengefasst')]
kat.write_book(os.path.join(kat.KAT, 'Bilder', 'B27_IDC-TCIA-Tumorbildgebung.xlsx'), info, [
 dict(name='Sammlungen', df=C.sort_values('Sammlung (collection_id)'), url=['DOI-Link'], widths={'Name': 35, 'Krebsart': 30, 'Tumorlage': 25, 'Beschreibung laut Quelle': 80, 'Zitierhinweis': 60, 'DOI-Link': 45}),
 dict(name='Untersuchungen', df=B, url=['Im Browser ansehen (IDC-Viewer)'], widths={'Krebsart der Sammlung': 30, 'Tumorlage der Sammlung': 25, 'Untersuchungsbeschreibung': 30,
   'Serien (Beschreibungen)': 50, 'StudyInstanceUID (für Download)': 30, 'Im Browser ansehen (IDC-Viewer)': 60})])
cnt = B.groupby('Krebsart der Sammlung').size()
kat.register('B27', [(k, int(v), 'Krebsart der Sammlung (Untersuchungen)', None) for k, v in cnt.items() if k])
