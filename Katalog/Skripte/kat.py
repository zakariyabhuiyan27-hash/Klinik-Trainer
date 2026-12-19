"""Gemeinsame Funktionen für den Bild- und Fallkatalog (Klinik Trainer).
Jede Quelle hat ein eigenes Skript, das nur Metadaten (Listen, Labels, Beschreibungen)
von der Quelle lädt und daraus eine Excel-Datei baut. Bilder werden NICHT gespeichert."""
import re, os, sys, json, time, datetime, zlib, struct, io
import requests, xlsxwriter, pandas as pd

STAND = datetime.date.today().isoformat()
KAT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # .../Katalog
DL = os.environ.get('KAT_DL', '/tmp/claude-0/s/669709431568/scratchpad/dl')  # Download-Zwischenablage
BAD = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0 (catalog script)'

def get(url, tries=5, **kw):
    for i in range(tries):
        try:
            r = S.get(url, timeout=kw.pop('timeout', 120), **kw)
            if r.status_code in (429, 500, 502, 503, 504): raise IOError(r.status_code)
            return r
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(2 * (i + 1))

def dl(url, path):
    """Datei einmal herunterladen (Zwischenablage), vorhandene wiederverwenden."""
    if os.path.exists(path) and os.path.getsize(path) > 0: return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with get(url, stream=True) as r:
        r.raise_for_status()
        with open(path + '.part', 'wb') as f:
            for c in r.iter_content(1 << 20): f.write(c)
    os.replace(path + '.part', path); return path

# ---------- ZIP aus dem Netz lesen, ohne es ganz herunterzuladen (HTTP-Range) ----------
def _rng(url, a, b):
    r = get(url, headers={'Range': f'bytes={a}-{b}'}); r.raise_for_status()
    if r.status_code != 206 and len(r.content) > b - a + 1: return r.content[a:b + 1]
    return r.content

def remote_zip_names(url, size=None):
    """Liefert [(name, entpackte_Größe)] aus dem Inhaltsverzeichnis eines entfernten ZIP."""
    if size is None:
        h = S.head(url, allow_redirects=True, timeout=60); size = int(h.headers['Content-Length'])
    tail = _rng(url, max(0, size - 70000), size - 1)
    i = tail.rfind(b'PK\x05\x06'); eocd = tail[i:]
    cd_n, cd_size, cd_off = struct.unpack('<HII', eocd[10:20])[0], *struct.unpack('<II', eocd[12:20])
    j = tail.rfind(b'PK\x06\x06')
    if j != -1 or cd_off == 0xFFFFFFFF:   # ZIP64
        z = tail[j:]; cd_n, cd_size, cd_off = struct.unpack('<QQQ', z[32:56])
    cd = _rng(url, cd_off, cd_off + cd_size - 1)
    out, p = [], 0
    while p < len(cd) and cd[p:p + 4] == b'PK\x01\x02':
        flag = struct.unpack('<H', cd[p + 8:p + 10])[0]
        csize, usize = struct.unpack('<II', cd[p + 20:p + 28])
        nl, el, cl = struct.unpack('<HHH', cd[p + 28:p + 34])
        lho = struct.unpack('<I', cd[p + 42:p + 46])[0]
        name = cd[p + 46:p + 46 + nl].decode('utf-8' if flag & 0x800 else 'cp437', 'replace')
        ex = cd[p + 46 + nl:p + 46 + nl + el]; q = 0
        while q + 4 <= len(ex):                      # ZIP64-Zusatzfeld auswerten
            hid, hl = struct.unpack('<HH', ex[q:q + 4]); d = ex[q + 4:q + 4 + hl]
            if hid == 1:
                k = 0
                if usize == 0xFFFFFFFF: usize = struct.unpack('<Q', d[k:k + 8])[0]; k += 8
                if csize == 0xFFFFFFFF: csize = struct.unpack('<Q', d[k:k + 8])[0]; k += 8
                if lho == 0xFFFFFFFF: lho = struct.unpack('<Q', d[k:k + 8])[0]
            q += 4 + hl
        out.append((name, usize, lho, csize)); p += 46 + nl + el + cl
    return out

def remote_zip_read(url, entry):
    """Eine einzelne Datei (entry aus remote_zip_names) aus entferntem ZIP lesen."""
    name, usize, lho, csize = entry
    h = _rng(url, lho, lho + 29)
    comp = struct.unpack('<H', h[8:10])[0]
    nl, el = struct.unpack('<HH', h[26:30])
    data = _rng(url, lho + 30 + nl + el, lho + 30 + nl + el + csize - 1)
    return data if comp == 0 else zlib.decompressobj(-15).decompress(data)

# ---------- Excel schreiben ----------
def clean(v):
    if v is None: return None
    if isinstance(v, float) and v != v: return None
    if isinstance(v, str):
        v = BAD.sub('', v).strip()
        if len(v) > 32000: v = v[:32000] + ' …[gekürzt]'
        return v if v else None
    if hasattr(v, 'item'):
        try: v = v.item()
        except Exception: pass
    if isinstance(v, (list, tuple)): return clean('; '.join(str(x) for x in v))
    return v

def write_book(path, info, sheets):
    """info: Liste (Feld, Inhalt) fürs Blatt „Info“.
    sheets: Liste von dict(name=..., df=DataFrame, url=[Spaltennamen], widths={Spalte: Breite})."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    wb = xlsxwriter.Workbook(path + '.tmp.xlsx', {'constant_memory': True, 'strings_to_urls': False,
        'strings_to_formulas': False, 'strings_to_numbers': False, 'nan_inf_to_errors': True})
    base = {'font_name': 'Arial', 'font_size': 10, 'valign': 'top'}
    f_txt = wb.add_format(base); f_wrap = wb.add_format({**base, 'text_wrap': True})
    f_head = wb.add_format({**base, 'bold': True, 'bg_color': '#DCE6F1', 'border': 1, 'text_wrap': True})
    f_key = wb.add_format({**base, 'bold': True, 'text_wrap': True, 'bg_color': '#F2F2F2'})
    f_url = wb.add_format({**base, 'font_color': '#0563C1', 'underline': 1})
    ws = wb.add_worksheet('Info'); ws.set_column(0, 0, 30); ws.set_column(1, 1, 120)
    ws.write_row(0, 0, ['Feld', 'Inhalt'], f_head)
    for i, (k, v) in enumerate(info, 1):
        ws.write_string(i, 0, str(k), f_key)
        v = clean(v)
        if isinstance(v, str) and v.startswith('http') and ' ' not in v and len(v) < 255:
            ws.write_url(i, 1, v, f_url, string=v)
        elif v is not None: ws.write(i, 1, v, f_wrap)
    for sh in sheets:
        df = sh['df']; urlc = set(sh.get('url', [])); widths = sh.get('widths', {})
        chunks = [df.iloc[i:i + 1_000_000] for i in range(0, max(len(df), 1), 1_000_000)]
        for ci, part in enumerate(chunks):
            name = sh['name'] if len(chunks) == 1 else f"{sh['name']} {ci + 1}"
            w = wb.add_worksheet(name[:31]); cols = list(df.columns)
            for j, c in enumerate(cols):
                w.set_column(j, j, widths.get(c, min(60, max(10, len(str(c)) + 2))))
            w.write_row(0, 0, cols, f_head); w.freeze_panes(1, 0)
            if len(part): w.autofilter(0, 0, len(part), len(cols) - 1)
            nurl = 0
            for r, row in enumerate(part.itertuples(index=False, name=None), 1):
                for j, v in enumerate(row):
                    v = clean(v)
                    if v is None: continue
                    if cols[j] in urlc and isinstance(v, str) and v.startswith('http') and len(v) < 255 and '"' not in v:
                        if nurl < 65000: w.write_url(r, j, v, f_url, string=v); nurl += 1
                        else: w.write_formula(r, j, f'=HYPERLINK("{v}","{v}")', f_url, v)
                    elif isinstance(v, str): w.write_string(r, j, v, f_txt)
                    elif isinstance(v, bool): w.write_string(r, j, 'ja' if v else 'nein', f_txt)
                    elif isinstance(v, (int, float)): w.write_number(r, j, v, f_txt)
                    else: w.write_string(r, j, str(v), f_txt)
    wb.close(); os.replace(path + '.tmp.xlsx', path)
    print('geschrieben:', os.path.relpath(path, KAT), '|', ', '.join(f"{s['name']}={len(s['df'])}" for s in sheets),
          '|', round(os.path.getsize(path) / 1e6, 1), 'MB')

def register(kat_id, rows):
    """Zählungen für das Diagnose-Register sichern: rows = [(Befund_original, Anzahl, Spalte_zum_Filtern)]."""
    os.makedirs(os.path.join(KAT, 'Skripte', 'register'), exist_ok=True)
    with open(os.path.join(KAT, 'Skripte', 'register', kat_id + '.json'), 'w') as f:
        json.dump([list(map(lambda x: x if not hasattr(x, 'item') else x.item(), r)) for r in rows], f, ensure_ascii=False, indent=0)

def label_counts(series, sep=None):
    s = series.dropna().astype(str)
    if sep: s = s.str.split(sep).explode().str.strip()
    return s[s != ''].value_counts()

def nutzbar(lic):
    """Einordnung einer Lizenzangabe für Klinik Trainer (kommerzielle Nutzung)."""
    raw = str(lic or '')
    l = ' ' + raw.upper().replace('_', ' ').replace('-', ' ') + ' '
    if not raw.strip() or l.strip() in ('NAN', 'NONE'): return 'Unklar'
    if ' NC' in l or 'NONCOMMERCIAL' in l.replace(' ', '') or 'NON COMMERCIAL' in l: return 'Nein (nur nicht-kommerziell)'
    if 'CREDENTIALED' in l or 'RESTRICTED' in l or 'DATA USE AGREEMENT' in l: return 'Nein (nur mit Zugangsvertrag)'
    if ' ND' in l or 'NODERIV' in l.replace(' ', '') or 'NO DERIVATIVES' in l: return 'Ja, aber nur unverändert (ND)'
    if 'CC0' in l or 'CC 0 ' in l or 'CC ZERO' in l or 'PUBLIC DOMAIN' in l or l.strip().startswith('PD') or 'GEMEINFREI' in l: return 'Ja'
    if 'SHAREALIKE' in l.replace(' ', '') or 'CC BY SA' in l: return 'Ja (Share-Alike: Bearbeitungen unter gleicher Lizenz)'
    if 'GNU GENERAL PUBLIC' in l or ' GPL' in l: return 'Ja (GPL: Weitergabe unter GPL)'
    if any(k in l for k in ['CC BY', 'CCBY', 'CREATIVE COMMONS ATTRIBUTION', 'ODC BY', 'ODBL', 'OPEN DATA COMMONS', 'MIT LICENSE', 'BSD', 'APACHE']): return 'Ja'
    return 'Unklar'

def uniq_list(s):
    """"['ct', 'ct', 'mri']" -> "ct; mri" (Reihenfolge bleibt)."""
    if s is None or (isinstance(s, float) and s != s): return None
    if not isinstance(s, str): s = str(list(s))
    t = [x.strip().strip("'\"") for x in s.strip('[]').split(',')]
    out = []
    for x in t:
        if x and x not in out: out.append(x)
    return '; '.join(out) or None

def anfang(t, n=400):
    if not isinstance(t, str): return None
    t = ' '.join(t.split())
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + ' …'
