"""Abbildungen aus frei nutzbaren Fallberichten ab 2024 (PMC Open Access auf AWS): Bildunterschrift, Abbildungs-ID, Bilddatei.
Liest je Artikel die Ordnerliste und das JATS-XML (nur <fig>-Elemente), keine Bilder."""
import kat, json, os, re, threading, requests, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'pmcfig'); os.makedirs(D, exist_ok=True)
B = 'https://pmc-oa-opendata.s3.amazonaws.com/'; XL = '{http://www.w3.org/1999/xlink}href'
ids = json.load(open(os.path.join(kat.DL, 'epmc_2024plus_ok.json')))
done = set(l.strip() for l in open(f'{D}/done.txt')) if os.path.exists(f'{D}/done.txt') else set()
lock = threading.Lock(); fo = open(f'{D}/figs.jsonl', 'a'); fd = open(f'{D}/done.txt', 'a'); tl = threading.local()
def sess():
    if not hasattr(tl, 's'): tl.s = requests.Session()
    return tl.s
def get(u):
    for i in range(5):
        try:
            r = sess().get(u, timeout=60)
            if r.status_code in (200, 404): return r
        except Exception: pass
    return None
def one(item):
    pmc, year = item
    if pmc in done: return
    r = get(B + '?list-type=2&prefix=' + pmc + '.')
    if r is None: return
    keys = re.findall(r'<Key>([^<]+)</Key>', r.text)
    xmls = sorted(k for k in keys if k.endswith('.xml') and k.split('/')[-1].startswith(pmc + '.'))
    out = []
    if xmls:
        x = xmls[-1]; folder = x.rsplit('/', 1)[0]; files = {k.split('/')[-1] for k in keys if k.startswith(folder + '/')}
        rx = get(B + x)
        try: root = ET.fromstring(rx.content) if rx is not None and rx.status_code == 200 else None
        except ET.ParseError: root = None
        if root is not None:
            for fig in root.iter('fig'):
                g = fig.find('.//graphic'); href = g.get(XL) if g is not None else None
                img = None
                if href:
                    base = href.rsplit('/', 1)[-1]
                    cand = [f for f in files if f == base or f.rsplit('.', 1)[0] == base.rsplit('.', 1)[0] or f.rsplit('.', 1)[0] == base]
                    img = sorted(cand, key=lambda f: (not f.lower().endswith('.jpg'), f))[0] if cand else None
                cap = fig.find('caption')
                out.append({'pmcid': pmc, 'year': year, 'folder': folder, 'fig_id': fig.get('id'), 'label': ' '.join((fig.findtext('label') or '').split()) or None,
                            'caption': ' '.join(''.join(cap.itertext()).split()) if cap is not None else None, 'img': img})
    with lock:
        for o in out: fo.write(json.dumps(o, ensure_ascii=False) + '\n')
        fd.write(pmc + '\n'); fo.flush(); fd.flush()
with ThreadPoolExecutor(48) as ex: list(ex.map(one, ids))
print('fertig', len(ids))
