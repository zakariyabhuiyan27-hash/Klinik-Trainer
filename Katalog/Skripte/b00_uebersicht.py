"""Übersicht „00_Uebersicht_Bild-und-Fallkatalog.xlsx“: Anleitung, alle Datenbanken, Diagnose-Register, Fall-Quellen, Suchbegriffe, Lizenzen, offene Punkte.
Schreibt zusätzlich uebersicht.json als Grundlage für die PDF."""
import kat, quellen as Q, suchbegriffe, pandas as pd, os, glob, json, openpyxl
REPO = os.path.dirname(kat.KAT)
src = openpyxl.load_workbook(os.path.join(REPO, 'Klinik Trainer – Frei nutzbare medizinische Datenbanken.xlsx'), read_only=True)
orig = [r for r in src['Datenbanken'].iter_rows(min_row=4, values_only=True) if r and len(r) > 1 and r[1] and r[1] != 'Datenbank']
lizenzen = [tuple(list(r) + [None] * 4)[:4] for r in src['Lizenzen erklärt'].iter_rows(min_row=3, values_only=True) if r and r[0]]
def datei(kid):
    if kid == 'B42': return 'Bilder/B42_2024…2026_Fallbericht-Bilder-PMC-….xlsx (eine Datei je Jahr)' if glob.glob(os.path.join(kat.KAT, 'Bilder', 'B42_*.xlsx')) else None
    if kid == 'F02': return 'Faelle/F02a…F02f_Fallberichte-EuropePMC-….xlsx (6 Dateien nach Jahren)' if glob.glob(os.path.join(kat.KAT, 'Faelle', 'F02*_*.xlsx')) else None
    f = sorted(glob.glob(os.path.join(kat.KAT, 'Bilder', kid + '_*.xlsx')) + glob.glob(os.path.join(kat.KAT, 'Faelle', kid + '_*.xlsx')))
    return os.path.relpath(f[0], kat.KAT) if f else None
def dateien(kid):
    return sorted(os.path.relpath(f, kat.KAT) for f in glob.glob(os.path.join(kat.KAT, 'Bilder', kid + '*_*.xlsx')) + glob.glob(os.path.join(kat.KAT, 'Faelle', kid + '*_*.xlsx')))
def zahl(kid):
    n = 0
    for f in dateien(kid):
        wb = openpyxl.load_workbook(os.path.join(kat.KAT, f), read_only=True)
        names = [x for x in wb.sheetnames if x != 'Info']; sh = Q.ZAEHLBLATT.get(kid, names[0])
        n += sum(wb[s].max_row - 1 for s in names if sh == '*' or s == sh or (s.startswith(sh + ' ') and s[len(sh) + 1:].isdigit()))
        wb.close()
    return n or None
rows, nein = [], []
for r in orig:
    fach, name, kn, inhalt, lic, pfl, nutzen, link = (list(r) + [None] * 8)[:8]
    kid = Q.ORIG.get(name)
    if kid is None: nein.append((fach, name, kn, inhalt, lic, link)); continue
    rows.append({'kid': kid, 'fach': fach, 'name': name, 'nutzbar': kn, 'inhalt': inhalt, 'lizenz': lic, 'pflichten': pfl, 'link': link})
for kid, (fach, name, kn, inhalt, lic, link) in Q.NEU.items():
    rows.append({'kid': kid, 'fach': fach, 'name': name, 'nutzbar': kn, 'inhalt': inhalt, 'lizenz': lic, 'pflichten': None, 'link': link})
for i, (fach, name, kn, inhalt, lic, link) in enumerate(nein, 1):
    rows.append({'kid': f'N{i:02d}', 'fach': fach, 'name': name, 'nutzbar': kn, 'inhalt': inhalt, 'lizenz': lic, 'pflichten': None, 'link': link})
for r in rows:
    k = r['kid']; r['datei'] = datei(k); r['anzahl'] = zahl(k); r['einheit'] = Q.EINHEIT.get(k)
    st = Q.STATUS.get(k)
    if k.startswith('N'): st = ('nicht katalogisiert', 'Nicht kommerziell nutzbar (siehe Lizenz); bewusst kein Einzelkatalog.')
    elif st is None: st = ('jedes Bild/jeder Eintrag einzeln', None) if r['datei'] else ('nur Datenbank-Eintrag', None)
    r['status'], r['hinweis'] = st
    if r['link'] and not str(r['link']).startswith('http'): r['link'] = 'https://' + str(r['link'])
rows.sort(key=lambda r: (r['kid'][0] != 'F', r['kid'][0] == 'N', r['kid']))
rows = [r for r in rows if not (r['kid'] in ('F02', 'B42') and not r['datei'])]
json.dump(rows, open(os.path.join(kat.KAT, 'Skripte', 'uebersicht.json'), 'w'), ensure_ascii=False, indent=1)
DB = pd.DataFrame({'Katalog-ID': [r['kid'] for r in rows], 'Datenbank': [r['name'] for r in rows], 'Fachgebiet': [r['fach'] for r in rows],
 'Inhalt': [r['inhalt'] for r in rows], 'Für Klinik Trainer nutzbar': [r['nutzbar'] for r in rows], 'Lizenz': [r['lizenz'] for r in rows],
 'Einträge im Katalog': [r['anzahl'] for r in rows], 'Einheit': [r['einheit'] for r in rows], 'Katalogdatei (im Ordner Katalog)': [r['datei'] for r in rows],
 'Erfassung': [r['status'] for r in rows], 'Hinweis': [r['hinweis'] for r in rows], 'Pflichten (aus der Quellenliste)': [r['pflichten'] for r in rows], 'Startseite': [r['link'] for r in rows]})
name = {r['kid']: r['name'] for r in rows}; fn = {r['kid']: r['datei'] for r in rows}
reg = []
for f in sorted(glob.glob(os.path.join(kat.KAT, 'Skripte', 'register', '*.json'))):
    kid = os.path.basename(f)[:-5]
    for e in json.load(open(f)):
        e = list(e) + [None]
        reg.append({'Deutsch': e[3], 'Befund/Diagnose laut Quelle': e[0], 'Anzahl': e[1], 'Katalog-ID': kid, 'Datenbank': name.get(kid), 'Katalogdatei': fn.get(kid), 'Spalte zum Filtern': e[2]})
# Freitext-Treffer: deutsche Suchbegriffe -> englische Begriffe in Bildunterschriften/Titeln/Kategorien zählen (reine Textsuche in den übernommenen Angaben)
import re
FREI = {'F01': ['Titel des Fallberichts', 'Schlüsselwörter (keywords)', 'MeSH-Begriffe (mesh_terms)'], 'B30': ['Bildunterschrift (caption)'],
        'B24': ['Bildunterschrift laut CDC (Caption)', 'MeSH-Begriffe der CDC (Schlagwort-Baum)'], 'B25': ['Datei (Titel auf Commons)', 'Alle Kategorien der Datei'],
        'B22': ['Bildunterschrift laut Buch (mit Bildnachweis)'], 'B21': ['Titel', 'Kategorien', 'Schlagwörter (tags)'], 'B31': ['Fallnotiz laut Quelle (clinical_notes)', 'Befund (finding)']}
def rx(terms):
    parts = []
    for t in [x.strip() for x in terms.split(';') if x.strip()]:
        if t.isupper() and len(t) <= 5: parts.append(r'(?-i:\b' + re.escape(t) + r'\b)')
        else: parts.append(r'\b' + re.escape(t))
    return re.compile('|'.join(parts), re.I)
FREI['F02'] = ['Titel des Fallberichts', 'MeSH-Begriffe', 'Schlüsselwörter']
FREI['B42'] = ['Bildunterschrift (aus dem Artikel)', 'Titel des Fallberichts']
for kid, cols in FREI.items():
    fl = dateien(kid); f = fn.get(kid)
    if not fl: continue
    df = pd.concat([pd.read_excel(os.path.join(kat.KAT, x), sheet_name=1, usecols=lambda c: c in cols) for x in fl])
    text = df.fillna('').astype(str).agg(' | '.join, axis=1)
    for de_, en in suchbegriffe.PAARE:
        n = int(text.str.contains(rx(en)).sum())
        if n: reg.append({'Deutsch': de_, 'Befund/Diagnose laut Quelle': 'Freitext enthält: ' + en, 'Anzahl': n, 'Katalog-ID': kid, 'Datenbank': name.get(kid),
                          'Katalogdatei': f, 'Spalte zum Filtern': ' / '.join(cols) + ' (Textfilter „enthält“)'})
R = pd.DataFrame(reg); R['_s'] = R['Deutsch'].fillna('~' + R['Befund/Diagnose laut Quelle'].astype(str)).str.lower()
R = R.sort_values(['_s', 'Anzahl'], ascending=[True, False]).drop(columns='_s')
FQ = pd.DataFrame([
 ('F01', 'MultiCaRe – Fallberichte (PubMed Central 1990–2023)', 'Volltext-Fälle aus Fallberichten: Alter, Geschlecht, Titel, MeSH, Schlüsselwörter, Falltext-Anfang, Link zum Artikel', 'Faelle/' + os.path.basename(fn.get('F01') or '')),
 ('F02', 'Europe PMC – alle frei zugänglichen Fallberichte (alle Jahre)', 'Eine Zeile pro Fallbericht: Titel, Jahr, Zeitschrift, Anfang der Zusammenfassung, MeSH, Schlüsselwörter, Lizenz, Link; Spalte „Schon in F01“', fn.get('F02')),
 ('B31', 'COVID-19 Image Data Collection', 'Fallnotizen mit Verlauf (Intensivstation, Intubation, Überleben, Laborwerte) zu jedem Bild', fn.get('B31')),
 ('B09', 'SCIN', 'Fälle mit Beschwerden, Dauer, Körperstelle, Diagnosen von Dermatologen und bis zu 3 Fotos', fn.get('B09')),
 ('B16', 'PTB-XL', 'EKG je Patient mit Alter, Geschlecht, Größe, Gewicht, Befundtext und Diagnose-Codes', fn.get('B16')),
 ('B41', 'PTB Diagnostic ECG (Blatt in B41)', 'EKG-Fälle mit klinischer Zusammenfassung: Aufnahmegrund, Infarktlokalisation, Vorgeschichte, Medikamente, Katheterbefund', fn.get('B41')),
 ('B18', 'CirCor DigiScope', 'Kinder mit Herzgeräusch-Beschreibung, Altersgruppe, Größe, Gewicht und Ergebnis', fn.get('B18')),
 ('B19', 'CHB-MIT', 'Kinder mit Epilepsie: Anfälle mit Sekundenangabe je EEG-Datei', fn.get('B19')),
 ('B27', 'IDC / TCIA', 'Tumorpatienten: Untersuchungen mit Alter, Geschlecht, Modalität; klinische Tabellen auf den Sammlungsseiten (DOI)', fn.get('B27')),
 ('B32', 'GRAZPEDWRI-DX (Lizenz unklar)', 'Kinder nach Handgelenkstrauma: Alter, Geschlecht, AO-Frakturtyp, Gips', fn.get('B32')),
 ('B08', 'PAD-UFES-20 (noch nicht katalogisiert)', 'Hautkrebs-Patienten mit Anamnese (Rauchen, Sonne, Familie, Beschwerden) – Datei von Mendeley im Browser laden', None),
], columns=['Katalog-ID', 'Quelle', 'Was steht drin', 'Katalogdatei'])
SB = pd.DataFrame(suchbegriffe.PAARE, columns=['Deutsch', 'Englisch (Suchbegriffe für Filter „enthält“)'])
LZ = pd.DataFrame(lizenzen, columns=['Lizenz', 'Für Klinik Trainer nutzbar?', 'Bearbeiten erlaubt (Pfeile, Zuschnitt, KI)?', 'Was wir tun müssen'])
OP = pd.DataFrame([(r['kid'], r['name'], r['status'], r['hinweis']) for r in rows if r['status'] in ('nur Datenbank-Eintrag', 'Teilstand', 'über MultiCaRe erfasst (bis 2023)')] +
 [('–', 'Europe PMC, Hugging Face', 'nicht abgefragt', 'Server in dieser Umgebung nicht freigeschaltet (www.ebi.ac.uk, huggingface.co).')], columns=['Katalog-ID', 'Datenbank', 'Stand', 'Grund und nächster Schritt'])
gesamt_b = int(DB.loc[DB['Katalog-ID'].str.startswith('B') & ~DB['Katalog-ID'].isin(['B26', 'B28', 'B40']), 'Einträge im Katalog'].fillna(0).sum())
info = [
 ('Wofür?', 'Verzeichnis frei lizenzierter medizinischer Bilder, Biosignale und echter Patientenfälle für Klinik Trainer. Die Bilder selbst sind NICHT gespeichert: Jede Zeile beschreibt ein Bild oder einen Fall mit den Angaben der Quelle (unverändert übernommen) und sagt, wo es liegt (Link oder Pfad im Download-Paket).'),
 ('Umfang (Stand ' + kat.STAND + ')', f'{gesamt_b:,} Bild-, Signal- und Untersuchungseinträge in {DB["Katalogdatei (im Ordner Katalog)"].notna().sum()} Katalogdateien, {int(DB.loc[DB["Katalog-ID"] == "F01", "Einträge im Katalog"].fillna(0).sum()):,} echte Fälle in F01, dazu {int(DB.loc[DB["Katalog-ID"] == "B26", "Einträge im Katalog"].fillna(0).sum()):,} OpenNeuro- und {int(DB.loc[DB["Katalog-ID"] == "B28", "Einträge im Katalog"].fillna(0).sum())} PhysioNet-Datensätze.'.replace(',', '.')),
 ('1. Bild zu einer Diagnose finden', 'Blatt „Diagnose-Register“ öffnen, in der Spalte „Deutsch“ oder „Befund/Diagnose laut Quelle“ filtern (z. B. „Pneumonie“ bzw. „Pneumonia“). Die Zeile nennt Datenbank, Anzahl, Katalogdatei und die Spalte, nach der dort gefiltert wird.'),
 ('2. In der Katalogdatei filtern', 'Datei im Ordner Katalog/Bilder bzw. Katalog/Faelle öffnen. Erstes Blatt „Info“ = Beschreibung, Lizenz, Zitierpflicht, Download-Ort. Zweites Blatt = eine Zeile pro Bild/Fall mit Filterpfeilen in der Kopfzeile.'),
 ('3. Bild öffnen', 'Link in der Zeile anklicken (Bildseite, Viewer oder Direkt-Download) oder das genannte Archiv herunterladen und die Datei unter „Pfad im Datensatz“ öffnen.'),
 ('4. Vor der Nutzung', 'Spalte „Für Klinik Trainer nutzbar“ und Blatt „Info“ (Lizenz, Zitat) beachten. Ja = nutzbar mit Quellenangabe; ND = nur unverändert; Share-Alike = Bearbeitungen unter gleicher Lizenz; Nein/Unklar = nicht verwenden bzw. erst klären. Keine Rechtsberatung.'),
 ('Freitext-Quellen', 'MultiCaRe (F01, B30), CDC PHIL (B24), Commons (B25), Servier (B21), OpenStax (B22), COVID (B31): Die Quellen sind englisch. Im Blatt „Suchbegriffe DE-EN“ stehen passende englische Suchwörter; in Excel Textfilter „enthält“ oder Strg+F nutzen.'),
 ('Echte Fälle', 'Blatt „Fall-Quellen“: F01 MultiCaRe (96.428 Einzelfälle 1990–2023), F02 alle frei zugänglichen Fallberichte aller Jahre (Europe PMC) und weitere Quellen mit Falldaten.'),
 ('Ordner', 'Katalog/00_Uebersicht_… (diese Datei), Katalog/Bilder (B-Dateien), Katalog/Faelle (F-Dateien), Katalog/Skripte (Python-Skripte zum Neuerzeugen), Katalog/LIESMICH.md, Katalog/Datenbanken-Uebersicht.pdf'),
 ('Stand', kat.STAND)]
kat.write_book(os.path.join(kat.KAT, '00_Uebersicht_Bild-und-Fallkatalog.xlsx'), info, [
 dict(name='Datenbanken', df=DB, url=['Startseite'], widths={'Datenbank': 40, 'Fachgebiet': 28, 'Inhalt': 70, 'Lizenz': 35, 'Katalogdatei (im Ordner Katalog)': 50, 'Erfassung': 24, 'Hinweis': 60, 'Pflichten (aus der Quellenliste)': 50, 'Startseite': 40}),
 dict(name='Diagnose-Register', df=R, widths={'Deutsch': 50, 'Befund/Diagnose laut Quelle': 50, 'Datenbank': 35, 'Katalogdatei': 55, 'Spalte zum Filtern': 40}),
 dict(name='Fall-Quellen', df=FQ, widths={'Quelle': 45, 'Was steht drin': 90, 'Katalogdatei': 55}),
 dict(name='Suchbegriffe DE-EN', df=SB, widths={'Deutsch': 40, 'Englisch (Suchbegriffe für Filter „enthält“)': 70}),
 dict(name='Lizenzen', df=LZ, widths={'Lizenz': 45, 'Was wir tun müssen': 80}),
 dict(name='Offene Punkte', df=OP, widths={'Datenbank': 40, 'Stand': 25, 'Grund und nächster Schritt': 100})])
