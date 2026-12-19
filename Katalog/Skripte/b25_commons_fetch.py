"""Wikimedia Commons, rücksichtsvoll (1 Anfrage gleichzeitig, Pausen, Retry-After beachten): Dateien in medizinischen Kategorien
mit sichtbaren Kategorien und Lizenz (aus den versteckten Lizenzkategorien). Fortsetzbar über eine Zustandsdatei."""
import kat, json, os, re, time, collections, requests
D = os.path.join(kat.DL, 'commons'); os.makedirs(D, exist_ok=True)
OUT, STATE = f'{D}/commons.jsonl', f'{D}/state.json'
API = 'https://commons.wikimedia.org/w/api.php'
H = {'User-Agent': 'KlinikTrainer-Katalog/1.0 (Bildkatalog fuer medizinische Lehre; nur Lesen der Metadaten)'}
ROOTS = [('Radiopaedia', 3), ('Diseases and disorders', 6), ('Dermatology', 5), ('Medical imaging', 5), ('Radiography', 5), ('Computed tomography images', 5),
         ('Ultrasound images', 5), ('Endoscopy', 4), ('Endoscopic images', 4), ('Histopathology', 5), ('Gross pathology', 4), ('Ophthalmology', 4), ('Hematology', 4),
         ('Cytopathology', 4), ('Echocardiography', 4), ('Nuclear medicine', 4), ('Mammography', 4), ('Angiography', 4), ('Pathology', 4), ("Gray's Anatomy plates", 3), ('Medical illustrations', 4)]
EXT = ('.jpg', '.jpeg', '.png', '.gif', '.svg', '.tif', '.tiff', '.webp', '.webm', '.ogv', '.mp4')
LIC = [('CC-ZERO', 'CC0'), ('CC0', 'CC0'), ('PD-', 'Public Domain'), ('PD ', 'Public Domain'), ('PUBLIC DOMAIN', 'Public Domain'), ('CC-BY-SA', 'CC BY-SA'),
       ('CC-BY-NC', 'CC BY-NC'), ('CC-BY-ND', 'CC BY-ND'), ('CC-BY', 'CC BY'), ('GFDL', 'GFDL'), ('FAL', 'Free Art License')]
def lic_from(hidden):
    f = []
    for h in hidden:
        u = h.upper()[9:]
        for k, v in LIC:
            if u.startswith(k) or (k == 'PUBLIC DOMAIN' and k in u):
                ver = re.findall(r'(\d\.\d)', h); f.append(v + (' ' + ver[0] if ver and v.startswith('CC BY') else '')); break
    return '; '.join(dict.fromkeys(f)) or None
last = [0.0]
def q(params):
    params = {'action': 'query', 'format': 'json', 'formatversion': 2, 'maxlag': 5, **params}
    for i in range(8):
        wait = 1.2 - (time.time() - last[0])
        if wait > 0: time.sleep(wait)
        last[0] = time.time()
        try:
            r = requests.get(API, params=params, headers=H, timeout=90)
            if r.status_code == 429 or 'maxlag' in r.text[:200]:
                time.sleep(int(r.headers.get('retry-after', 30)) + 2); continue
            return r.json()
        except Exception: time.sleep(10)
    return {}
st = json.load(open(STATE)) if os.path.exists(STATE) else {'queue': [[c, 0, c] for c, _ in ROOTS], 'seen_c': [], 'n': 0}
dq, seen_c, maxd = collections.deque(st['queue']), set(st['seen_c']), dict(ROOTS)
seen_f = set()
if os.path.exists(OUT):
    for l in open(OUT): seen_f.add(json.loads(l)['title'])
CAT_CAP, FILE_CAP = int(os.environ.get('CAT_CAP', 6000)), int(os.environ.get('FILE_CAP', 200000))
with open(OUT, 'a') as fo:
    while dq and len(seen_c) < CAT_CAP and len(seen_f) < FILE_CAP:
        cat, d, root = dq.popleft()
        if cat in seen_c: continue
        cont = {}
        while True:
            j = q({'generator': 'categorymembers', 'gcmtitle': 'Category:' + cat, 'gcmtype': 'file', 'gcmlimit': 50, 'prop': 'categories|info', 'inprop': 'url',
                   'clprop': 'hidden', 'cllimit': 'max', **cont})
            for p in j.get('query', {}).get('pages', []):
                t = p['title']
                if t in seen_f or not t.lower().endswith(EXT) or 'categories' not in p: continue
                cs = p['categories']; seen_f.add(t)
                fo.write(json.dumps({'title': t, 'root': root, 'cat': cat, 'cats': [c['title'][9:] for c in cs if not c.get('hidden')],
                                     'lic': lic_from([c['title'] for c in cs if c.get('hidden')]), 'url': p.get('fullurl')}) + '\n')
            if 'continue' not in j: break
            cont = {k: v for k, v in j['continue'].items()}
        if d < maxd[root]:
            cont = {}
            while True:
                j = q({'list': 'categorymembers', 'cmtitle': 'Category:' + cat, 'cmtype': 'subcat', 'cmlimit': 500, **cont})
                dq.extend([m['title'][9:], d + 1, root] for m in j.get('query', {}).get('categorymembers', []))
                if 'continue' not in j: break
                cont = {'cmcontinue': j['continue']['cmcontinue']}
        seen_c.add(cat); fo.flush()
        if len(seen_c) % 20 == 0:
            json.dump({'queue': list(dq), 'seen_c': sorted(seen_c)}, open(STATE + '.tmp', 'w')); os.replace(STATE + '.tmp', STATE)
json.dump({'queue': list(dq), 'seen_c': sorted(seen_c)}, open(STATE, 'w'))
print('Kategorien', len(seen_c), 'Dateien', len(seen_f), 'Warteschlange', len(dq))
