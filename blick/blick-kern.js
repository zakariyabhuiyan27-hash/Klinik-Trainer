/* Klinik Trainer – Blickdiagnosen · Kern
   Daten laden, Lernstand (im Speicher des Klinik Trainers unter „blick“, mit dessen FSRS-Wiederholungsplaner),
   Auswertung von Freitext und Sicherheit, Antwortoptionen, Bildbetrachter und gemeinsame Bausteine. */
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>');
  const DAY = 864e5;
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const pct = x => Math.round(clamp(x) * 100);
  const shuffle = a => { const r = [...a]; for (let i = r.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [r[i], r[j]] = [r[j], r[i]]; } return r; };
  const now = () => Date.now() + ((window.KT && window.KT.Store && window.KT.Store.data.clock) || 0) * DAY;
  const dayKey = (t = now()) => { const d = new Date(t); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const hashStr = s => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

  const B = window.KTB = { $, $$, esc, fmt, DAY, clamp, pct, shuffle, now, dayKey, hashStr, D: null };

  /* ============ Fachbereiche und Bildtypen ============ */
  // Reihenfolge der Kacheln wie im Konzept: die zehn Hauptfächer, dann weitere
  B.FACH = {
    derma: ['Dermatologie', 'Hautveränderungen, Effloreszenzen, Exantheme, Tumoren'],
    radio: ['Radiologie', 'Röntgen, CT, MRT, PET-CT, Mammographie'],
    kardio: ['Kardiologie', 'EKG, Rhythmusstreifen, Herzgeräusche'],
    auge: ['Augenheilkunde', 'OCT der Netzhaut, Makulaerkrankungen'],
    patho: ['Pathologie', 'Histologie, Tumormorphologie, Lymphknoten'],
    hno: ['HNO', 'Otoskopie, Rhinoskopie, Laryngoskopie'],
    gastro: ['Gastroenterologie', 'Endoskopie, Schleimhautbefunde'],
    ortho: ['Orthopädie & Unfallchirurgie', 'Frakturen, Fehlstellungen, Osteosynthesen'],
    neuro: ['Neurologie', 'Bildgebung, EEG, Schlafmedizin'],
    anaest: ['Anästhesie & Intensivmedizin', 'Beatmungskurven, Monitoring, Blutgase'],
    gyn: ['Gynäkologie & Geburtshilfe', 'Mammographie, Ultraschall in der Schwangerschaft'],
    paed: ['Pädiatrie', 'Kinderröntgen, kindliche Frakturen, Exantheme'],
    infekt: ['Infektiologie', 'Exantheme, Erreger, Überträger'],
    haema: ['Hämatologie', 'Blutausstrich, Blutzellen'],
    pneumo: ['Pneumologie', 'Lunge, Pleura, Schlafapnoe'],
    onko: ['Onkologie', 'Tumoren und Metastasen'],
    chir: ['Chirurgie', 'Akutes Abdomen, chirurgische Befunde'],
    notfall: ['Notfallmedizin', 'Zeitkritische Befunde'],
    uro: ['Urologie', 'Niere, Harnwege, Prostata'],
    nephro: ['Nephrologie', 'Niere'],
    gefaess: ['Gefäßmedizin', 'Aorta und Gefäße'],
    anatomie: ['Anatomie', 'Querschnitte und Normalanatomie'],
    histo: ['Histologie', 'Gewebe und Zellen'],
    physio: ['Physiologie', 'Normale Kurven und Muster']
  };
  B.FACH_MAIN = ['derma', 'radio', 'kardio', 'auge', 'patho', 'hno', 'gastro', 'ortho', 'neuro', 'anaest'];
  B.STUFE = { vorklinik: 'Vorklinik', klinik: '5./6. Semester', vertiefung: '7.–10. Semester' };
  B.DIFF = ['', 'leicht', 'mittel', 'schwer', 'Experte'];
  B.COMP = {
    mo: ['Morphologische Erkennung', 'Befunde im Bild finden und lokalisieren'],
    mu: ['Mustererkennung', 'Bekannte Bilder schnell und richtig zuordnen'],
    be: ['Bildbeschreibung', 'Systematisch und vollständig beschreiben'],
    dd: ['Differenzialdiagnostisches Denken', 'Ähnliches sicher unterscheiden'],
    ke: ['Klinische Einordnung', 'Befund, Anamnese und Diagnostik zusammenführen'],
    si: ['Diagnostische Sicherheit', 'Eigene Sicherheit richtig einschätzen'],
    th: ['Therapieentscheidung', 'Die richtige Behandlung wählen']
  };

  /* ============ Daten laden ============ */
  async function getJSON(url, onBytes) {
    const res = await fetch(url, { cache: 'no-cache' }); if (!res.ok) throw new Error('HTTP ' + res.status + ' ' + url);
    if (!res.body || !res.body.getReader) return res.json();
    const reader = res.body.getReader(), parts = []; let got = 0;
    for (; ;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); got += value.length; onBytes && onBytes(value.length); }
    const buf = new Uint8Array(got); let o = 0; parts.forEach(p => { buf.set(p, o); o += p.length; });
    return JSON.parse(new TextDecoder().decode(buf));
  }
  B.load = () => B._loading || (B._loading = (async () => {
    let bytes = 0; const tick = n => { bytes += n; B.onProgress && B.onProgress(bytes); };
    const [imgs, ents, ex] = await Promise.all([getJSON('blick/bilder.json', tick), getJSON('blick/diagnosen.json', tick), getJSON('blick/extras.json', tick)]);
    const E = Object.fromEntries(ents.map(e => [e.id, e]));
    const byId = Object.fromEntries(imgs.map(i => [i.id, i]));
    imgs.forEach(i => { const e = E[i.e]; i.fa = e ? e.faecher : []; e && (e.imgs = e.imgs || []).push(i.id); });
    const illus = Object.fromEntries((ex.illus || []).map(x => [x.id, x]));
    // Normalisierte Namen aller Diagnosen und DDx für Freitext und Optionen
    const keys = new Map();
    ents.forEach(e => [e.name, ...(e.synonyme || [])].forEach(n => { const k = norm(n); if (k && !keys.has(k)) keys.set(k, e.id); }));
    B.D = { imgs, byId, E, ents, verg: ex.vergleiche || [], reihen: ex.reihen || [], top100: ex.top100 || [], illus, keys, stand: ex.stand };
    return B.D;
  })());

  /* ============ Lernstand ============ */
  const EMPTY = () => ({ v: 1, log: [], items: {}, comp: {}, cal: {}, days: {}, fav: {}, best: {}, tag: {}, ch: {}, osce: [], settings: { format: 'mc', conf: true, hints: true }, week: 60, runs: 0 });
  B.st = () => {
    const S = window.KT && window.KT.Store;
    if (!S) return B._tmp || (B._tmp = EMPTY());
    const d = S.data;
    if (!d.blick || d.blick.v !== 1) d.blick = Object.assign(EMPTY(), d.blick || {});
    const b = d.blick; const e = EMPTY();
    Object.keys(e).forEach(k => { if (b[k] === undefined) b[k] = e[k]; });
    b.settings = Object.assign(e.settings, b.settings);
    return b;
  };
  B.save = () => { const S = window.KT && window.KT.Store; if (S) S.save(); };
  const FSRS = () => window.KT && window.KT.FSRS;

  // Ein Ergebnis festhalten: Bildstatistik, Wiederholung, Kompetenzen, Kalibrierung, Lerntage
  // r = { id, mode, s (0..1), c (Sicherheit 0.33/0.66/0.9 oder null), ms, h (Hinweise), comp: { mu: 1, dd: 0.5 … }, a (Antworttext), srs (false = nicht einplanen) }
  B.record = r => {
    const st = B.st(), t = now();
    const s = clamp(r.s);
    st.log.push({ t, i: r.id, m: r.mode, s: Math.round(s * 100) / 100, c: r.c ?? null, ms: r.ms || 0, h: r.h || 0, a: r.a ? String(r.a).slice(0, 80) : undefined });
    if (st.log.length > 2500) st.log.splice(0, st.log.length - 2500);
    if (r.id && B.D && B.D.byId[r.id]) {
      const it = st.items[r.id] || (st.items[r.id] = { n: 0, sum: 0, last: 0, ls: 0, w: 0, dg: 0 });
      it.n++; it.sum += s; it.last = t; it.ls = s;
      const wrong = s < 0.6;
      if (wrong) { it.w++; if (r.c >= 0.9) it.dg = (it.dg || 0) + 1; }
      const F = FSRS();
      if (F && r.srs !== false) {
        if (wrong) { it.sr = F.next(it.sr || {}, 1, t); it.err = true; it.streak = 0; }
        else if (it.sr) {
          const gr = s >= 0.95 && r.c >= 0.9 ? 4 : s >= 0.8 ? 3 : 2;
          it.sr = F.next(it.sr, gr, t); it.streak = (it.streak || 0) + 1;
          // „gelernt“: zweimal in Folge richtig und nächste Fälligkeit mindestens eine Woche entfernt
          if (it.streak >= 2 && it.sr.due - t >= 7 * DAY) it.err = false;
        }
      }
    }
    Object.entries(r.comp || {}).forEach(([k, v]) => { const c = st.comp[k] || (st.comp[k] = { n: 0, sum: 0 }); c.n++; c.sum += clamp(v); });
    if (r.c) { const k = String(r.c); const c = st.cal[k] || (st.cal[k] = { n: 0, ok: 0 }); c.n++; c.ok += s >= 0.6 ? 1 : 0; }
    const dk = dayKey(t); st.days[dk] = (st.days[dk] || 0) + 1;
    const d = window.KT && window.KT.Store && window.KT.Store.data; if (d && d.activity) d.activity[dk] = (d.activity[dk] || 0) + 1;
    B.save();
  };
  B.isFav = id => !!B.st().fav[id];
  B.toggleFav = id => { const st = B.st(); if (st.fav[id]) delete st.fav[id]; else st.fav[id] = now(); B.save(); return !!st.fav[id]; };
  B.itemState = id => { const it = B.st().items[id]; if (!it) return 'neu'; return it.err ? 'fehler' : it.ls >= 0.6 ? 'richtig' : 'fehler'; };
  B.dueList = () => { const st = B.st(), t = now(); return Object.entries(st.items).filter(([id, it]) => it.sr && it.err && it.sr.due <= t && B.D.byId[id]).map(([id]) => id); };
  B.errList = () => Object.entries(B.st().items).filter(([id, it]) => it.err && B.D.byId[id]).sort((a, b) => b[1].last - a[1].last).map(([id]) => id);
  B.dangerList = () => Object.entries(B.st().items).filter(([id, it]) => it.dg && it.err && B.D.byId[id]).map(([id]) => id);
  B.streak = () => {
    const days = B.st().days; let n = 0, t = now();
    if (!days[dayKey(t)]) t -= DAY;
    while (days[dayKey(t)]) { n++; t -= DAY; }
    return n;
  };
  B.weekCount = () => {
    const days = B.st().days, d = new Date(now()); const wd = (d.getDay() + 6) % 7; let n = 0;
    for (let i = 0; i <= wd; i++) n += days[dayKey(now() - i * DAY)] || 0;
    return n;
  };
  // Erkennungsquote je Fach (über alle Fächer, in denen eine Diagnose vorkommt) aus den Bildstatistiken
  B.fachStats = () => {
    const st = B.st(), out = {};
    Object.entries(st.items).forEach(([id, it]) => {
      const img = B.D.byId[id]; if (!img) return;
      (img.fa || []).forEach(f => { const o = out[f] || (out[f] = { n: 0, sum: 0, imgs: 0 }); o.n += it.n; o.sum += it.sum; o.imgs++; });
    });
    return out;
  };
  B.entStats = () => {
    const st = B.st(), out = {};
    Object.entries(st.items).forEach(([id, it]) => { const img = B.D.byId[id]; if (!img) return; const o = out[img.e] || (out[img.e] = { n: 0, sum: 0, imgs: 0 }); o.n += it.n; o.sum += it.sum; o.imgs++; });
    return out;
  };
  // Diagnostische Sicherheit als Kompetenz: Anteil erreichter Sicherheitspunkte (−6 … +3 je Antwort) auf 0–1 abgebildet
  B.siScore = () => {
    const cal = B.st().cal; let pts = 0, n = 0;
    [['0.33', 1, 0], ['0.66', 2, -2], ['0.9', 3, -6]].forEach(([k, plus, minus]) => { const c = cal[k]; if (!c) return; pts += c.ok * plus + (c.n - c.ok) * minus; n += c.n; });
    return n ? { n, v: clamp((pts / n + 2) / 5) } : { n: 0, v: 0 };
  };
  B.cbmPts = (ok, c) => c == null ? null : ok ? (c >= 0.9 ? 3 : c >= 0.66 ? 2 : 1) : (c >= 0.9 ? -6 : c >= 0.66 ? -2 : 0);
  B.calibLabel = (ok, c) => {
    if (c == null) return null;
    if (ok && c >= 0.9) return ['good', 'Sicher gewusst'];
    if (ok && c < 0.66) return ['mid', 'Richtig, aber unsicher: Wissen festigen'];
    if (ok) return ['good', 'Gut erkannt'];
    if (c >= 0.9) return ['bad', 'Gefährliche Wissenslücke: sicher und falsch'];
    if (c >= 0.66) return ['bad', 'Falsch trotz Sicherheit: genau anschauen'];
    return ['mid', 'Erkannte Lücke: gut, dass du unsicher warst'];
  };

  /* ============ Text und Freitext ============ */
  function norm(s) {
    return String(s ?? '').toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\([^)]*\)/g, ' ').replace(/[^a-z0-9]+/g, ' ').trim();
  }
  B.norm = norm;
  const FILL = new Set(['der', 'die', 'das', 'ein', 'eine', 'einer', 'eines', 'mit', 'bei', 'und', 'am', 'an', 'im', 'in', 'von', 'vom', 'zum', 'zur', 'des', 'den', 'dem', 'links', 'rechts', 'beidseits', 'bds', 'li', 're', 'v', 'a', 'z', 'b', 'bild', 'typ', 'm', 'morbus']);
  const toks = s => norm(s).split(' ').filter(w => w && !FILL.has(w));
  function lev(a, b) {
    if (a === b) return 0; const m = a.length, n = b.length; if (!m || !n) return m || n;
    let p = Array.from({ length: n + 1 }, (_, j) => j);
    for (let i = 1; i <= m; i++) { const c = [i]; for (let j = 1; j <= n; j++) c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); p = c; }
    return p[n];
  }
  const sim = (a, b) => { const x = toks(a).join(' '), y = toks(b).join(' '); if (!x || !y) return 0; return 1 - lev(x, y) / Math.max(x.length, y.length); };
  const NEG = /\b(kein|keine|keiner|ohne|nicht|ausschluss)\b/;
  function hit(ans, name) {
    const a = toks(ans), n = toks(name); if (!a.length || !n.length) return 0;
    const as = a.join(' '), ns = n.join(' ');
    if (as === ns) return 1;
    if (sim(as, ns) >= 0.84) return 0.95;
    // Antwort enthält den Namen als ganze Wörter (z. B. „Pneumothorax rechts apikal“), ohne Verneinung
    if (!NEG.test(norm(ans)) && ns.length >= 5 && (' ' + as + ' ').includes(' ' + ns + ' ')) return 0.9;
    // Tippfehler je Wort: alle Wörter des Namens finden ein ähnliches Wort in der Antwort
    if (n.length > 1 && n.every(w => a.some(x => x === w || (w.length > 4 && 1 - lev(x, w) / Math.max(x.length, w.length) >= 0.8)))) return 0.85;
    return 0;
  }
  // Freitext bewerten: 1 richtig, 0.5 teilweise, 0 falsch; null = unbekannt (KI oder Selbsteinschätzung nötig)
  B.match = (ans, e) => {
    if (!norm(ans)) return { s: 0, via: 'leer' };
    for (const n of [e.name, ...(e.synonyme || [])]) if (hit(ans, n)) return { s: 1, via: 'name' };
    for (const n of (e.teilrichtig || [])) if (hit(ans, n)) return { s: 0.5, via: 'teil' };
    // Andere bekannte Diagnose oder DDx genannt → falsch, mit Erklärung
    const dd = (e.ddx || []).find(d => hit(ans, d.name) || (d.id && B.D.E[d.id] && [B.D.E[d.id].name, ...(B.D.E[d.id].synonyme || [])].some(n => hit(ans, n))));
    if (dd) return { s: 0, via: 'ddx', ddx: dd };
    let best = null, bs = 0;
    for (const o of B.D.ents) { if (o.id === e.id) continue; for (const n of [o.name, ...(o.synonyme || [])]) { const h = hit(ans, n); if (h > bs) { bs = h; best = o; } } }
    if (best && bs >= 0.9) return { s: 0, via: 'other', other: best.id };
    return { s: null, via: 'unklar' };
  };
  // KI-Urteil für unklare Freitexte (nur wenn die Artefakt-Fähigkeit „sample“ verfügbar ist)
  B.ai = () => B._ai || (B._ai = (async () => { try { return window.claude && window.claude.use ? await window.claude.use('sample') : null; } catch (e) { return null; } })());
  B.aiJSON = async (prompt, tier = 'quick') => {
    const s = await B.ai(); if (!s) throw new Error('keine KI');
    if (s.json) return s.json(prompt, { modelTier: tier });
    const r = await s(prompt, { modelTier: tier }); const t = String(r.text || '');
    return JSON.parse(t.slice(t.indexOf('{'), t.lastIndexOf('}') + 1));
  };
  B.aiJudge = async (ans, e) => {
    const p = `Du bewertest eine Freitextantwort in einem Medizin-Quiz für Studierende (Bild-Blickdiagnose).\nRichtige Diagnose: ${e.name}${(e.synonyme || []).length ? ' (Synonyme: ' + e.synonyme.join(', ') + ')' : ''}.\nAntwort der Person: "${String(ans).slice(0, 200)}"\nIst die Antwort fachlich gleichwertig richtig, teilweise richtig (zu unspezifisch oder knapp daneben) oder falsch? Antworte nur als JSON: {"urteil":"richtig"|"teilweise"|"falsch","begruendung":"ein kurzer Satz auf Deutsch"}`;
    const j = await B.aiJSON(p);
    const s = j.urteil === 'richtig' ? 1 : j.urteil === 'teilweise' ? 0.5 : 0;
    return { s, why: String(j.begruendung || '') };
  };

  /* ============ Bilder und Diagnosen ============ */
  /* Bilddateien: einzeln (blick/b/NNNN.webp) oder gebündelt (blick/p/NNN.bin, aneinandergehängte WebP-Dateien).
     Eine Artifact-Version darf höchstens 512 Dateien enthalten; Pakete werden per Blob-URL zerlegt. */
  const packCache = new Map(), urlCache = new Map();
  const pack = n => { if (!packCache.has(n)) packCache.set(n, fetch(`blick/p/${String(n).padStart(3, '0')}.bin`).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); })); return packCache.get(n); };
  B.blobUrl = ref => { const k = ref.join(':'); if (!urlCache.has(k)) urlCache.set(k, pack(ref[0]).then(buf => URL.createObjectURL(new Blob([buf.slice(ref[1], ref[1] + ref[2])], { type: 'image/webp' })))); return urlCache.get(k); };
  B.src = img => img.f ? `blick/b/${img.f}.webp` : '';
  B.ia = img => img.f ? `src="blick/b/${img.f}.webp"` : `data-bx="${esc(img.id)}"`;
  B.hasMark = img => !!(img.mark || img.mpk);
  B.iaMark = img => img.mpk ? `data-bxm="${esc(img.id)}"` : img.mark ? `src="blick/b/${img.mark}.webp"` : '';
  B.bytes = async img => img.f ? (await fetch(`blick/b/${img.f}.webp`)).arrayBuffer() : (await pack(img.pk[0])).slice(img.pk[1], img.pk[1] + img.pk[2]);
  // Gebündelte Bilder erst laden, wenn sie in die Nähe des sichtbaren Bereichs kommen
  const fill = el => {
    const id = el.dataset.bx || el.dataset.bxm, img = B.D && B.D.byId[id]; if (!img) return;
    const ref = el.dataset.bx ? img.pk : img.mpk; if (!ref) return;
    B.blobUrl(ref).then(u => { el.src = u; }).catch(() => { el.alt = 'Bild konnte nicht geladen werden'; });
  };
  const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(en => { if (en.isIntersecting) { io.unobserve(en.target); fill(en.target); } }), { rootMargin: '400px' }) : null;
  const scan = root => {
    if (!root || !root.querySelectorAll) return;
    const L = root.matches && root.matches('img[data-bx],img[data-bxm]') ? [root] : [];
    root.querySelectorAll('img[data-bx],img[data-bxm]').forEach(e => L.push(e));
    L.forEach(e => { if (!e.getAttribute('src')) { if (io) io.observe(e); else fill(e); } });
  };
  new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(scan))).observe(document.documentElement, { childList: true, subtree: true });
  B.ent = img => B.D.E[img.e];
  B.frage = img => img.fr || 'Was ist die Diagnose?';
  // Bildtyp für die Frage: bei Anatomie-Aufgaben ohne Region (sonst verrät „Kryoschnitt-Becken“ die Antwort)
  B.modTag = img => { const e = B.D.E[img.e]; return e && (e.art === 'anatomie' || e.art === 'befundmuster' && /Sono|Ultraschall/.test(img.bt)) ? img.bt : img.ml; };
  B.pt = img => String(img.pt || '').replace(/\s*\(.*$/, '').trim();
  B.imgsOf = eid => (B.D.E[eid] && B.D.E[eid].imgs || []).map(id => B.D.byId[id]);
  // Bildauswahl nach Filter: cfg = { faecher, fach, d:[], stufe:[], gruppe, bt, ents:[], only:'neu'|'fehler'|'fav'|'faellig', ids:[] }
  B.pool = (cfg = {}) => {
    const st = B.st(); let L = B.D.imgs;
    if (cfg.ids) { const s = new Set(cfg.ids); L = L.filter(i => s.has(i.id)); }
    if (cfg.fach) L = L.filter(i => (i.fa || []).includes(cfg.fach));
    if (cfg.faecher && cfg.faecher.length) L = L.filter(i => (i.fa || []).some(f => cfg.faecher.includes(f)));
    if (cfg.d && cfg.d.length) L = L.filter(i => cfg.d.includes(i.d));
    if (cfg.stufe && cfg.stufe.length) L = L.filter(i => cfg.stufe.includes(B.D.E[i.e].stufe));
    if (cfg.gruppe) L = L.filter(i => B.D.E[i.e].gruppe === cfg.gruppe);
    if (cfg.bt) L = L.filter(i => i.bt === cfg.bt);
    if (cfg.ents && cfg.ents.length) { const s = new Set(cfg.ents); L = L.filter(i => s.has(i.e)); }
    if (cfg.art) L = L.filter(i => cfg.art.includes(B.D.E[i.e].art));
    if (cfg.only === 'neu') L = L.filter(i => !st.items[i.id]);
    if (cfg.only === 'fehler') L = L.filter(i => st.items[i.id] && st.items[i.id].err);
    if (cfg.only === 'fav') L = L.filter(i => st.fav[i.id]);
    if (cfg.only === 'faellig') { const due = new Set(B.dueList()); L = L.filter(i => due.has(i.id)); }
    return L;
  };
  // n Bilder mit möglichst vielen verschiedenen Diagnosen; ungesehene und schwache Bilder zuerst
  B.pick = (L, n) => {
    const st = B.st();
    const w = i => { const it = st.items[i.id]; return (it ? (it.err ? 2 : it.ls >= 0.6 ? 0 : 1) : 3) + Math.random() * 1.5; };
    const byE = {}; shuffle(L).sort((a, b) => w(b) - w(a)).forEach(i => (byE[i.e] = byE[i.e] || []).push(i));
    const groups = shuffle(Object.values(byE)); const out = [];
    while (out.length < n && groups.some(g => g.length)) for (const g of groups) { if (g.length && out.length < n) out.push(g.shift()); }
    // Keine gleiche Diagnose direkt hintereinander, wenn es sich vermeiden lässt
    for (let i = 1; i < out.length; i++) if (out[i].e === out[i - 1].e) { const j = out.findIndex((x, k) => k > i && x.e !== out[i - 1].e && (!out[i + 1] || x.e !== out[i + 1].e)); if (j > 0) [out[i], out[j]] = [out[j], out[i]]; }
    return out;
  };

  /* ============ Antwortoptionen ============ */
  // Liefert n Optionen: richtige Diagnose + Ablenker aus den Differenzialdiagnosen (mit Abgrenzung), derselben Gruppe und demselben Fach
  B.options = (img, n = 4) => {
    const e = B.ent(img), E = B.D.E;
    const bad = new Set([e.name, ...(e.synonyme || [])].map(norm));
    (img.nb || []).forEach(x => bad.add(norm(x)));
    const out = [{ label: e.name, ent: e.id, ok: true }]; const seen = new Set([norm(e.name)]);
    const add = o => { const k = norm(o.label); if (!k || seen.has(k) || bad.has(k) || out.length >= n) return; seen.add(k); out.push(o); };
    const ddx = shuffle(e.ddx || []).map(d => d.id && E[d.id] ? { label: E[d.id].name, ent: d.id, why: d.abgrenzung } : { label: d.name, why: d.abgrenzung });
    const same = shuffle(B.D.ents.filter(o => o.id !== e.id && o.gruppe === e.gruppe && o.fach === e.fach));
    const sameT = shuffle(B.D.ents.filter(o => o.id !== e.id && o.fach === e.fach && o.imgs && o.imgs.some(id => B.D.byId[id].bt === img.bt)));
    const sameF = shuffle(B.D.ents.filter(o => o.id !== e.id && (o.faecher || []).includes(e.fach)));
    const nd = img.d <= 1 ? 1 : img.d === 2 ? 2 : n - 1;
    ddx.slice(0, nd).forEach(add);
    [...same, ...sameT].forEach(o => add({ label: o.name, ent: o.id }));
    ddx.forEach(add);
    [...sameF, ...shuffle(B.D.ents)].forEach(o => { if (o.id !== e.id) add({ label: o.name, ent: o.id }); });
    return shuffle(out);
  };
  // Warum eine gewählte (falsche) Antwort nicht passt
  B.whyWrong = (img, o) => {
    const e = B.ent(img); if (!o || o.ok) return '';
    if (o.why) return o.why;
    const dd = (e.ddx || []).find(d => (d.id && d.id === o.ent) || norm(d.name) === norm(o.label));
    if (dd) return dd.abgrenzung;
    const oe = o.ent && B.D.E[o.ent];
    if (oe) {
      const back = (oe.ddx || []).find(d => d.id === e.id || norm(d.name) === norm(e.name));
      return `${oe.name} sieht typischerweise so aus: ${oe.kurzbild}${back ? ' Abgrenzung: ' + back.abgrenzung : ''}`;
    }
    return '';
  };

  /* ============ Bausteine ============ */
  B.CBM_INFO = 'Sicherheitspunkte belohnen ehrliche Selbsteinschätzung. Richtig: geraten +1, eher sicher +2, sicher +3. Falsch: geraten 0, eher sicher −2, sicher −6. Wer sich sicher ist und falschliegt, hat eine gefährliche Wissenslücke. Ehrliches „geraten“ kostet nichts.';
  B.confHTML = (id = 'bx-conf') => `<div class="bx-conf" role="radiogroup" aria-labelledby="${id}-l" id="${id}"><span id="${id}-l">Wie sicher bist du?</span>${[['0.33', 'Geraten', '≈ 33 %'], ['0.66', 'Eher sicher', '≈ 66 %'], ['0.9', 'Sicher', '≥ 90 %']].map(([v, l, p], k) => `<button type="button" role="radio" aria-checked="false" data-c="${v}" title="${p} · Taste ${'QWE'[k]}">${l}</button>`).join('')}<button type="button" class="info" aria-expanded="false" aria-controls="${id}-i" aria-label="Was sind Sicherheitspunkte?">i</button></div><p class="cbminfo" id="${id}-i" hidden>${B.CBM_INFO}</p>`;
  B.bindConf = (root, onChange) => {
    const bs = $$('[data-c]', root);
    const set = b => { bs.forEach(x => x.setAttribute('aria-checked', String(x === b))); onChange && onChange(+b.dataset.c); };
    bs.forEach(b => b.onclick = () => set(b));
    return { get: () => { const b = bs.find(x => x.getAttribute('aria-checked') === 'true'); return b ? +b.dataset.c : null; }, key: k => { const i = 'qwe'.indexOf(k.toLowerCase()); if (i >= 0 && bs[i]) { set(bs[i]); return true; } return false; }, disable: () => bs.forEach(b => b.disabled = true) };
  };
  B.mcHTML = opts => `<div class="bx-mc" role="group" aria-label="Antwortmöglichkeiten">${opts.map((o, i) => `<button type="button" class="bx-opt" data-i="${i}" aria-pressed="false"><kbd aria-hidden="true">${i + 1}</kbd><span>${esc(o.label)}</span><em aria-hidden="true"></em></button>`).join('')}</div>`;
  B.markMC = (root, opts, picked) => {
    $$('.bx-opt', root).forEach((b, i) => {
      b.disabled = true; const o = opts[i];
      if (o.ok) { b.classList.add('ok'); b.querySelector('em').textContent = '✓'; }
      else if (i === picked) { b.classList.add('no'); b.querySelector('em').textContent = '✗'; }
    });
  };
  // Hinweise schrittweise aufdecken; jeder Hinweis senkt die erreichbare Punktzahl um 15 %
  B.hintsHTML = img => (img.hw || []).length ? `<div class="bx-hints"><button type="button" class="btn ghost bx-hintbtn">Hinweis anfordern <small>(1 von ${img.hw.length})</small></button><ol class="bx-hintlist"></ol></div>` : '';
  B.bindHints = (root, img, onUse) => {
    const btn = $('.bx-hintbtn', root), list = $('.bx-hintlist', root); if (!btn) return { n: () => 0 };
    let n = 0;
    const use = () => { if (n >= img.hw.length) return; list.insertAdjacentHTML('beforeend', `<li>${esc(img.hw[n])}</li>`); n++; btn.innerHTML = n >= img.hw.length ? 'Alle Hinweise genutzt' : `Weiterer Hinweis <small>(${n + 1} von ${img.hw.length})</small>`; btn.disabled = n >= img.hw.length; onUse && onUse(n); };
    btn.onclick = use;
    return { n: () => n, use, disable: () => { btn.disabled = true; } };
  };
  B.hintFactor = n => clamp(1 - 0.15 * n, 0.4, 1);
  B.toast = msg => { const t = document.getElementById('toast'); if (!t) return; t.textContent = msg; t.hidden = false; clearTimeout(B.toast.t); B.toast.t = setTimeout(() => t.hidden = true, 2600); };
  B.announce = msg => { const l = document.getElementById('srlive'); if (!l) return; l.textContent = ''; setTimeout(() => { l.textContent = msg; }, 60); };
  // Tastenkürzel der aktiven Aufgabe (eine Funktion zur Zeit; Eingabefelder bleiben frei)
  B.keys = null;
  document.addEventListener('keydown', e => {
    if (!B.keys || !location.hash.startsWith('#blick')) return;
    if (document.querySelector('dialog[open]')) return;
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    if (/INPUT|TEXTAREA|SELECT/.test(tag) && e.key !== 'Escape') return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (B.keys(e) === true) e.preventDefault();
  });
  // Dialog für Erklärungen, Einstellungen und Bildnachweise
  B.dialog = (title, html, cls = '') => {
    let d = document.getElementById('bx-dlg');
    if (!d) {
      d = document.createElement('dialog'); d.id = 'bx-dlg'; d.setAttribute('aria-labelledby', 'bx-dlg-t');
      d.innerHTML = '<div class="bx-dhead"><h3 id="bx-dlg-t"></h3><button type="button" class="btn ghost" id="bx-dlg-x">Schließen</button></div><div class="bx-dbody" id="bx-dlg-b"></div>';
      document.body.appendChild(d); $('#bx-dlg-x', d).onclick = () => d.close();
      d.addEventListener('click', e => { if (e.target === d) d.close(); });
    }
    d.className = cls; $('#bx-dlg-t', d).textContent = title; $('#bx-dlg-b', d).innerHTML = html;
    if (!d.open) d.showModal ? d.showModal() : d.setAttribute('open', '');
    $('#bx-dlg-b', d).scrollTop = 0;
    return $('#bx-dlg-b', d);
  };

  /* ============ Bildbetrachter ============ */
  // Zoom (Rad mit Strg oder bei vergrößertem Bild, Zwei-Finger-Geste, Doppelklick, Tasten + − 0), Verschieben, Fensterung,
  // Invertieren, Vollbild, Markierung der Lösung, eigene Markierung (Pin) und schrittweises Aufdecken (Pixel).
  B.viewer = (host, img, o = {}) => {
    const corner = o.corner !== false;
    const gray = /Röntgen|CT|MRT|Mammographie|Ultraschall|PET/.test(img.bt);
    host.innerHTML = `<figure class="bv${o.cls ? ' ' + o.cls : ''}" style="--ar:${img.w}/${img.h}">
      <div class="bv-st" tabindex="0" role="img" aria-label="${esc(o.label || 'Befundbild')}. Zoom mit Plus und Minus, verschieben mit den Pfeiltasten.">
        <div class="bv-ly"><img class="bv-im" ${B.ia(img)} alt="" draggable="false" decoding="async">${B.hasMark(img) ? `<img class="bv-mk" ${B.iaMark(img)} alt="" draggable="false" hidden>` : ''}<div class="bv-bx" hidden></div><div class="bv-pins"></div></div>
        <canvas class="bv-px" hidden></canvas>
        ${corner ? `<span class="bv-c tl">${esc(B.modTag(img))}</span><span class="bv-c tr">${esc(o.tag || '')}</span><span class="bv-c br bv-zoom">100 %</span>` : ''}
        <div class="bv-load" aria-hidden="true"></div>
      </div>
      ${o.tools === false ? '' : `<div class="bv-tools" role="toolbar" aria-label="Bildwerkzeuge">
        <button type="button" data-a="out" aria-label="Verkleinern" title="Verkleinern (−)">−</button><button type="button" data-a="in" aria-label="Vergrößern" title="Vergrößern (+)">+</button><button type="button" data-a="fit" title="Einpassen (0)">Einpassen</button>
        ${gray ? '<button type="button" data-a="win" aria-expanded="false" title="Helligkeit und Kontrast">Fensterung</button><button type="button" data-a="inv" aria-pressed="false" title="Graustufen umkehren">Invertieren</button>' : '<button type="button" data-a="win" aria-expanded="false" title="Helligkeit und Kontrast">Helligkeit</button>'}
        <button type="button" data-a="full" aria-pressed="false" title="Vollbild (F)">Vollbild</button>
        ${B.hasMark(img) || img.box ? `<button type="button" data-a="mark" aria-pressed="false" hidden>Befund markieren</button>` : ''}
      </div>
      <div class="bv-win" hidden><label>Helligkeit <input type="range" min="40" max="200" value="100" data-w="b"></label><label>Kontrast <input type="range" min="40" max="260" value="100" data-w="c"></label><button type="button" class="link" data-a="wreset">Zurücksetzen</button></div>`}
    </figure>`;
    const fig = $('.bv', host), st = $('.bv-st', fig), ly = $('.bv-ly', fig), im = $('.bv-im', fig), mk = $('.bv-mk', fig), bx = $('.bv-bx', fig), pins = $('.bv-pins', fig), px = $('.bv-px', fig), zl = $('.bv-zoom', fig);
    let s = 1, tx = 0, ty = 0, fit = { x: 0, y: 0, w: 1, h: 1 }, filt = { b: 100, c: 100, inv: false }, pinMode = !!o.pin, pin = null, reveal = null;
    const apply = () => {
      ly.style.left = fit.x + 'px'; ly.style.top = fit.y + 'px'; ly.style.width = fit.w + 'px'; ly.style.height = fit.h + 'px';
      ly.style.transform = `translate(${tx}px,${ty}px) scale(${s})`;
      if (zl) zl.textContent = Math.round(s * 100) + ' %';
      st.classList.toggle('zoomed', s > 1.01);
    };
    const measure = () => {
      const W = st.clientWidth, H = st.clientHeight; if (!W || !H) return;
      const r = Math.min(W / img.w, H / img.h); const w = img.w * r, h = img.h * r;
      fit = { x: (W - w) / 2, y: (H - h) / 2, w, h }; clampT(); apply(); if (reveal) drawReveal();
    };
    const clampT = () => {
      const W = st.clientWidth, H = st.clientHeight, ws = fit.w * s, hs = fit.h * s;
      tx = ws <= W ? (W - ws) / 2 - fit.x : Math.min(-fit.x, Math.max(W - ws - fit.x, tx));
      ty = hs <= H ? (H - hs) / 2 - fit.y : Math.min(-fit.y, Math.max(H - hs - fit.y, ty));
    };
    const zoomAt = (ns, px0, py0) => {
      if (reveal) return;
      ns = clamp(ns, 1, 8); const u = (px0 - fit.x - tx) / s, v = (py0 - fit.y - ty) / s;
      tx = px0 - fit.x - ns * u; ty = py0 - fit.y - ns * v; s = ns; clampT(); apply();
    };
    const center = () => [st.clientWidth / 2, st.clientHeight / 2];
    const ro = new ResizeObserver(measure); ro.observe(st);
    im.addEventListener('load', () => { st.classList.add('ready'); measure(); });
    if (im.complete && im.naturalWidth) st.classList.add('ready');
    // Zeiger: Verschieben, Zwei-Finger-Zoom, Tippen (Pin), Doppeltippen (Zoom)
    const ptr = new Map(); let pinch = null, drag = null, lastTap = 0;
    st.addEventListener('pointerdown', e => {
      if (e.button > 0) return;
      st.setPointerCapture(e.pointerId); ptr.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, t: Date.now() });
      if (ptr.size === 2) { const [a, b] = [...ptr.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), s }; drag = null; }
      else if (ptr.size === 1) drag = { x: e.clientX, y: e.clientY, tx, ty };
    });
    st.addEventListener('pointermove', e => {
      const p = ptr.get(e.pointerId); if (!p) return; p.x = e.clientX; p.y = e.clientY;
      if (pinch && ptr.size >= 2) { const [a, b] = [...ptr.values()]; const r = st.getBoundingClientRect(); const d = Math.hypot(a.x - b.x, a.y - b.y); zoomAt(pinch.s * d / pinch.d, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top); }
      else if (drag && s > 1.01) { tx = drag.tx + (e.clientX - drag.x); ty = drag.ty + (e.clientY - drag.y); clampT(); apply(); }
    });
    const up = e => {
      const p = ptr.get(e.pointerId); ptr.delete(e.pointerId); if (ptr.size < 2) pinch = null; if (!ptr.size) drag = null;
      if (!p || e.type === 'pointercancel') return;
      const moved = Math.hypot(e.clientX - p.x0, e.clientY - p.y0), dt = Date.now() - p.t;
      if (moved > 8 || dt > 500) return;
      const r = st.getBoundingClientRect(), X = e.clientX - r.left, Y = e.clientY - r.top;
      if (pinMode) { setPinAt(X, Y); return; }
      if (Date.now() - lastTap < 320) { zoomAt(s > 1.5 ? 1 : 2.5, X, Y); lastTap = 0; } else lastTap = Date.now();
    };
    st.addEventListener('pointerup', up); st.addEventListener('pointercancel', up);
    st.addEventListener('wheel', e => { if (reveal || (!e.ctrlKey && s <= 1.01)) return; e.preventDefault(); const r = st.getBoundingClientRect(); zoomAt(s * Math.exp(-e.deltaY * 0.0022), e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    st.addEventListener('keydown', e => {
      const k = e.key; let used = true;
      if (k === '+' || k === '=') zoomAt(s * 1.3, ...center()); else if (k === '-') zoomAt(s / 1.3, ...center()); else if (k === '0') zoomAt(1, ...center());
      else if (k.startsWith('Arrow') && s > 1.01) { tx += k === 'ArrowLeft' ? 40 : k === 'ArrowRight' ? -40 : 0; ty += k === 'ArrowUp' ? 40 : k === 'ArrowDown' ? -40 : 0; clampT(); apply(); }
      else if ((k === 'Enter' || k === ' ') && pinMode) { setPinAt(...center()); }
      else used = false;
      if (used) { e.preventDefault(); e.stopPropagation(); }
    });
    // Eigene Markierung (Befund lokalisieren)
    function setPinAt(X, Y) {
      const u = (X - fit.x - tx) / (fit.w * s), v = (Y - fit.y - ty) / (fit.h * s);
      if (u < 0 || u > 1 || v < 0 || v > 1) return;
      pin = { x: u, y: v }; pins.innerHTML = `<i class="bv-pin" style="left:${u * 100}%;top:${v * 100}%"></i>`;
      o.onPin && o.onPin(pin);
    }
    // Werkzeuge
    const filter = () => { const f = `brightness(${filt.b}%) contrast(${filt.c}%)${filt.inv ? ' invert(1)' : ''}`; im.style.filter = f; if (mk) mk.style.filter = f; };
    $$('[data-a]', fig).forEach(b => b.onclick = () => {
      const a = b.dataset.a;
      if (a === 'in') zoomAt(s * 1.4, ...center());
      if (a === 'out') zoomAt(s / 1.4, ...center());
      if (a === 'fit') { s = 1; tx = ty = 0; clampT(); apply(); }
      if (a === 'win') { const w = $('.bv-win', fig); w.hidden = !w.hidden; b.setAttribute('aria-expanded', String(!w.hidden)); }
      if (a === 'inv') { filt.inv = !filt.inv; b.setAttribute('aria-pressed', String(filt.inv)); filter(); }
      if (a === 'wreset') { filt.b = filt.c = 100; $$('[data-w]', fig).forEach(i => i.value = 100); filter(); }
      if (a === 'full') { const on = fig.classList.toggle('full'); b.setAttribute('aria-pressed', String(on)); b.textContent = on ? 'Vollbild aus' : 'Vollbild'; document.body.classList.toggle('bv-noscroll', on); setTimeout(measure, 30); }
      if (a === 'mark') api.showMark(b.getAttribute('aria-pressed') !== 'true');
    });
    $$('[data-w]', fig).forEach(i => i.oninput = () => { filt[i.dataset.w] = +i.value; filter(); });
    fig.addEventListener('keydown', e => { if (e.key === 'Escape' && fig.classList.contains('full')) { e.stopPropagation(); $('[data-a=full]', fig).click(); } });
    // Schrittweises Aufdecken: Pixelgröße je Stufe (Anteil der Bildbreite)
    const STEPS = [0.11, 0.06, 0.03, 0.014, 0];
    function drawReveal() {
      const f = STEPS[Math.min(reveal.step, STEPS.length - 1)];
      if (!f) { px.hidden = true; return; }
      if (!im.complete || !im.naturalWidth) { im.addEventListener('load', drawReveal, { once: true }); return; }
      const cw = Math.max(4, Math.round(1 / f)), ch = Math.max(4, Math.round(cw * img.h / img.w));
      px.width = cw; px.height = ch; const g = px.getContext('2d'); g.imageSmoothingEnabled = true; g.drawImage(im, 0, 0, cw, ch);
      Object.assign(px.style, { left: fit.x + 'px', top: fit.y + 'px', width: fit.w + 'px', height: fit.h + 'px' });
      px.hidden = false;
    }
    const api = {
      fig,
      measure,
      reveal(step) { reveal = { step }; s = 1; tx = ty = 0; measure(); },
      revealDone() { reveal = null; px.hidden = true; },
      showMark(on = true) {
        const b = $('[data-a=mark]', fig); if (!b) return;
        b.hidden = false; b.setAttribute('aria-pressed', String(on)); b.textContent = on ? 'Markierung aus' : 'Befund markieren';
        if (mk) mk.hidden = !on;
        if (img.box && !mk) { const [x, y, w, h] = img.box; Object.assign(bx.style, { left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }); bx.hidden = !on; }
      },
      enableMark() { const b = $('[data-a=mark]', fig); if (b) b.hidden = false; },
      showBox(on = true) {
        if (!img.box) return; const [x, y, w, h] = img.box;
        Object.assign(bx.style, { left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }); bx.hidden = !on;
      },
      setPinMode(on) { pinMode = on; st.classList.toggle('pinning', on); },
      pin: () => pin,
      destroy() { ro.disconnect(); document.body.classList.remove('bv-noscroll'); }
    };
    if (pinMode) st.classList.add('pinning');
    return api;
  };

  /* ============ Lösung nach dem 10-Punkte-Schema ============ */
  const LAB = {
    krankheit: ['Pathophysiologie', 'Klinik', 'Diagnostik', 'Therapie'],
    normalbefund: ['Bedeutung', 'Klinischer Bezug', 'Worauf achten?', 'Vorgehen'],
    anatomie: ['Bedeutung', 'Klinischer Bezug', 'Orientierung im Bild', 'Vorgehen'],
    zelle: ['Funktion', 'Klinischer Bezug', 'Erkennen im Ausstrich', 'Vorgehen'],
    gewebe: ['Bedeutung', 'Klinischer Bezug', 'Erkennen im Schnitt', 'Vorgehen'],
    befundmuster: ['Bedeutung', 'Klinischer Bezug', 'Diagnostik', 'Vorgehen'],
    erreger: ['Bedeutung', 'Übertragene Krankheiten', 'Nachweis', 'Schutz und Behandlung']
  };
  B.labels = e => LAB[e.art] || LAB.krankheit;
  const li = a => (a || []).map(x => `<li>${fmt(x)}</li>`).join('');
  // Die zehn Punkte einer Diagnose (ohne bildbezogene Teile); für Lernkarte und Lösung
  B.tenHTML = (e, img) => {
    const [lp, lk, ld, lt] = B.labels(e);
    const bs = img && img.bs ? `<table class="bx-bs"><tbody>${[['Lokalisation', 'lokalisation'], ['Morphologie', 'morphologie'], ['Verteilung', 'verteilung'], ['Größe', 'groesse'], ['Auffälligkeiten', 'besonderheiten']].map(([l, k]) => `<tr><th scope="row">${l}</th><td>${fmt(img.bs[k] || '—')}</td></tr>`).join('')}</tbody></table>` : '';
    const sec = (n, h, body, cls = '') => body ? `<li class="${cls}"><h4><b>${n}</b>${h}</h4>${body}</li>` : '';
    const ddx = (e.ddx || []).length ? `<table class="bx-ddx"><thead><tr><th scope="col">Differenzialdiagnose</th><th scope="col">So grenzt du sie ab</th></tr></thead><tbody>${e.ddx.map(d => `<tr><th scope="row">${d.id && B.D.E[d.id] ? `<a href="#blick-dx-${esc(d.id)}">${esc(d.name)}</a>` : esc(d.name)}</th><td>${fmt(d.abgrenzung)}</td></tr>`).join('')}</tbody></table>` : '';
    const schema = (e.schema || []).map(id => B.D.illus[id]).filter(Boolean).map(s => `<figure class="bx-schema"><img src="blick/b/${s.f}.webp" alt="${esc(s.ti)}" loading="lazy" width="${s.w}" height="${s.h}"><figcaption>${esc(s.ti)} · <span class="bx-cred">${esc(s.q.nw)}${s.q.lz ? ' · ' + esc(s.q.lz) : ''}</span></figcaption></figure>`).join('');
    return `<ol class="bx-ten">
      ${img ? sec(2, 'Bildbeschreibung', `<p>${fmt(img.tx)}</p>${bs}${img.vf ? `<p class="bx-small"><b>Im Archiv:</b> ${fmt(img.vf)}</p>` : ''}`) : sec(2, 'Typisches Bild', `<p>${fmt(e.kurzbild)}</p>`)}
      ${sec(3, 'Typische und pathognomonische Merkmale', `<ul>${li(e.merkmale)}</ul>${img && img.mk ? `<p class="bx-small"><b>In diesem Bild:</b> ${img.mk.map(esc).join(' · ')}</p>` : ''}${img && img.lh ? `<p class="bx-tip"><b>Worauf achten?</b> ${fmt(img.lh)}</p>` : ''}`)}
      ${sec(4, lp, e.pathophysiologie ? `<p>${fmt(e.pathophysiologie)}</p>${schema}` : schema)}
      ${sec(5, 'Differenzialdiagnosen', ddx)}
      ${sec(6, lk, e.klinik ? `<p>${fmt(e.klinik)}</p>` : '')}
      ${sec(7, ld, e.diagnostik ? `<p>${fmt(e.diagnostik)}</p>` : '')}
      ${sec(8, lt, e.therapie ? `<p>${fmt(e.therapie)}</p>` : '')}
      ${sec(9, 'Prüfungswissen', (e.pruefung || []).length ? `<ul>${li(e.pruefung)}</ul>` : '')}
      ${sec(10, 'Merksatz', e.merksatz ? `<p>${fmt(e.merksatz)}</p>` : '', 'bx-merk')}
    </ol>`;
  };
  B.creditHTML = img => {
    const q = img.q || {};
    return `<p class="bx-credit"><b>Bildnachweis:</b> ${esc(q.nw || q.db)}${q.lz ? ` · Lizenz: ${q.lurl ? `<a href="${esc(q.lurl)}" target="_blank" rel="noopener">${esc(q.lz)}</a>` : esc(q.lz)}` : ''}${q.bea && !/^unverändert/i.test(q.bea) ? ` · Bearbeitung: ${esc(q.bea)}` : ''}${q.ds ? ` · <a href="${esc(q.ds)}" target="_blank" rel="noopener">Datensatz</a>` : ''}</p>`;
  };
  // Vollständige Lösung zu einem Bild. ctx = { s, picked: {label, why}, conf, mode, freitext, aiWhy, note }
  B.solHTML = (img, ctx = {}) => {
    const e = B.ent(img), s = ctx.s;
    const ok = s != null && s >= 0.6;
    const verdict = s == null ? '' : `<div class="bx-verdict ${s >= 0.95 ? 'good' : s >= 0.5 ? 'mid' : 'bad'}"><b>${s >= 0.95 ? 'Richtig' : s >= 0.6 ? 'Weitgehend richtig' : s >= 0.4 ? 'Teilweise richtig' : 'Leider falsch'}</b>${ctx.pts != null ? `<span class="cbm">Sicherheitspunkte ${ctx.pts > 0 ? '+' + ctx.pts : ctx.pts < 0 ? '−' + Math.abs(ctx.pts) : '0'}</span>` : ''}${(() => { const c = B.calibLabel(ok, ctx.conf); return c ? `<span class="bx-cal ${c[0]}">${c[1]}</span>` : ''; })()}${ctx.note ? `<span class="bx-note">${esc(ctx.note)}</span>` : ''}</div>`;
    const why = ctx.picked && !ok && (ctx.picked.why || ctx.picked.label) ? `<div class="bx-why"><h4>Warum „${esc(ctx.picked.label)}“ nicht passt</h4><p>${fmt(ctx.picked.why || 'Diese Diagnose zeigt ein anderes Bild.')}</p><p class="bx-small"><b>Hier dagegen:</b> ${fmt(img.bf)}</p></div>` : '';
    const ai = ctx.aiWhy ? `<p class="bx-small"><span class="aitag">KI</span> ${esc(ctx.aiWhy)}</p>` : '';
    const others = (ctx.others || []).filter(o => o.why).length ? `<details class="bx-others"><summary>Warum nicht die anderen Antworten?</summary><ul>${ctx.others.filter(o => o.why).map(o => `<li><b>${esc(o.label)}:</b> ${fmt(o.why)}</li>`).join('')}</ul></details>` : '';
    return `<section class="bx-sol" aria-label="Lösung und Erklärung">${verdict}${why}${others}${ai}
      <div class="bx-dxhead"><p class="bx-k">1 · Diagnose</p><h3>${esc(e.name)}</h3><p>${fmt(img.bf)}</p>
      ${(img.nb || []).length ? `<p class="bx-nb">${img.nb.map(x => `<span class="tag">${esc(x)}</span>`).join(' ')}</p>` : ''}
      <p class="bx-meta">${esc(B.FACH[e.fach] ? B.FACH[e.fach][0] : '')} · ${esc(e.gruppe)} · ${esc(img.ml)}${img.pt ? ' · ' + esc(img.pt) : ''} · ${B.DIFF[img.d] || ''}</p></div>
      <div class="bx-acts">
        ${B.hasMark(img) || img.box ? '<button type="button" class="btn ghost" data-sol="mark">Befund im Bild markieren</button>' : ''}
        <button type="button" class="btn ghost" data-sol="fav" aria-pressed="${B.isFav(img.id)}">${B.isFav(img.id) ? '★ Favorit' : '☆ Als Favorit merken'}</button>
        <a class="btn ghost" href="#blick-dx-${esc(e.id)}">Lernkarte: ${esc(e.name)}</a>
        <button type="button" class="btn ghost" data-sol="report" aria-expanded="false">Fehler melden</button>
      </div>
      <form class="bx-report-f" hidden><label for="rp-${esc(img.id)}">Was stimmt nicht? (Diagnose, Beschreibung, Erklärung, Bild)</label><textarea id="rp-${esc(img.id)}" rows="3" maxlength="800"></textarea><div class="bx-actrow"><button type="submit" class="btn pri">Meldung speichern</button><span class="hint">Im Prototyp bleibt die Meldung in deinem Profil gespeichert.</span></div></form>
      ${(() => { const more = B.imgsOf(e.id).filter(x => x.id !== img.id).slice(0, 6); return more.length ? `<div class="bx-same"><p class="bx-small"><b>Weitere Bilder dieser Diagnose</b> – so unterschiedlich kann ${esc(e.name)} aussehen:</p><div class="bx-gal small">${more.map(x => `<button type="button" class="bx-gi" data-same="${x.id}"><img ${B.ia(x)} alt="" loading="lazy"><span>${esc(x.ml)}</span></button>`).join('')}</div></div>` : ''; })()}
      ${B.tenHTML(e, img)}
      ${B.creditHTML(img)}
      <p class="bx-small bx-ki">Erklärtexte sind KI-gestützt erstellt und noch nicht fachärztlich freigegeben. Fehler gern melden.</p>
    </section>`;
  };
  // Lösungsaktionen binden (Markierung im Betrachter, Favorit)
  B.bindSol = (root, img, view) => {
    const m = $('[data-sol=mark]', root); if (m && view) m.onclick = () => { view.showMark(true); view.fig.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); };
    const f = $('[data-sol=fav]', root); if (f) f.onclick = () => { const on = B.toggleFav(img.id); f.setAttribute('aria-pressed', String(on)); f.textContent = on ? '★ Favorit' : '☆ Als Favorit merken'; B.toast(on ? 'Als Favorit gespeichert' : 'Aus den Favoriten entfernt'); };
    $$('[data-same]', root).forEach(b => b.onclick = () => B.explain(b.dataset.same));
    const rb = $('[data-sol=report]', root), rf = $('.bx-report-f', root);
    if (rb && rf) {
      rb.onclick = () => { rf.hidden = !rf.hidden; rb.setAttribute('aria-expanded', String(!rf.hidden)); if (!rf.hidden) $('textarea', rf).focus(); };
      rf.onsubmit = ev => { ev.preventDefault(); const t = $('textarea', rf).value.trim(); if (!t) return; const st = B.st(); (st.reports = st.reports || []).push({ t: now(), i: img.id, e: img.e, text: t.slice(0, 800) }); if (st.reports.length > 100) st.reports.shift(); B.save(); rf.hidden = true; rb.textContent = 'Gemeldet – danke'; rb.disabled = true; B.toast('Danke! Die Meldung ist gespeichert.'); };
    }
    $$('.info', root).forEach(b => b.onclick = () => { const t = document.getElementById(b.getAttribute('aria-controls')); if (t) { const op = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(op)); t.hidden = !op; } });
  };
  // Erklärung als Dialog (z. B. aus Auswertungen)
  B.explain = (id, ctx = {}) => {
    const img = B.D.byId[id]; if (!img) return;
    const body = B.dialog(B.ent(img).name, `<div class="bx-dview"></div>${B.solHTML(img, ctx)}`, 'wide');
    const v = B.viewer($('.bx-dview', body), img, { tag: img.id }); B.bindSol(body, img, v);
    if (B.hasMark(img) || img.box) v.enableMark();
  };
})();
