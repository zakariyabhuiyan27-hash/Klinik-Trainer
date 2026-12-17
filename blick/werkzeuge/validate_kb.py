# Prüft die Wissensbasis-Teile einer Gruppe: python3 -I validate_kb.py G1 <arbeit>/kb
import json, os, re, sys, glob

G = sys.argv[1]
BASE = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'arbeit', 'kb')
FACH = {'derma', 'radio', 'kardio', 'auge', 'patho', 'hno', 'gastro', 'ortho', 'neuro', 'anaest', 'gyn', 'paed', 'uro',
        'nephro', 'haema', 'infekt', 'gefaess', 'pneumo', 'chir', 'notfall', 'onko', 'anatomie', 'histo', 'physio'}
ART = {'krankheit', 'normalbefund', 'anatomie', 'zelle', 'gewebe', 'befundmuster', 'erreger'}
STUFE = {'vorklinik', 'klinik', 'vertiefung'}
errors, warns = [], []
def err(m): errors.append(m)
def warn(m): warns.append(m)

inp = json.load(open(os.path.join(BASE, f'input_{G}.json'), encoding='utf-8'))
want = [x['KT-ID'] for x in inp]
ents, imgs, verg, reihen = [], [], [], []
parts = sorted(glob.glob(os.path.join(BASE, 'parts', f'{G}_*.json')))
if not parts: err('keine Teildateien gefunden: parts/%s_*.json' % G)
for p in parts:
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception as e:
        err(f'{os.path.basename(p)}: kein gültiges JSON: {e}'); continue
    if not isinstance(d, dict): err(f'{os.path.basename(p)}: muss ein Objekt sein'); continue
    for k in d:
        if k not in ('entities', 'images', 'vergleiche', 'reihen', 'group'): warn(f'{os.path.basename(p)}: unbekannter Schlüssel {k}')
    ents += d.get('entities', []); imgs += d.get('images', []); verg += d.get('vergleiche', []); reihen += d.get('reihen', [])

def s(x): return isinstance(x, str) and x.strip() != ''
def strlist(x, lo, hi): return isinstance(x, list) and lo <= len(x) <= hi and all(s(i) for i in x)

ids = {}
for e in ents:
    i = e.get('id', '?')
    if not isinstance(i, str) or not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', i): err(f'Entität: ungültige id {i!r}')
    if i in ids: err(f'Entität {i}: doppelte id')
    ids[i] = e
    art = e.get('art')
    if art not in ART: err(f'{i}: art {art!r} ungültig')
    for f in ('name', 'kurzbild', 'pathophysiologie', 'klinik', 'diagnostik', 'merksatz', 'gruppe'):
        if not s(e.get(f)): err(f'{i}: Feld {f} fehlt/leer')
    if art == 'krankheit' and not s(e.get('therapie')): err(f'{i}: therapie fehlt (art krankheit)')
    if 'therapie' in e and not isinstance(e['therapie'], str): err(f'{i}: therapie muss Text sein')
    if not isinstance(e.get('synonyme', []), list): err(f'{i}: synonyme muss Liste sein')
    if not isinstance(e.get('teilrichtig', []), list): err(f'{i}: teilrichtig muss Liste sein')
    if e.get('fach') not in FACH: err(f'{i}: fach {e.get("fach")!r} ungültig')
    fs = e.get('faecher', [])
    if not isinstance(fs, list) or not fs or any(f not in FACH for f in fs): err(f'{i}: faecher ungültig {fs}')
    elif e.get('fach') not in fs: err(f'{i}: fach muss in faecher stehen')
    if e.get('stufe') not in STUFE: err(f'{i}: stufe ungültig')
    if e.get('relevanz') not in (1, 2, 3): err(f'{i}: relevanz 1–3')
    if not strlist(e.get('merkmale'), 3, 6): err(f'{i}: merkmale 3–6 Texte')
    if not strlist(e.get('pruefung'), 2, 6): err(f'{i}: pruefung 2–6 Texte')
    dd = e.get('ddx')
    if not isinstance(dd, list) or not (2 <= len(dd) <= 6) or not all(isinstance(x, dict) and s(x.get('name')) and s(x.get('abgrenzung')) for x in dd):
        err(f'{i}: ddx 2–6 Einträge mit name und abgrenzung')
    fall = e.get('fall')
    if art == 'krankheit' and not fall: warn(f'{i}: kein fall (Fallkette) – bitte ergänzen, wenn sinnvoll')
    if fall:
        for f in ('leitsymptom',):
            if not s(fall.get(f)): err(f'{i}: fall.{f} fehlt')
        for f in ('anamnese', 'befund'):
            if not strlist(fall.get(f), 1, 6): err(f'{i}: fall.{f} 1–6 Texte')
        for q in ('diagnostik', 'therapie'):
            qq = fall.get(q)
            if not isinstance(qq, dict) or not s(qq.get('frage')): err(f'{i}: fall.{q}.frage fehlt'); continue
            op = qq.get('optionen')
            if not isinstance(op, list) or len(op) != 4: err(f'{i}: fall.{q} braucht genau 4 optionen'); continue
            if sum(1 for o in op if o.get('ok') is True) != 1: err(f'{i}: fall.{q} braucht genau eine ok:true')
            if not all(s(o.get('t')) and s(o.get('warum')) and isinstance(o.get('ok'), bool) for o in op): err(f'{i}: fall.{q} optionen brauchen t, ok, warum')
        name = (e.get('name') or '').lower()
        txt = ' '.join([fall.get('leitsymptom', '')] + fall.get('anamnese', []) + fall.get('befund', [])).lower()
        if len(name) > 5 and name in txt: warn(f'{i}: fall verrät vermutlich die Diagnose („{e.get("name")}“ steht im Text)')

seen = {}
for im in imgs:
    k = im.get('kt')
    if k not in want: err(f'Bild {k}: nicht in der Eingabe'); continue
    if k in seen: err(f'Bild {k}: doppelt'); continue
    seen[k] = im
    if im.get('entity') not in ids: err(f'{k}: entity {im.get("entity")!r} nicht definiert')
    if im.get('schwierigkeit') not in (1, 2, 3, 4): err(f'{k}: schwierigkeit 1–4')
    if not s(im.get('befund')): err(f'{k}: befund fehlt')
    if not strlist(im.get('merkmale'), 2, 6): err(f'{k}: merkmale 2–6 Texte')
    h = im.get('hinweise')
    if not strlist(h, 3, 3): err(f'{k}: genau 3 hinweise')
    else:
        e = ids.get(im.get('entity'))
        if e:
            names = [e['name']] + [x for x in e.get('synonyme', []) if len(x) > 4]
            for hh in h:
                for n in names:
                    if n and n.lower() in hh.lower(): warn(f'{k}: Hinweis nennt die Diagnose („{n}“): {hh[:60]}')
    b = im.get('beschreibung')
    if not isinstance(b, dict) or not all(s(b.get(x)) for x in ('lokalisation', 'morphologie', 'verteilung', 'groesse', 'besonderheiten')):
        err(f'{k}: beschreibung mit lokalisation, morphologie, verteilung, groesse, besonderheiten')
    if 'neben' in im and not isinstance(im['neben'], list): err(f'{k}: neben muss Liste sein')
    if 'frage' in im and not s(im['frage']): err(f'{k}: frage leer')
missing = [k for k in want if k not in seen]
if missing: err(f'{len(missing)} Bilder fehlen: {", ".join(missing[:20])}{" …" if len(missing) > 20 else ""}')
used = {im.get('entity') for im in imgs}
for i in ids:
    if i not in used: warn(f'Entität {i} hat kein Bild')
for v in verg:
    vid = v.get('id', '?')
    es = v.get('entities', [])
    if not isinstance(es, list) or not 2 <= len(es) <= 3 or any(x not in ids for x in es): err(f'vergleich {vid}: entities 2–3 definierte ids')
    if not s(v.get('titel')) or not s(v.get('fazit')): err(f'vergleich {vid}: titel/fazit fehlt')
    m = v.get('merkmale', [])
    if not isinstance(m, list) or len(m) < 3: err(f'vergleich {vid}: mind. 3 merkmale')
    else:
        for x in m:
            if not s(x.get('merkmal')) or not isinstance(x.get('werte'), dict) or set(x['werte']) != set(es): err(f'vergleich {vid}: merkmal {x.get("merkmal")!r} braucht werte für alle entities')
for r in reihen:
    rid = r.get('id', '?')
    st = r.get('schritte', [])
    if not s(r.get('titel')) or not s(r.get('frage')): err(f'reihe {rid}: titel/frage fehlt')
    if not isinstance(st, list) or not 3 <= len(st) <= 6: err(f'reihe {rid}: 3–6 schritte')
    else:
        for x in st:
            if x.get('kt') not in want: err(f'reihe {rid}: kt {x.get("kt")} nicht in der Eingabe')
            if not s(x.get('label')) or not s(x.get('text')): err(f'reihe {rid}: label/text fehlt')
print(f'{G}: {len(ids)} Entitäten, {len(seen)}/{len(want)} Bilder, {len(verg)} Vergleiche, {len(reihen)} Reihen')
for w in warns[:60]: print('WARNUNG', w)
if len(warns) > 60: print(f'… {len(warns) - 60} weitere Warnungen')
for e in errors[:80]: print('FEHLER', e)
if len(errors) > 80: print(f'… {len(errors) - 80} weitere Fehler')
print('OK' if not errors else f'{len(errors)} FEHLER')
