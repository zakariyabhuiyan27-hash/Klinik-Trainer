# Eingabedateien je Fachgruppe für die Wissensbasis-Agenten
import csv, json, os, re, sys
base = sys.argv[1]; outdir = sys.argv[2]
rows = list(csv.DictReader(open(os.path.join(base, 'bildindex.csv'), encoding='utf-8-sig'), delimiter=';'))
cm = json.load(open(os.path.join(base, 'convert_meta.json')))
marked_of = {v['marked']: k for k, v in cm['regions'].items()}   # markierte Variante → unmarkiertes Bild
def group(r):
    o = r['Ordner'].split('/')[-1][:2]; mod = r['Modalität (kurz)']; dx = r['Diagnose / Thema']
    if o == '01': return 'G1'
    if o == '07': return 'G7' if 'OCT' in mod else 'G1'
    if o == '27':
        return 'G1' if re.search(r'Pneumomediastin|Dextrokard|Aortendissektion', dx) else 'G2'
    if o in ('02', '06', '05'): return 'G2'
    if o in ('10', '12'): return 'G3'
    if o in ('11', '26', '29'): return 'G4'
    if o in ('18', '19', '20'): return 'G5'
    if o == '30': return 'G5' if 'Brugada' in dx else 'G9'
    if o in ('04', '32'): return 'G6'
    if o == '17': return 'G7'
    if o in ('14', '15', '16'): return 'G8'
    if o in ('21', '08', '09', '22', '03'): return 'G9'
    if o in ('23', '24', '25'): return 'G10'
    return '??'
F = ['KT-ID', 'Fachgebiet', 'Modalität', 'Modalität (kurz)', 'Körperregion', 'Titel', 'Diagnose / Thema', 'Was ist zu sehen? (detaillierte Beschreibung)', 'Lernhinweise', 'Unterschiede zu ähnlichen Bildern (Vielfalt)', 'Patient', 'Original-Label im Datensatz', 'Datenbank']
groups = {}
for r in rows:
    if r['ACHTUNG (vor Nutzung beachten)'].strip(): continue
    if r['KT-ID'] in marked_of: continue          # markierte Varianten erben vom unmarkierten Bild
    g = group(r)
    groups.setdefault(g, []).append({k: r[k] for k in F})
for g, items in sorted(groups.items()):
    json.dump(items, open(os.path.join(outdir, f'input_{g}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(g, len(items))
