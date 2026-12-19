# Ordnet nach dem Zusammenführen der Wissensbasis zu: Top-100-Liste → Diagnose-IDs, Schemata (Illustrationen) → Diagnosen
import json, os, glob, re, sys, csv
SP = sys.argv[1]
ents = {}
for p in sorted(glob.glob(os.path.join(SP, 'kb', 'parts', 'G*_*.json'))):
    for e in json.load(open(p, encoding='utf-8')).get('entities', []):
        ents.setdefault(e['id'], e)
imgs_of = {}
for p in sorted(glob.glob(os.path.join(SP, 'kb', 'parts', 'G*_*.json'))):
    for i in json.load(open(p, encoding='utf-8')).get('images', []):
        imgs_of[i['entity']] = imgs_of.get(i['entity'], 0) + 1

def find(hints, fach=None):
    cands = []
    for h in hints:
        for eid, e in ents.items():
            if not imgs_of.get(eid): continue
            if eid == h: cands.append((0, -e.get('relevanz', 1), len(eid), eid))
            elif h in eid: cands.append((1 + (e.get('art') != 'krankheit'), -e.get('relevanz', 1), len(eid), eid))
        if cands: break
    return sorted(cands)[0][3] if cands else None

top = json.load(open(os.path.join(SP, 'kb', 'top100_src.json'), encoding='utf-8'))
OVR = json.load(open(os.path.join(SP, 'kb', 'top100_override.json'), encoding='utf-8')) if os.path.exists(os.path.join(SP, 'kb', 'top100_override.json')) else {}
out, miss = [], []
for name, fach, hints in top:
    eid = OVR[name] if name in OVR else find(hints, fach)
    out.append({'name': name, 'fach': fach, 'id': eid})
    if not eid: miss.append(name)
json.dump(out, open(os.path.join(SP, 'kb', 'top100.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('Top 100:', sum(1 for x in out if x['id']), 'mit Bild;', 'ohne:', ', '.join(miss))
used = {}
for x in out:
    if x['id']: used.setdefault(x['id'], []).append(x['name'])
dups = {k: v for k, v in used.items() if len(v) > 1}
if dups: print('Mehrfach zugeordnet:', dups)

# Schemata: Schlüsselwort im Thema der Illustration → Teilstrings von Diagnose-IDs
rows = list(csv.DictReader(open(os.path.join(SP, 'drive', 'bildindex.csv'), encoding='utf-8-sig'), delimiter=';'))
RULES = [
    (r'Pneumothorax', ['pneumothorax']),
    (r'Myokardinfarkt', ['stemi', 'infarkt']),
    (r'Atherosklerot', ['stemi', 'infarkt']),
    (r'Koronararterien', ['stemi', 'infarkt']),
    (r'Erregungsleitungssystem|Erregungsbildungs', ['av-block', 'schenkelblock', 'wpw', 'praeexzitation', 'sinus']),
    (r'EKG-Komplex', ['normal', 'av-block', 'sinus']),
    (r'Auskultationsorte', ['geraeusch', 'herzgeraeusch', 'systolisch', 'holosystol']),
    (r'Ischämischer Schlaganfall', ['schlaganfall', 'hirninfarkt', 'infarkt']),
    (r'Funktionelle Gliederung des Kortex|Großhirn', ['schlaganfall', 'hirninfarkt', 'glioblastom', 'gliom']),
    (r'Hirnnerven', ['vestibularis', 'schwannom']),
    (r'Ohr', ['vestibularis', 'schwannom']),
    (r'Auge|Augapfel', ['makula', 'neovaskular', 'drusen', 'cnv', 'oct']),
    (r'Pankreas', ['pankreas']),
    (r'Leber', ['hepatozellul', 'lebermetast', 'lebertumor', 'hcc']),
    (r'Niere(?!n und)|Nieren und Nierengefäße|Niere:', ['nierenzell', 'pyelonephritis']),
    (r'weiblichen Geschlechtsorgane', ['extrauterin', 'tubar']),
    (r'männlichen Geschlechtsorgane', ['prostata']),
    (r'Verdauungs', ['kolon', 'colitis', 'polyp', 'oesophag', 'barrett', 'volvulus']),
    (r'Hämatopoese', ['promyelozyt', 'myelozyt', 'metamyelozyt', 'granulozyt', 'erythroblast', 'unreif']),
    (r'Neutrophiler', ['neutrophil']),
    (r'T-Lymphozyt|B-Lymphozyt', ['lymphozyt']),
    (r'Makrophage', ['monozyt']),
    (r'Staphylococcus', ['staphylo', 'impetigo']),
    (r'Lungentuberkulose|tuberculosis', ['tuberkulose', 'mycobacter', 'saeurefest']),
    (r'Plasmodium|Malaria', ['malaria', 'plasmodium']),
    (r'Schildzecke|Ixodes', ['zecke', 'ixodes', 'erythema-migrans']),
    (r'Erythema migrans', ['erythema-migrans']),
    (r'Anopheles', ['anopheles', 'malaria']),
    (r'Aedes', ['aedes']),
    (r'Gasaustausch', ['lungenoedem', 'emphysem', 'fibrose']),
    (r'Atemwege|Bronchialbaum|Lungenlappen', ['atelektase', 'pneumonie', 'lungenkarzinom', 'raumforderung']),
    (r'Haut(?!farbe)|Epidermis', ['basalzell', 'plattenepithel', 'melanom', 'bowen']),
    (r'Lymphsystem|lymphatischen Organe', ['lymphknoten', 'lymphom']),
]
illus = [r for r in rows if r['Ordner'].split('/')[-1][:2] in ('23', '24', '25') and not r['ACHTUNG (vor Nutzung beachten)'].strip()]
smap = {}
for r in illus:
    th = r['Diagnose / Thema'] + ' ' + r['Titel']
    for rx, subs in RULES:
        if re.search(rx, th):
            for eid in ents:
                if not imgs_of.get(eid): continue
                if any(s in eid for s in subs):
                    L = smap.setdefault(eid, [])
                    if r['KT-ID'] not in L and len(L) < 2: L.append(r['KT-ID'])
json.dump(smap, open(os.path.join(SP, 'kb', 'schema_map.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('Schemata für', len(smap), 'Diagnosen')
