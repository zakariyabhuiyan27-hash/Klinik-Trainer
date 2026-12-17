# Baut die Daten des Blickdiagnosen-Modus: blick/bilder.json, blick/diagnosen.json, blick/extras.json, blick/b, blick/t
# Aufruf: python3 -I build_blick.py <scratchpad> <repo>
import csv, json, os, re, sys, glob, shutil, unicodedata

SP, REPO = sys.argv[1], sys.argv[2]
OUT = os.path.join(REPO, 'blick')
rows = list(csv.DictReader(open(os.path.join(SP, 'drive', 'bildindex.csv'), encoding='utf-8-sig'), delimiter=';'))
R = {r['KT-ID']: r for r in rows}
cm = json.load(open(os.path.join(SP, 'drive', 'convert_meta.json')))
META, REG = cm['meta'], cm['regions']
marked_of = {v['marked']: k for k, v in REG.items()}
warn = []

def slug(s):
    s = s.lower().replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
    s = unicodedata.normalize('NFD', s); s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')

def norm(s):
    s = str(s or '').lower().replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
    s = unicodedata.normalize('NFD', s); s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'\([^)]*\)', ' ', s)
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()

MOD_FIX = [('Roentgen', 'Röntgen'), ('Huefte', 'Hüfte'), ('OeGD', 'ÖGD'), ('Mundhoehle', 'Mundhöhle'), ('Wirbelsaeule', 'Wirbelsäule'),
           ('Ganzkoerper', 'Ganzkörper'), ('Fuss', 'Fuß'), ('Kryoschnitt', 'Kryoschnitt'), ('Makrofoto-Vektor', 'Foto Überträger'),
           ('Hautfoto', 'Hautfoto'), ('Sono-', 'Sonografie '), ('PSG-', 'Polysomnographie '), ('Mikroskopie-', 'Mikroskopie '),
           ('Histologie-HE', 'Histologie (HE-Färbung)'), ('EKG-12-Kanal', '12-Kanal-EKG'), ('EKG-Rhythmusstreifen', 'EKG-Rhythmusstreifen')]
def modlabel(k):
    s = k
    for a, b in MOD_FIX: s = s.replace(a, b)
    return s.replace('Endoskopie-Kolon', 'Endoskopie (Koloskopie)').replace('Endoskopie-ÖGD', 'Endoskopie (ÖGD)').replace('Mundhöhle-Foto', 'Foto Mundhöhle')
def bildtyp(k):
    for pre, lab in [('Roentgen-CT', 'CT'), ('Roentgen', 'Röntgen'), ('CT', 'CT'), ('MRT', 'MRT'), ('PET', 'PET-CT'), ('Mammographie', 'Mammographie'),
                     ('Sono', 'Ultraschall'), ('Hautfoto', 'Klinisches Foto'), ('Makrofoto', 'Klinisches Foto'), ('Mundhoehle', 'Klinisches Foto'),
                     ('Dermatoskopie', 'Dermatoskopie'), ('Endoskopie', 'Endoskopie'), ('OCT', 'OCT'), ('Histologie', 'Histologie'),
                     ('Kryoschnitt', 'Anatomisches Präparat'), ('Blutausstrich', 'Blutausstrich'), ('Mikroskopie', 'Mikroskopie'),
                     ('Elektronenmikroskopie', 'Mikroskopie'), ('EKG', 'EKG'), ('EEG', 'EEG'), ('PSG', 'Polysomnographie'),
                     ('Phonokardiogramm', 'Phonokardiogramm'), ('Illustration', 'Schema')]:
        if k.startswith(pre): return lab
    return 'Sonstiges'

# ---------- Wissensbasis laden ----------
ents, imgs, verg, reihen = {}, {}, [], []
for p in sorted(glob.glob(os.path.join(SP, 'kb', 'parts', 'G*_*.json'))):
    g = os.path.basename(p).split('_')[0]
    d = json.load(open(p, encoding='utf-8'))
    for e in d.get('entities', []):
        if e['id'] in ents:
            warn.append(f'Entität {e["id"]} doppelt ({ents[e["id"]]["_g"]} und {g}) – erste behalten')
            continue
        e['_g'] = g; ents[e['id']] = e
    for i in d.get('images', []): imgs[i['kt']] = i
    for v in d.get('vergleiche', []): v['_g'] = g; verg.append(v)
    for r in d.get('reihen', []): r['_g'] = g; reihen.append(r)

def quiz_row(r):
    if r['ACHTUNG (vor Nutzung beachten)'].strip(): return False
    if r['KT-ID'] in marked_of: return False
    if r['Ordner'].split('/')[-1][:2] in ('23', '24', '25'): return False   # Illustrationen
    return True

# ---------- Platzhalter für Bilder ohne Wissensbasis (nur zum Testen der Oberfläche) ----------
mock = 0
for r in rows:
    if not quiz_row(r) or r['KT-ID'] in imgs: continue
    mock += 1
    name = re.sub(r'\s*\(.*$', '', r['Diagnose / Thema']).strip() or r['Titel']
    eid = slug(name)[:60]
    if eid not in ents:
        ents[eid] = {'id': eid, 'art': 'krankheit', 'name': name, 'synonyme': [], 'fach': 'radio', 'faecher': ['radio'], 'gruppe': 'Platzhalter',
                     'stufe': 'klinik', 'relevanz': 2, 'kurzbild': r['Titel'], 'merkmale': ['Platzhalter'], 'pathophysiologie': '', 'ddx': [],
                     'klinik': '', 'diagnostik': '', 'therapie': '', 'pruefung': [], 'merksatz': '', '_g': 'mock'}
    imgs[r['KT-ID']] = {'kt': r['KT-ID'], 'entity': eid, 'schwierigkeit': 2, 'befund': r['Titel'], 'merkmale': [r['Titel']],
                        'hinweise': ['Schau genau hin.', 'Achte auf die Auffälligkeit.', r['Modalität']], 'beschreibung': {k: '—' for k in ('lokalisation', 'morphologie', 'verteilung', 'groesse', 'besonderheiten')}}

# ---------- Bilder ----------
def quelle(r):
    return {'db': r['Datenbank'], 'lz': r['Lizenz'], 'nw': r['Bildnachweis (für jede Fallseite)'], 'ur': r['Urheber / Rechteinhaber'],
            'url': r['Original-URL'] if r['Original-URL'].startswith('https://') else '', 'ds': r['Datensatz-Link'] if r['Datensatz-Link'].startswith('https://') else '',
            'lurl': r['Lizenz-Link'] if r['Lizenz-Link'].startswith('https://') else '', 'bea': r['Bearbeitung'], 'zit': r['Zitation']}
out_imgs, used_files = [], set()
for r in rows:
    k = r['KT-ID']
    if not quiz_row(r): continue
    i, m = imgs[k], META[k]
    rec = {'id': k, 'f': m['f'], 'w': m['w'], 'h': m['h'], 'e': i['entity'], 'd': i['schwierigkeit'],
           'bf': i['befund'], 'mk': i['merkmale'], 'hw': i['hinweise'], 'bs': i['beschreibung'],
           'ti': r['Titel'], 'mo': r['Modalität'], 'ml': modlabel(r['Modalität (kurz)']), 'bt': bildtyp(r['Modalität (kurz)']),
           're': r['Körperregion'], 'pt': r['Patient'], 'tx': r['Was ist zu sehen? (detaillierte Beschreibung)'],
           'lh': r['Lernhinweise'], 'vf': r['Unterschiede zu ähnlichen Bildern (Vielfalt)'], 'q': quelle(r)}
    if i.get('neben'): rec['nb'] = i['neben']
    if i.get('frage'): rec['fr'] = i['frage']
    if k in REG:
        rg = REG[k]; mk = rg['marked']
        if mk in META:
            rec['mark'] = META[mk]['f']; used_files.add(META[mk]['f'])
            rec['mq'] = R[mk]['Bearbeitung']
            if rg.get('useful'): rec['box'] = rg['box']
    used_files.add(m['f']); out_imgs.append(rec)

# ---------- Illustrationen (Schemata zur Erklärung) ----------
SCHEMA_MAP = json.load(open(os.path.join(SP, 'kb', 'schema_map.json'), encoding='utf-8')) if os.path.exists(os.path.join(SP, 'kb', 'schema_map.json')) else {}
schema_used = {k for v in SCHEMA_MAP.values() for k in v}
illus = []
for r in rows:
    if r['Ordner'].split('/')[-1][:2] not in ('23', '24', '25') or r['ACHTUNG (vor Nutzung beachten)'].strip(): continue
    if r['KT-ID'] not in schema_used: continue
    m = META[r['KT-ID']]; used_files.add(m['f'])
    illus.append({'id': r['KT-ID'], 'f': m['f'], 'w': m['w'], 'h': m['h'], 'ti': r['Titel'], 'th': r['Diagnose / Thema'], 'tx': r['Was ist zu sehen? (detaillierte Beschreibung)'], 'q': quelle(r)})

# ---------- Entitäten: Bildzahl, DDx-Verweise ----------
by_e = {}
for x in out_imgs: by_e.setdefault(x['e'], []).append(x['id'])
keys = {}
for e in ents.values():
    for n in [e['name']] + e.get('synonyme', []):
        nn = norm(n)
        if nn and nn not in keys: keys[nn] = e['id']
out_ents = []
for e in ents.values():
    if e['id'] not in by_e: warn.append(f'Entität {e["id"]} ohne Bild – ausgelassen'); continue
    e = {k: v for k, v in e.items() if not k.startswith('_')}
    e['n'] = len(by_e[e['id']])
    for dd in e.get('ddx', []):
        t = keys.get(norm(dd['name']))
        if t and t != e['id']: dd['id'] = t
    if e['id'] in SCHEMA_MAP: e['schema'] = SCHEMA_MAP[e['id']]
    out_ents.append(e)
out_ents.sort(key=lambda e: e['name'].lower())
known = {e['id'] for e in out_ents}
verg = [{k: v for k, v in x.items() if not k.startswith('_')} for x in verg if all(i in known for i in x['entities'])]
reihen = [{k: v for k, v in x.items() if not k.startswith('_')} for x in reihen]
TOP = json.load(open(os.path.join(SP, 'kb', 'top100.json'), encoding='utf-8')) if os.path.exists(os.path.join(SP, 'kb', 'top100.json')) else []

# ---------- Bilddateien: Einzeldateien und Pakete (eine Artifact-Version hält höchstens 512 Dateien) ----------
# Bild + Markierungs-Overlay kommen in ein Paket; kleine Bilder derselben Diagnose werden bis 100 KB gebündelt.
# Pakete sind aneinandergehängte WebP-Dateien (blick/p/NNN.bin); die Seite schneidet sie per Blob-URL heraus.
FORCE_SINGLE = {'KT-0001', 'KT-0124', 'KT-0740', 'KT-0715', 'KT-0400'}   # Bilder auf der Startseite des Trainers
CAP, MAXN = 100_000, 8
web = os.path.join(SP, 'web', 'b')
size = lambda f: os.path.getsize(os.path.join(web, f + '.webp'))
shutil.rmtree(os.path.join(OUT, 'b'), ignore_errors=True); shutil.rmtree(os.path.join(OUT, 't'), ignore_errors=True); shutil.rmtree(os.path.join(OUT, 'p'), ignore_errors=True)
os.makedirs(os.path.join(OUT, 'b')); os.makedirs(os.path.join(OUT, 'p'))
packs = []   # Liste von Listen (rec, feld, datei)
singles = []
for rec in out_imgs:
    if 'mark' in rec and rec['id'] not in FORCE_SINGLE: packs.append([(rec, 'pk', rec['f']), (rec, 'mpk', rec['mark'])])
rest = [r for r in out_imgs if 'mark' not in r or r['id'] in FORCE_SINGLE]
rest.sort(key=lambda r: (r['e'], size(r['f'])))
i = 0
while i < len(rest):
    r = rest[i]
    if r['id'] in FORCE_SINGLE or size(r['f']) > CAP * 0.6: singles.append(r); i += 1; continue
    g = [r]; tot = size(r['f']); j = i + 1
    while j < len(rest) and len(g) < MAXN and rest[j]['e'] == r['e'] and rest[j]['id'] not in FORCE_SINGLE and tot + size(rest[j]['f']) <= CAP:
        g.append(rest[j]); tot += size(rest[j]['f']); j += 1
    if len(g) == 1:
        # allein: mit dem nächsten kleinen Bild beliebiger Diagnose bündeln, wenn es passt
        if j < len(rest) and rest[j]['id'] not in FORCE_SINGLE and tot + size(rest[j]['f']) <= CAP: g.append(rest[j]); j += 1
    if len(g) == 1: singles.append(r)
    else: packs.append([(x, 'pk', x['f']) for x in g])
    i = j
for n, grp in enumerate(packs, 1):
    buf = b''
    for rec, field, f in grp:
        data = open(os.path.join(web, f + '.webp'), 'rb').read()
        rec[field] = [n, len(buf), len(data)]; buf += data
    open(os.path.join(OUT, 'p', '%03d.bin' % n), 'wb').write(buf)
for rec in out_imgs:
    if 'pk' in rec: del rec['f']
    if 'mpk' in rec: rec.pop('mark', None)
# Einzeldateien fortlaufend neu nummerieren (Startseiten-Bilder zuerst, dann gemischt), damit Uploads lückenlos sind
import random
order = sorted([r for r in singles if r['id'] in FORCE_SINGLE], key=lambda r: r['id'])
rest_s = [r for r in singles if r['id'] not in FORCE_SINGLE]; random.Random(7).shuffle(rest_s)
nr = [0]
def put(src_f):
    nr[0] += 1; new = '%04d' % nr[0]
    shutil.copy2(os.path.join(web, src_f + '.webp'), os.path.join(OUT, 'b', new + '.webp')); return new
for rec in order + rest_s:
    rec['f'] = put(rec['f'])
    if rec.get('mark'): rec['mark'] = put(rec['mark'])
for x in illus: x['f'] = put(x['f'])
print('Startseiten-Bilder:', {r['id']: r['f'] for r in order})
nfiles = len(os.listdir(os.path.join(OUT, 'b'))) + len(os.listdir(os.path.join(OUT, 'p')))
# ---------- schreiben ----------
def dump_lines(path, arr):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in arr) + '\n]\n')
dump_lines(os.path.join(OUT, 'bilder.json'), out_imgs)
dump_lines(os.path.join(OUT, 'diagnosen.json'), out_ents)
extras = {'stand': '2026-12-17', 'vergleiche': verg, 'reihen': reihen, 'top100': TOP, 'illus': illus}
with open(os.path.join(OUT, 'extras.json'), 'w', encoding='utf-8') as f: json.dump(extras, f, ensure_ascii=False, separators=(',', ':'))
print(f'Bilddateien: {len(os.listdir(os.path.join(OUT, "b")))} einzeln, {len(packs)} Pakete = {nfiles} (Grenze 512 inkl. Seite und Daten)')
print(f'{len(out_imgs)} Bilder, {len(out_ents)} Diagnosen, {len(verg)} Vergleiche, {len(reihen)} Reihen, {len(illus)} Schemata, {len(TOP)} Top-Einträge, Platzhalter: {mock}')
for w in warn[:40]: print('WARNUNG', w)
