# Befundregionen und Lösungs-Overlays: Paare über die vollständige Original-ID (gleiches Ausgangsbild).
# Overlay = Dateiname mit „markiert“ oder (Titel mit „markiert“ bzw. Bearbeitung mit „eingezeichnet“) bei vorhandenem Partner.
import csv, os, re, sys, json
from PIL import Image, ImageChops, ImageOps
base = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(base, 'bildindex.csv'), encoding='utf-8-sig'), delimiter=';'))
files = {}
for root, _, fs in os.walk(os.path.join(base, 'raw')):
    for f in fs:
        m = re.match(r'(KT-\d{4})', f)
        if m: files[m.group(1)] = os.path.join(root, f)
def load(p):
    im = ImageOps.exif_transpose(Image.open(p))
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA'); bg = Image.new('RGBA', im.size, (255, 255, 255, 255)); bg.alpha_composite(im); im = bg
    return im.convert('RGB')
def is_overlay(r):
    return 'markiert' in r['Dateiname'] or 'markiert' in r['Titel'] or 'eingezeichnet' in r['Bearbeitung']
cm = json.load(open(os.path.join(base, 'convert_meta.json')))
byorig = {}
for r in rows: byorig.setdefault(r['Original-ID'].strip(), []).append(r)
regions = {}
for k, grp in byorig.items():
    if len(grp) < 2: continue
    ov = [r for r in grp if is_overlay(r)]
    un = [r for r in grp if not is_overlay(r)]
    if not ov or not un: continue
    for m in ov:
        # Partner: das nächstkleinere nicht markierte Bild derselben Quelle (Overlays folgen direkt auf ihr Original)
        cand = sorted([u for u in un if u['KT-ID'] < m['KT-ID']], key=lambda u: u['KT-ID']) or sorted(un, key=lambda u: u['KT-ID'])
        u = cand[-1]
        a = load(files[u['KT-ID']]); b = load(files[m['KT-ID']])
        if a.size != b.size: a = a.resize(b.size, Image.LANCZOS)
        d = ImageChops.difference(a, b).convert('L').point(lambda x: 255 if x > 60 else 0)
        # Bei mehrfarbigen Segmentierungen mit rotem Tumorlabel nur die roten Flächen (Tumor) als Region nehmen
        if re.search(r'rot = Label', m['Bearbeitung']) and re.search(r'(gelb|cyan|gruen|grün) = Label', m['Bearbeitung']) and 'Tumor' in m['Titel']:
            R, G, Bc = b.split()
            red = Image.merge('RGB', (R, G, Bc)).point(lambda x: x)
            px = b.load(); W, H = b.size
            mask = Image.new('L', b.size, 0); mp = mask.load(); dp = d.load()
            for yy in range(0, H, 2):
                for xx in range(0, W, 2):
                    if dp[xx, yy]:
                        r_, g_, b_ = px[xx, yy]
                        if r_ > 140 and r_ > g_ + 45 and r_ > b_ + 45: mp[xx, yy] = 255
            if mask.getbbox(): d = mask
        box = d.getbbox()
        if not box: continue
        W, H = b.size
        rel = [round(box[0] / W, 4), round(box[1] / H, 4), round((box[2] - box[0]) / W, 4), round((box[3] - box[1]) / H, 4)]
        regions[u['KT-ID']] = {'marked': m['KT-ID'], 'box': rel, 'useful': rel[2] * rel[3] < 0.45}
# Overlays mit eigener Quell-ID (z. B. DICOM-SEG): Partner ist das direkt vorangehende Bild desselben Ordners mit gleicher Schicht bzw. gleichem Titelanfang
R = {r['KT-ID']: r for r in rows}
paired = {v['marked'] for v in regions.values()}
for m in rows:
    if m['KT-ID'] in paired or not ('markiert' in m['Titel'] and 'eingezeichnet' in m['Bearbeitung']): continue
    prev = 'KT-%04d' % (int(m['KT-ID'][3:]) - 1)
    u = R.get(prev)
    if not u or is_overlay(u) or u['Ordner'] != m['Ordner'] or u['KT-ID'] in regions: continue
    sl = lambda r: (re.search(r'\(axiale Schicht[^)]*\)', r['Original-ID']) or re.search(r'$', '')).group(0)
    if not (sl(u) and sl(u) == sl(m)) and u['Titel'].split(' – ')[0] != m['Titel'].split(' – ')[0]: continue
    a_ = load(files[u['KT-ID']]); b_ = load(files[m['KT-ID']])
    if a_.size != b_.size: a_ = a_.resize(b_.size, Image.LANCZOS)
    d = ImageChops.difference(a_, b_).convert('L').point(lambda x: 255 if x > 60 else 0)
    box = d.getbbox()
    if not box: continue
    W, H = b_.size
    rel = [round(box[0] / W, 4), round(box[1] / H, 4), round((box[2] - box[0]) / W, 4), round((box[3] - box[1]) / H, 4)]
    regions[u['KT-ID']] = {'marked': m['KT-ID'], 'box': rel, 'useful': rel[2] * rel[3] < 0.45}
cm['regions'] = regions
json.dump(cm, open(os.path.join(base, 'convert_meta.json'), 'w'), indent=0)
print(len(regions), 'Overlays,', sum(1 for v in regions.values() if v['useful']), 'mit nutzbarer Region')
