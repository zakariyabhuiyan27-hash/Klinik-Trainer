# Bilder aus dem Drive-Archiv in Web-Bilder umwandeln: neutrale Dateinamen, WebP, Thumbnails, Befundregion aus markierten Paaren
import csv, os, re, sys, json, hashlib
from PIL import Image, ImageChops, ImageOps
Image.MAX_IMAGE_PIXELS = None
base = sys.argv[1]          # scratchpad/drive
out = sys.argv[2]           # Zielordner (enthält b/ und t/)
os.makedirs(os.path.join(out, 'b'), exist_ok=True); os.makedirs(os.path.join(out, 't'), exist_ok=True)
rows = list(csv.DictReader(open(os.path.join(base, 'bildindex.csv'), encoding='utf-8-sig'), delimiter=';'))
files = {}
for root, _, fs in os.walk(os.path.join(base, 'raw')):
    for f in fs:
        m = re.match(r'(KT-\d{4})', f)
        if m: files[m.group(1)] = os.path.join(root, f)
def neutral(kt): return hashlib.sha1(('kt-blick-2026-' + kt).encode()).hexdigest()[:12]
PLOT = re.compile(r'EKG|EEG|PSG|Phonokardiogramm', re.I)
meta = {}
def load(p):
    im = Image.open(p); im = ImageOps.exif_transpose(im)
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA'); bg = Image.new('RGBA', im.size, (255, 255, 255, 255)); bg.alpha_composite(im); im = bg.convert('RGB')
    elif im.mode == 'I;16' or im.mode == 'I':
        im = im.point(lambda x: x * (1 / 256)).convert('L')
    elif im.mode not in ('RGB', 'L'):
        im = im.convert('RGB')
    return im
for r in rows:
    kt = r['KT-ID']
    if r['ACHTUNG (vor Nutzung beachten)'].strip(): continue
    im = load(files[kt]); w0, h0 = im.size
    plot = bool(PLOT.search(r['Modalität (kurz)']))
    big = im.copy(); big.thumbnail((1600 if plot else 1400,) * 2, Image.LANCZOS)
    n = neutral(kt)
    big.save(os.path.join(out, 'b', n + '.webp'), 'WEBP', quality=90 if plot else 80, method=6)
    th = im.copy(); th.thumbnail((480, 480), Image.LANCZOS)
    th.save(os.path.join(out, 't', n + '.webp'), 'WEBP', quality=72, method=6)
    meta[kt] = {'f': n, 'w': big.size[0], 'h': big.size[1], 'w0': w0, 'h0': h0}
# Befundregion aus markierten Paaren (gleiche Original-ID): Differenzbild → umgebendes Rechteck relativ zur Bildgröße
byorig = {}
for r in rows: byorig.setdefault(r['Original-ID'].split(' ')[0], []).append(r)
regions = {}
for k, grp in byorig.items():
    mk = [r for r in grp if 'markiert' in r['Dateiname']]
    un = [r for r in grp if 'markiert' not in r['Dateiname']]
    if not mk or not un: continue
    for m in mk:
        u = un[0]
        if u['KT-ID'] not in meta or m['KT-ID'] not in meta: continue
        a = load(files[u['KT-ID']]).convert('RGB'); b = load(files[m['KT-ID']]).convert('RGB')
        if a.size != b.size: a = a.resize(b.size, Image.LANCZOS)
        d = ImageChops.difference(a, b).convert('L').point(lambda x: 255 if x > 60 else 0)
        box = d.getbbox()
        if not box: continue
        W, H = b.size
        regions[u['KT-ID']] = {'marked': m['KT-ID'], 'box': [round(box[0] / W, 4), round(box[1] / H, 4), round((box[2] - box[0]) / W, 4), round((box[3] - box[1]) / H, 4)]}
json.dump({'meta': meta, 'regions': regions}, open(os.path.join(base, 'convert_meta.json'), 'w'), indent=0)
print('converted', len(meta), 'regions', len(regions))
