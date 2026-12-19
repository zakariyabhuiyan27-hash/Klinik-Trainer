"""Alle frei zugänglichen Fallberichte (PUB_TYPE "Case Reports", OPEN_ACCESS) aus Europe PMC: nur benötigte Felder als JSONL je Jahr."""
import kat, json, os, re, html, sys
from concurrent.futures import ThreadPoolExecutor
D = os.path.join(kat.DL, 'epmc'); os.makedirs(D, exist_ok=True)
B = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
def year(part):
    y, a, b = part
    out = f'{D}/{y}_{a}.jsonl'
    if os.path.exists(out + '.done'): return y
    q = f'PUB_TYPE:"Case Reports" AND OPEN_ACCESS:y AND FIRST_PDATE:[{y}-{a} TO {y}-{b}]'
    cur, n = '*', 0
    with open(out, 'w') as fo:
        while True:
            j = kat.get(B, params={'query': q, 'format': 'json', 'pageSize': 1000, 'resultType': 'core', 'cursorMark': cur}, timeout=300).json()
            for r in j.get('resultList', {}).get('result', []):
                mesh = r.get('meshHeadingList', {}).get('meshHeading', [])
                ab = html.unescape(re.sub(r'<[^>]+>', ' ', r.get('abstractText') or ''))
                fo.write(json.dumps({'pmcid': r.get('pmcid'), 'pmid': r.get('pmid'), 'doi': r.get('doi'), 'src': r.get('source'), 'id': r.get('id'),
                  'title': r.get('title'), 'year': r.get('pubYear'), 'lic': r.get('license'), 'journal': (r.get('journalInfo') or {}).get('journal', {}).get('title'),
                  'authors': ', '.join((r.get('authorString') or '').split(', ')[:3]) + (' u. a.' if (r.get('authorString') or '').count(',') > 2 else ''),
                  'mesh': [m.get('descriptorName') for m in mesh], 'mesh_major': [m.get('descriptorName') for m in mesh if m.get('majorTopic_YN') == 'Y'],
                  'kw': (r.get('keywordList') or {}).get('keyword', []), 'abs': kat.anfang(ab, 300)}, ensure_ascii=False) + '\n'); n += 1
            nxt = j.get('nextCursorMark')
            if not nxt or nxt == cur or not j.get('resultList', {}).get('result'): break
            cur = nxt
    open(out + '.done', 'w').write(str(n)); return y
Q4 = [('01-01', '03-31'), ('04-01', '06-30'), ('07-01', '09-30'), ('10-01', '12-31')]
parts = [(y, a, b) for y in range(2026, 2004, -1) for a, b in Q4] + [(y, '01-01', '12-31') for y in range(2004, 1799, -1)]
with ThreadPoolExecutor(12) as ex: list(ex.map(year, parts))
print('fertig')
