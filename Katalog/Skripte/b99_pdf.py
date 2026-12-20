"""PDF „Datenbanken-Uebersicht.pdf“: Umfang und Inhalt aller Datenbanken (HTML -> PDF mit Chromium über Node-Playwright)."""
import kat, json, os, glob, html, openpyxl, subprocess, collections
E = html.escape; K = kat.KAT
rows = json.load(open(os.path.join(K, 'Skripte', 'uebersicht.json')))
by = {r['kid']: r for r in rows}
def info(r):
    if not r.get('datei'): return {}
    p = os.path.join(K, r['datei'])
    if not os.path.exists(p):
        g = sorted(glob.glob(os.path.join(K, 'Faelle', r['kid'] + '*_*.xlsx')) + glob.glob(os.path.join(K, 'Bilder', r['kid'] + '*_*.xlsx')))
        if not g: return {}
        p = g[0]
    wb = openpyxl.load_workbook(p, read_only=True)
    d = {str(a): b for a, b in list(wb['Info'].iter_rows(min_row=2, values_only=True)) if a}; wb.close(); return d
def pick(d, *keys):
    for k in d:
        if any(k.startswith(x) for x in keys): return d[k]
reg = {}
for f in glob.glob(os.path.join(K, 'Skripte', 'register', '*.json')):
    reg[os.path.basename(f)[:-5]] = [e for e in json.load(open(f))]
fmt = lambda n: f'{int(n):,}'.replace(',', '.') if n is not None and n == n else '–'
def badge(t):
    t = str(t or '')
    c = 'ja' if t.startswith('Ja') else 'nein' if t.startswith('Nein') else 'je' if t.startswith('Je') else 'unklar'
    return f'<span class="b {c}">{E(t)}</span>'
GROUPS = [('Echte Patientenfälle', ['F01', 'F02', 'B31']), ('Röntgen, CT, MRT', ['B01', 'B02', 'B32', 'B03', 'B04', 'B27', 'B26', 'B29', 'B38']),
 ('Ultraschall', ['B06', 'B07', 'B36', 'B37']), ('Haut (Dermatologie)', ['B09', 'B10', 'B11', 'B08']), ('Pathologie und Blut', ['B12', 'B13', 'B14']),
 ('Endoskopie', ['B15']), ('Augenheilkunde', ['B05', 'B35']), ('Biosignale: EKG, EEG, Herztöne', ['B16', 'B41', 'B17', 'B18', 'B19', 'B28']),
 ('Infektionen, klinische Fotos, Sammlungen', ['B24', 'B25']), ('Illustrationen und Anatomie', ['B21', 'B22', 'B23', 'B20']),
 ('Fachartikel', ['B30', 'B42', 'B34', 'B33']), ('Weitere Datensätze', ['B40'])]
tot_img = sum(by[k]['anzahl'] or 0 for k in by if k.startswith('B') and k not in ('B26', 'B28', 'B40'))
n_files = sum(1 for r in rows if r.get('datei'))
H = [f'''<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 16mm 15mm 18mm 15mm; }}
body {{ font-family: Inter, "DejaVu Sans", Arial, sans-serif; font-size: 9.6pt; color: #1d2433; line-height: 1.42; }}
h1 {{ font-size: 25pt; margin: 0 0 4mm; letter-spacing: -0.3px; }} h2 {{ font-size: 15pt; margin: 9mm 0 3mm; padding-bottom: 1.5mm; border-bottom: 2px solid #2f5d8a; color: #17324d; }}
h3 {{ font-size: 11.5pt; margin: 0 0 1.5mm; color: #17324d; }} p {{ margin: 0 0 2mm; }} .sub {{ color: #5b6475; font-size: 11pt; margin-bottom: 8mm; }}
.tiles {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 4mm; margin: 6mm 0 8mm; }}
.tile {{ background: #eef3f8; border-radius: 3mm; padding: 4mm; }} .tile .n {{ font-size: 18pt; font-weight: 700; color: #17324d; }} .tile .t {{ color: #4a5568; font-size: 8.6pt; }}
.steps {{ counter-reset: s; }} .step {{ margin: 0 0 2.5mm; padding-left: 9mm; position: relative; }}
.step:before {{ counter-increment: s; content: counter(s); position: absolute; left: 0; top: 0; width: 6mm; height: 6mm; border-radius: 50%; background: #2f5d8a; color: #fff; text-align: center; font-weight: 700; font-size: 8.5pt; line-height: 6mm; }}
table {{ width: 100%; border-collapse: collapse; margin: 2mm 0 4mm; font-size: 8.4pt; }} th {{ background: #dce6f1; text-align: left; padding: 1.6mm 2mm; }}
td {{ border-bottom: 1px solid #e2e8f0; padding: 1.5mm 2mm; vertical-align: top; }} tr {{ break-inside: avoid; }}
.card {{ border: 1px solid #d5dde8; border-left: 4px solid #2f5d8a; border-radius: 2mm; padding: 3mm 4mm; margin: 0 0 3.5mm; break-inside: avoid; }}
.card.off {{ border-left-color: #a0aec0; background: #fafbfc; }} .kv {{ display: grid; grid-template-columns: 30mm 1fr; gap: 0.8mm 3mm; margin-top: 1.5mm; }}
.kv b {{ color: #4a5568; font-weight: 600; }} .id {{ color: #2f5d8a; font-weight: 700; margin-right: 2mm; }} .num {{ font-weight: 700; }}
.b {{ display: inline-block; padding: 0.3mm 2mm; border-radius: 2mm; font-size: 7.8pt; font-weight: 600; }} .b.ja {{ background: #d9f2e3; color: #1d6b3d; }}
.b.nein {{ background: #fde2e1; color: #9b2c2c; }} .b.je {{ background: #fdf0d5; color: #8a5a00; }} .b.unklar {{ background: #ebe4f7; color: #553c9a; }}
.lab {{ color: #4a5568; font-size: 8.4pt; }} .small {{ font-size: 8.2pt; color: #5b6475; }} a {{ color: #2f5d8a; text-decoration: none; word-break: break-all; }}
.pb {{ break-before: page; }} .ov td:nth-child(1) {{ width: 9mm; }} .ov td:nth-child(2) {{ width: 36mm; }} .ov td:nth-child(4) {{ width: 30mm; }} .ov td:nth-child(5) {{ width: 26mm; }} .note {{ background: #fff8e6; border: 1px solid #f3dfa8; border-radius: 2mm; padding: 3mm 4mm; margin: 3mm 0; }}
</style></head><body>
<h1>Bild- und Fallkatalog für Klinik Trainer</h1>
<div class="sub">Frei lizenzierte medizinische Datenbanken: was drin ist, wie viel, unter welcher Lizenz und wo es liegt. Stand: {kat.STAND}</div>
<div class="tiles"><div class="tile"><div class="n">{fmt(tot_img)}</div><div class="t">Bilder, Signale und Untersuchungen einzeln beschrieben</div></div>
<div class="tile"><div class="n">{fmt(by["F01"]["anzahl"])}</div><div class="t">echte Einzelfälle aus Fallberichten (MultiCaRe){(" + " + fmt(by["F02"]["anzahl"]) + " Fallbericht-Artikel (Europe PMC)") if by.get("F02") and by["F02"].get("anzahl") else ""}</div></div>
<div class="tile"><div class="n">{n_files}</div><div class="t">Datenbanken mit eigenem Excel-Katalog</div></div>
<div class="tile"><div class="n">{len([r for r in rows if not r["kid"].startswith("N")])}</div><div class="t">nutzbare oder zu prüfende Quellen erfasst</div></div></div>
<h2>So findest du ein Bild oder einen Fall</h2><div class="steps">
<div class="step"><b>Übersicht öffnen:</b> Katalog/00_Uebersicht_Bild-und-Fallkatalog.xlsx, Blatt „Diagnose-Register“. Dort nach dem deutschen Begriff filtern (z. B. „Pneumonie“). Jede Zeile nennt Datenbank, Anzahl, Katalogdatei und die Spalte, nach der du dort filterst.</div>
<div class="step"><b>Katalogdatei öffnen:</b> im Ordner Katalog/Bilder bzw. Katalog/Faelle. Blatt „Info“ = Beschreibung, Lizenz, Zitierpflicht, Download-Ort. Das zweite Blatt hat eine Zeile pro Bild oder Fall, mit Filterpfeilen in der Kopfzeile.</div>
<div class="step"><b>Bild öffnen:</b> den Link in der Zeile anklicken (Bildseite, Viewer im Browser oder Direkt-Download) oder das genannte Archiv laden und die Datei unter „Pfad im Datensatz“ öffnen.</div>
<div class="step"><b>Vor der Nutzung:</b> Spalte „Für Klinik Trainer nutzbar“ beachten und die Quelle so nennen, wie es im Blatt „Info“ steht.</div></div>
<div class="note"><b>Wichtig:</b> Die Bilder sind nicht gespeichert, nur beschrieben. Alle Angaben (Befunde, Bildunterschriften, Labels) stammen unverändert aus den Quellen; deutsche Übersetzungen stehen in eigenen Spalten. Viele Quellen sind englisch: Das Blatt „Suchbegriffe DE-EN“ hilft beim Suchen. Keine Rechtsberatung: Lizenz im Zweifel am Original prüfen.</div>
<h2>Was die Lizenz-Spalte bedeutet</h2><table><tr><th>Eintrag</th><th>Bedeutung für Klinik Trainer</th></tr>
<tr><td>{badge("Ja")}</td><td>Nutzbar, auch kommerziell. Quelle nennen (CC BY, ODC-BY) oder freiwillig nennen (CC0, gemeinfrei).</td></tr>
<tr><td>{badge("Ja (Share-Alike)")}</td><td>Nutzbar; bearbeitete Bilder (z. B. mit Pfeilen) wieder unter derselben Lizenz (CC BY-SA) weitergeben.</td></tr>
<tr><td>{badge("Ja, aber nur unverändert (ND)")}</td><td>Nutzbar, aber ohne Pfeile, Markierungen oder Zuschnitt (CC BY-ND).</td></tr>
<tr><td>{badge("Je Datei prüfen")}</td><td>Die Datenbank mischt Lizenzen; die Lizenz steht in jeder Zeile.</td></tr>
<tr><td>{badge("Unklar")}</td><td>Keine eindeutige Lizenz gefunden: erst beim Rechteinhaber klären.</td></tr>
<tr><td>{badge("Nein (nur nicht-kommerziell)")}</td><td>Nicht für Klinik Trainer (NC = non-commercial). Höchstens als Anregung lesen, nichts übernehmen.</td></tr></table>
<h2 class="pb">Alle Datenbanken auf einen Blick</h2><table class="ov"><tr><th>ID</th><th>Datenbank</th><th>Inhalt</th><th>Im Katalog</th><th>Nutzbar</th></tr>''']
for g, ids in GROUPS:
    H.append(f'<tr><td colspan="5" style="background:#f4f7fb;font-weight:700;color:#17324d">{E(g)}</td></tr>')
    for k in ids:
        r = by.get(k)
        if not r: continue
        n = f'<span class="num">{fmt(r["anzahl"])}</span> {E(r["einheit"] or "")}' if r.get('anzahl') else f'<span class="small">{E(r["status"])}</span>'
        H.append(f'<tr><td class="id">{k}</td><td><b>{E(r["name"])}</b></td><td>{E(kat.anfang(r["inhalt"] or "", 150) or "")}</td><td>{n}</td><td>{badge(r["nutzbar"])}</td></tr>')
H.append('</table>')
H.append('<h2 class="pb">Die Datenbanken im Einzelnen</h2><p class="small">Je Datenbank: Hintergrund, Umfang, häufigste Befunde laut Quelle, Lizenz und wie du darin suchst.</p>')
for g, ids in GROUPS:
    H.append(f'<h2>{E(g)}</h2>')
    for k in ids:
        r = by.get(k)
        if not r: continue
        d = info(r)
        was = pick(d, 'Was ist das') or r['inhalt']; umf = pick(d, 'Umfang'); lic = pick(d, 'Lizenz') or r['lizenz']
        such = pick(d, 'So finde'); zit = pick(d, 'Zitieren'); link = pick(d, 'Startseite') or r.get('link')
        top = [e for e in reg.get(k, []) if not str(e[0]).startswith('Freitext')][:8]
        tops = ', '.join(f'{E(str((e[3] if len(e) > 3 and e[3] else e[0])))} ({fmt(e[1])})' for e in top)
        kv = [('Umfang', E(str(umf)) if umf else (f'{fmt(r["anzahl"])} {E(r["einheit"] or "")}' if r.get('anzahl') else '–')),
              ('Im Katalog', f'{fmt(r["anzahl"])} {E(r["einheit"] or "")} · Datei: {E(r["datei"])}' if r.get('datei') else E(r['status'] + (': ' + r['hinweis'] if r.get('hinweis') else ''))),
              ('Häufigste Befunde', tops), ('Lizenz', badge(r['nutzbar']) + ' ' + E(str(lic or ''))), ('So suchen', E(str(such)) if such else ''),
              ('Zitieren', E(str(zit)) if zit else E(str(r.get('pflichten') or ''))), ('Startseite', f'<a href="{E(str(link))}">{E(str(link))}</a>' if link else '')]
        H.append(f'<div class="card{"" if r.get("datei") else " off"}"><h3><span class="id">{k}</span>{E(r["name"])}</h3><p>{E(str(was))}</p><div class="kv">' +
                 ''.join(f'<b>{a}</b><div>{b}</div>' for a, b in kv if b) + '</div></div>')
H.append('<h2 class="pb">Bewusst nicht katalogisiert (nicht kommerziell nutzbar)</h2><table><tr><th>ID</th><th>Datenbank</th><th>Inhalt</th><th>Lizenz</th></tr>')
for r in rows:
    if r['kid'].startswith('N'): H.append(f'<tr><td class="id">{r["kid"]}</td><td><b>{E(r["name"])}</b></td><td>{E(r["inhalt"] or "")}</td><td>{E(r["lizenz"] or "")}</td></tr>')
H.append('</table><h2>Offen und nächste Schritte</h2><table><tr><th>ID</th><th>Datenbank</th><th>Stand und Grund</th></tr>')
for r in rows:
    if r['status'] in ('nur Datenbank-Eintrag', 'Teilstand', 'über MultiCaRe erfasst (bis 2023)'):
        H.append(f'<tr><td class="id">{r["kid"]}</td><td>{E(r["name"])}</td><td><b>{E(r["status"])}</b>{": " + E(r["hinweis"]) if r.get("hinweis") else ""}</td></tr>')
H.append('</table>')
GL = [('CT', 'Computertomografie: Röntgen-Schichtbilder'), ('MRT (MRI)', 'Magnetresonanztomografie: Schichtbilder mit Magnetfeld, ohne Röntgenstrahlen'), ('fMRT', 'funktionelle MRT: zeigt aktive Hirnregionen'),
 ('PET', 'Positronen-Emissions-Tomografie: Stoffwechsel-Bildgebung mit schwach radioaktivem Stoff'), ('OCT', 'optische Kohärenztomografie: Schnittbilder der Netzhaut mit Licht'),
 ('EKG', 'Elektrokardiogramm: elektrische Herzaktivität'), ('EEG', 'Elektroenzephalogramm: Hirnströme'), ('HE-Färbung', 'Hämatoxylin-Eosin: Standardfärbung für Gewebeschnitte'),
 ('Ganzschnittbild (WSI)', 'vollständig eingescannter Gewebeschnitt (whole slide image)'), ('Dermatoskopie', 'Auflichtmikroskopie der Haut mit Lupe und Licht'),
 ('DICOM', 'Standard-Dateiformat für medizinische Bilder (CT, MRT, Röntgen)'), ('NIfTI (.nii.gz)', 'Dateiformat für 3D-Volumen (CT/MRT), z. B. mit 3D Slicer öffnen'),
 ('BIDS', 'Ordnerstandard für Hirn-Datensätze (OpenNeuro)'), ('MeSH', 'Medical Subject Headings: Schlagwortsystem der US-Nationalbibliothek für Medizin'),
 ('PMC', 'PubMed Central: frei zugängliche Volltexte medizinischer Fachartikel'), ('CC BY / BY-SA / BY-ND / BY-NC', 'Creative-Commons-Lizenzen: Namensnennung / Weitergabe unter gleichen Bedingungen / keine Bearbeitung / nicht kommerziell'),
 ('CC0', 'Verzicht auf alle Rechte (wie gemeinfrei)'), ('ODC-BY, ODbL', 'Open-Data-Commons-Lizenzen für Datenbanken: Namensnennung bzw. Teilen unter gleichen Bedingungen'),
 ('TBP', 'total body photography: Fotografie der gesamten Hautoberfläche'), ('SCP-ECG', 'Standard-Codes für EKG-Diagnosen (z. B. AFIB = Vorhofflimmern)'),
 ('AO-Klassifikation', 'internationale Einteilung von Knochenbrüchen'), ('TCIA / IDC', 'The Cancer Imaging Archive / NCI Imaging Data Commons: Archive für Tumor-Bildgebung')]
H.append('<h2>Abkürzungen</h2><table><tr><th>Abkürzung</th><th>Bedeutung</th></tr>' + ''.join(f'<tr><td><b>{E(a)}</b></td><td>{E(b)}</td></tr>' for a, b in GL) + '</table>')
H.append(f'<p class="small">Erzeugt aus den Excel-Katalogen (Skript Katalog/Skripte/b99_pdf.py). Stand {kat.STAND}.</p></body></html>')
hp = os.path.join(K, 'Skripte', 'uebersicht.html'); open(hp, 'w', encoding='utf-8').write(''.join(H))
js = f"""const {{ chromium }} = require('playwright');
(async () => {{ const b = await chromium.launch(); const p = await b.newPage(); await p.goto('file://{hp}');
await p.pdf({{ path: '{os.path.join(K, "Datenbanken-Uebersicht.pdf")}', format: 'A4', printBackground: true, displayHeaderFooter: true,
headerTemplate: '<div></div>', footerTemplate: '<div style="font-size:7pt;color:#888;width:100%;text-align:center;font-family:Inter,sans-serif">Bild- und Fallkatalog Klinik Trainer · Seite <span class=pageNumber></span> von <span class=totalPages></span></div>',
margin: {{ top: '16mm', bottom: '18mm', left: '15mm', right: '15mm' }} }}); await b.close(); }})();"""
jp = os.path.join(kat.DL, 'render_pdf.js'); open(jp, 'w').write(js)
subprocess.run(['node', jp], check=True); print('PDF:', os.path.getsize(os.path.join(K, 'Datenbanken-Uebersicht.pdf')) // 1000, 'KB')
