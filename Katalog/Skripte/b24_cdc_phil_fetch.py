"""CDC Public Health Image Library: Detailseiten (pid 1..N) lesen und Felder als JSONL zwischenspeichern."""
import kat, re, html, json, os, threading, sys
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'phil'); os.makedirs(D, exist_ok=True); OUT = f'{D}/phil.jsonl'
done = set()
if os.path.exists(OUT):
    for l in open(OUT):
        try: done.add(json.loads(l)['pid'])
        except Exception: pass
lock = threading.Lock(); fo = open(OUT, 'a')
def clean(s): return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', s or '')).split())
def field(t, a, b):
    m = re.search(re.escape(a) + r'\s*\|(.*?)\|\s*' + re.escape(b), t)
    return ' '.join(m.group(1).replace('|', ' ').split()) if m else None
def one(pid):
    if pid in done: return
    try:
        import requests
        h = None
        for i in range(4):   # ohne Cookies: ASP.NET-Sitzungen würden parallele Abrufe sonst nacheinander abarbeiten
            try:
                r = requests.get(f'https://wwwn.cdc.gov/phil/Details.aspx?pid={pid}', timeout=60, headers={'User-Agent': 'Mozilla/5.0 (catalog script)'})
                if r.status_code == 200: h = r.text; break
            except Exception: pass
        if h is None: return
    except Exception as e: return
    lid = re.findall(r'id="[^"]*lblID"[^>]*>(.*?)</span>', h, re.S)
    if not lid or not lid[0].strip(): rec = {'pid': pid, 'missing': True}
    else:
        body = re.sub(r'<script.*?</script>|<style.*?</style>', '', h, flags=re.S)
        t = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' | ', body)).split())
        mesh = [clean(x) for x in re.findall(r'id="[^"]*tvMeSHStringn\d+"[^>]*>(.*?)</a>', h, re.S)]
        hi = re.search(r'href="([^"]+)"[^>]*>\s*Click here for hi-resolution image\s*\(([^)]+)\)', h)
        rec = {'pid': pid, 'caption': field(t, 'Caption:', 'High Resolution:') or field(t, 'Caption:', 'Content Provider(s):'),
               'provider': field(t, 'Content Provider(s):', 'Creation Date:'), 'date': field(t, 'Creation Date:', 'Photo Credit:'),
               'credit': field(t, 'Photo Credit:', 'Links:'), 'mesh': list(dict.fromkeys(m for m in mesh if m)),
               'copyright': clean((re.findall(r'id="[^"]*lblCopyRight"[^>]*>(.*?)</span>', h, re.S) or [''])[0])[:400],
               'hires': (hi.group(1) if hi else None), 'hires_size': (hi.group(2) if hi else None)}
    with lock: fo.write(json.dumps(rec) + '\n'); fo.flush()
N = int(sys.argv[1]) if len(sys.argv) > 1 else 26000
with ThreadPoolExecutor(12) as ex: list(ex.map(one, range(1, N + 1)))
print('fertig', N)
