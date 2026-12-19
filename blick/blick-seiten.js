/* Klinik Trainer – Blickdiagnosen · Seiten und Router
   #blick (Start), #blick-spiel (laufendes Training), #blick-fach-…, #blick-dx-… (Lernkarte), #blick-dashboard,
   #blick-atlas, #blick-top100, #blick-tag, #blick-semester, #blick-fehler, #blick-export, #blick-quellen */
(() => {
  'use strict';
  const B = window.KTB;
  const { $, $$, esc, fmt, pct, clamp, shuffle } = B;
  const host = () => document.getElementById('v-blick');
  const plural = (n, a, b) => `${n} ${n === 1 ? a : b}`;
  const nf = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

  /* ============ Router ============ */
  let ready = null;
  const ktReady = () => new Promise(res => { if (window.KT) return res(); const iv = setInterval(() => { if (window.KT) { clearInterval(iv); res(); } }, 50); });
  B.route = async h => {
    const v = host(); if (!v) return;
    if (!B.D) {
      v.innerHTML = `<div class="wrap bx-loading"><h1>Blickdiagnosen</h1><p class="sub">Bilder und Erklärungen werden geladen …</p><div class="bar"><i class="ok" id="bx-lbar" style="width:4%"></i></div><p class="hint" id="bx-lnote"></p></div>`;
      B.onProgress = bytes => { const b = $('#bx-lbar'), n = $('#bx-lnote'); if (b) b.style.width = Math.min(96, 4 + bytes / 4.5e4) + '%'; if (n) n.textContent = Math.round(bytes / 1024) + ' KB geladen'; };
      try { ready = ready || Promise.all([B.load(), ktReady()]); await ready; }
      catch (e) { v.innerHTML = `<div class="wrap"><h1>Blickdiagnosen</h1><p class="sub">Die Bilddaten konnten nicht geladen werden. Bitte Seite neu laden.</p></div>`; ready = null; B._loading = null; return; }
      if (location.hash.slice(1) !== h && location.hash.slice(1).startsWith('blick')) h = location.hash.slice(1);
    }
    if (h !== 'blick-spiel') { B.Run.clear(); B.keys = null; }
    const close = document.getElementById('bx-dlg'); if (close && close.open) close.close();
    if (h === 'blick-spiel') return B.Run.render();
    if (h.startsWith('blick-fach-')) return page(P.fach, h.slice(11));
    if (h.startsWith('blick-dx-')) return page(P.ent, h.slice(9));
    const map = { 'blick': P.home, 'blick-dashboard': P.dash, 'blick-atlas': P.atlas, 'blick-top100': P.top, 'blick-tag': P.tag, 'blick-semester': P.sem, 'blick-fehler': P.err, 'blick-export': P.exp, 'blick-quellen': P.src, 'blick-modi': P.modi };
    page(map[h] || P.home);
  };
  function page(fn, arg) { const v = host(); v.innerHTML = ''; fn(v, arg); window.scrollTo(0, 0); }
  B.refresh = () => { if (location.hash.startsWith('#blick')) B.route(location.hash.slice(1)); };
  const subnav = cur => `<nav class="bx-sub scroll" aria-label="Blickdiagnosen">${[['blick', 'Übersicht'], ['blick-dashboard', 'Dashboard'], ['blick-atlas', 'Bildatlas'], ['blick-tag', 'Bild des Tages'], ['blick-top100', 'Top 100'], ['blick-semester', 'Semester'], ['blick-fehler', 'Fehler & Favoriten'], ['blick-export', 'Anki-Export']].map(([h, l]) => `<a href="#${h}"${h === cur ? ' aria-current="page"' : ''}>${l}</a>`).join('')}</nav>`;
  B.subnav = subnav;

  /* ============ Modus-Kacheln ============ */
  const MAIN = [['klassisch', 'Blickdiagnosen', 'Ein Bild – eine Diagnose', 'Dermatoskopie'], ['speed', 'Speed Challenge', 'Erkenne so schnell wie möglich', 'EKG'], ['ddx', 'Differenzialdiagnosen', 'Ähnliche Bilder unterscheiden', 'Röntgen'], ['fall', 'Klinische Fälle', 'Diagnostik und Therapie', 'CT'], ['pruefung', 'Prüfungssimulation', 'Teste dein Wissen', 'Histologie'], ['fehler', 'Fehler wiederholen', 'Trainiere deine Schwächen', 'Endoskopie']];
  const MORE = [['experte', 'Experten-Modus', 'Frei, ohne Hilfen, mit DDx und Sicherheit'], ['beschreibung', 'Bildbeschreibung', 'Erst beschreiben, dann benennen'], ['vergleich', 'Vergleich', 'Zwei, drei Bilder nebeneinander'], ['reveal', 'Progressive Reveal', 'Erkennen, bevor es scharf ist'], ['oddone', 'Odd One Out', 'Welches Bild gehört nicht dazu?'], ['duell', 'Diagnose-Duell', 'Zwei Spieler, ein Gerät'], ['detektiv', 'Fehlerdetektiv', 'Finde die falsche Diagnose'], ['kette', 'Hinweiskette', 'Hinweis für Hinweis zur Diagnose'], ['lokalisieren', 'Befund lokalisieren', 'Markiere die Stelle im Bild'], ['osce', 'OSCE-Station', 'Mündlich erklären, Bewertungsbogen'], ['verlauf', 'Verlauf & Stadien', 'In die richtige Reihenfolge bringen']];
  const repImg = (bt, salt = 0) => { const L = B.D.imgs.filter(i => i.bt === bt && i.d <= 2); return L.length ? L[(B.hashStr(B.dayKey()) + salt) % L.length] : B.D.imgs[salt % B.D.imgs.length]; };
  function startFehler() {
    const due = B.dueList(), err = B.errList();
    const ids = due.length ? due : err;
    if (!ids.length) { B.toast('Noch keine Fehler gesammelt – trainiere erst ein paar Bilder.'); return; }
    B.Run.start('klassisch', { ids, n: Math.min(ids.length, 20), format: B.st().settings.format, title: due.length ? 'Fällige Wiederholung' : 'Fehler wiederholen' });
  }
  B.startFehler = startFehler;
  function bindModes(root) {
    $$('[data-mode]', root).forEach(b => b.onclick = () => { const m = b.dataset.mode; if (m === 'fehler') startFehler(); else B.Run.setup(m, b.dataset.preset ? JSON.parse(b.dataset.preset) : {}); });
  }

  const P = {};

  /* ============ Startseite ============ */
  P.home = v => {
    const D = B.D, st = B.st(), done = Object.keys(st.items).length, due = B.dueList().length, err = B.errList().length;
    const counts = {}; D.imgs.forEach(i => (i.fa || []).forEach(f => counts[f] = (counts[f] || 0) + 1));
    const fs = B.fachStats();
    const tagImg = B.tagImg(), tagSt = st.tag[B.dayKey()];
    const mosaic = shuffle(D.imgs.filter(i => i.d <= 2 && B.ent(i).art === 'krankheit' && B.ent(i).relevanz >= 2 && !/Schema|Polysomnographie|EEG|Phonokardiogramm/.test(i.bt))).slice(0, 9);
    const extra = Object.keys(B.FACH).filter(f => !B.FACH_MAIN.includes(f) && counts[f]);
    const ftile = f => { const n = counts[f] || 0, s = fs[f]; const img = n ? D.imgs.find(i => B.ent(i).fach === f) || D.imgs.find(i => (i.fa || []).includes(f)) : null; return n ? `<a class="bx-ftile" href="#blick-fach-${f}">${img ? `<img ${B.ia(img)} alt="" loading="lazy">` : ''}<span><b>${esc(B.FACH[f][0])}</b><small>${esc(B.FACH[f][1])}</small><em>${plural(n, 'Fall', 'Fälle')}${s ? ` · ${pct(s.sum / s.n)} % richtig` : ''}</em></span></a>` : `<div class="bx-ftile empty"><span><b>${esc(B.FACH[f][0])}</b><small>${esc(B.FACH[f][1])}</small><em>Bilder folgen</em></span></div>`; };
    const ch = B.challenge();
    v.innerHTML = `<div class="bx-home">
      <section class="bx-hero"><div class="bx-hin">
        <div class="bx-htext"><h1>Blickdiagnosen</h1><p class="bx-lede">Sehen. Erkennen. Diagnostizieren.</p>
          <p class="bx-hsub">${nf(D.imgs.length)} echte Bilder aus frei lizenzierten Datenbanken, ${D.ents.length} Krankheitsbilder mit ausführlicher Erklärung, ${Object.keys(B.MODES).length} Trainingsmodi.</p>
          <div class="bx-cta"><button type="button" class="btn pri" data-mode="klassisch">Training starten</button><a class="btn ghost" href="#blick-tag">${tagSt ? 'Bild des Tages ansehen' : 'Bild des Tages lösen'}</a></div>
          <p class="bx-hstat">${done ? `${plural(done, 'Bild', 'Bilder')} bearbeitet · ${due ? `<a href="#blick-fehler">${due} fällig zur Wiederholung</a>` : `${err} in der Fehlerliste`} · ${plural(B.streak(), 'Tag', 'Tage')} in Folge` : 'Noch nichts bearbeitet. Starte mit einer klassischen Blickdiagnose oder dem Bild des Tages.'}</p>
        </div>
        <div class="bx-mosaic" aria-hidden="true">${mosaic.map(i => `<img ${B.ia(i)} alt="" loading="lazy">`).join('')}</div>
      </div></section>
      <div class="wrap">${subnav('blick')}
      <section class="bx-sec"><h2>Wie möchtest du trainieren?</h2>
        <div class="bx-modes">${MAIN.map(([m, t, d, bt], k) => { const img = m === 'fehler' && err ? B.D.byId[B.errList()[0]] : repImg(bt, k); return `<button type="button" class="bx-mtile" data-mode="${m}"><img ${B.ia(img)} alt="" loading="lazy"><span><b>${t}</b><small>${d}</small>${m === 'fehler' ? `<em>${due ? `${due} fällig` : err ? `${err} in der Liste` : 'noch leer'}</em>` : ''}</span></button>`; }).join('')}</div>
        <h3 class="bx-h">Noch mehr Modi</h3>
        <div class="bx-more">${MORE.map(([m, t, d]) => `<button type="button" class="bx-mmini" data-mode="${m}"><b>${t}</b><small>${d}</small></button>`).join('')}</div>
      </section>
      <section class="bx-sec"><h2>Oder direkt nach Fachbereich</h2>
        <div class="bx-fach">${B.FACH_MAIN.map(ftile).join('')}</div>
        ${extra.length ? `<h3 class="bx-h">Weitere Fachbereiche</h3><div class="bx-fach small">${extra.map(ftile).join('')}</div>` : ''}
      </section>
      <section class="bx-sec bx-three">
        <a class="bx-card" href="#blick-tag"><img ${B.ia(tagImg)} alt="" loading="lazy" class="${tagSt ? '' : 'blur'}"><span><b>Bild des Tages</b><small>${tagSt ? (B.tagOpen(B.dayKey()) ? 'Auflösung ansehen' : 'Antwort gespeichert · Auflösung morgen') : 'Heute noch nicht gelöst'}</small></span></a>
        <div class="bx-card plain"><span><b>Tägliche Challenge</b><small>${esc(ch.text)}</small>${ch.done ? `<em class="good">Geschafft: ${pct(ch.done.s)} %</em>` : `<button type="button" class="btn pri" id="bx-ch">Challenge starten</button>`}</span></div>
        <a class="bx-card plain" href="#blick-top100"><span><b>Die 100 wichtigsten Blickdiagnosen</b><small>${B.topProgress().text}</small><div class="bar"><i class="ok" style="width:${B.topProgress().p}%"></i></div></span></a>
      </section>
      <section class="bx-sec bx-links">
        <a href="#blick-semester"><b>Semesterorientiert lernen</b><span>Vorklinik, 5./6. Semester, 7.–10. Semester</span></a>
        <a href="#blick-dashboard"><b>Mein Dashboard</b><span>Fortschritt, Kompetenzprofil, Kalibrierung</span></a>
        <a href="#blick-atlas"><b>Bildatlas und Suche</b><span>Nach Krankheit, Symptom oder Fachbereich</span></a>
        <a href="#blick-export"><b>Anki-Export</b><span>Fälle als Karteikarten mitnehmen</span></a>
        <a href="#blick-quellen"><b>Bildnachweise</b><span>Quellen und Lizenzen aller Bilder</span></a>
      </section>
      <p class="hint bx-foot">Alle Bilder stammen aus frei nutzbaren medizinischen Datenbanken und sind einzeln lizenzgeprüft; Bilder mit erkennbaren Gesichtsanteilen sind nicht enthalten. Die Erklärtexte sind KI-gestützt erstellt und noch nicht fachärztlich freigegeben.</p>
      </div></div>`;
    bindModes(v);
    const cb = $('#bx-ch', v); if (cb) cb.onclick = () => B.startChallenge();
  };

  /* ============ Bild des Tages ============ */
  // Ein Bild je Kalendertag (für alle gleich), Auflösung ab dem nächsten Tag; vorzeitiges Auflösen ist möglich
  B.tagImg = (dk = B.dayKey()) => { const L = B.D.imgs.filter(i => B.ent(i).relevanz >= 2 && B.ent(i).art !== 'anatomie' && i.bt !== 'Schema'); return L[B.hashStr('tag-' + dk) % L.length]; };
  B.tagOpen = dk => dk < B.dayKey() || !!(B.st().tag[dk] && B.st().tag[dk].early);
  P.tag = v => {
    const dk = B.dayKey(), img = B.tagImg(dk), st = B.st(), my = st.tag[dk];
    const yk = B.dayKey(B.now() - B.DAY), yimg = B.tagImg(yk), ymy = st.tag[yk];
    v.innerHTML = `<div class="wrap">${subnav('blick-tag')}<h1>Bild des Tages</h1><p class="sub">Jeden Tag ein neues Bild. Gib deine Diagnose ab – die Auflösung mit Erklärung gibt es ab morgen früh. So trainierst du, dich festzulegen.</p>
      <div class="bx-task tag"><div class="bx-view" id="tg-v"></div><div class="bx-panel" id="tg-p"></div></div>
      <h2 class="bx-h2">Gestern</h2><div class="bx-yest"><img ${B.ia(yimg)} alt="" loading="lazy"><div><b>${esc(B.ent(yimg).name)}</b><p>${fmt(yimg.bf)}</p><p class="hint">${ymy ? `Deine Antwort: „${esc(ymy.label)}“ · ${ymy.s >= 0.6 ? 'richtig' : 'falsch'}` : 'Gestern nicht mitgemacht.'}</p><button type="button" class="btn ghost" data-exp="${yimg.id}">Erklärung ansehen</button></div></div>
      <h3 class="bx-h">Deine letzten Tage</h3><ul class="bx-week">${[...Array(7)].map((_, k) => { const d = B.dayKey(B.now() - (k + 1) * B.DAY), r = st.tag[d]; return `<li class="${r ? (r.s >= 0.6 ? 'ok' : 'no') : 'skip'}"><span>${new Date(B.now() - (k + 1) * B.DAY).toLocaleDateString('de-DE', { weekday: 'short' })}</span><b>${r ? (r.s >= 0.6 ? '✓' : '✗') : '–'}</b></li>`; }).reverse().join('')}</ul></div>`;
    $$('[data-exp]', v).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
    const view = B.viewer($('#tg-v', v), img, { tag: 'Bild des Tages' }), panel = $('#tg-p', v);
    const showSol = () => {
      const r = st.tag[dk];
      panel.innerHTML = `${r ? `<p class="bx-k">Deine Antwort: „${esc(r.label)}“</p>` : ''}${B.solHTML(img, r ? { s: r.s, conf: r.c, pts: B.cbmPts(r.s >= 0.6, r.c), picked: r.s < 0.6 ? { label: r.label, why: r.why } : null, note: r.early ? 'vorzeitig aufgelöst' : '' } : {})}`;
      B.bindSol(panel, img, view); if (B.hasMark(img) || img.box) view.enableMark();
    };
    if (my && B.tagOpen(dk)) return showSol();
    if (my) {
      const until = new Date(B.now()); until.setHours(24, 0, 0, 0);
      const tick = () => { const ms = until - B.now(); const el = $('#tg-cd', panel); if (el) el.textContent = ms > 0 ? `${Math.floor(ms / 36e5)} h ${Math.floor(ms / 6e4) % 60} min` : 'jetzt'; };
      panel.innerHTML = `<p class="bx-k">Antwort gespeichert</p><h2 class="bx-q">„${esc(my.label)}“</h2><p>Die Auflösung gibt es in <b id="tg-cd"></b>. Morgen erscheint hier die Erklärung, und gestern wird zu deinem Rückblick.</p><div class="bx-actrow"><button type="button" class="btn ghost" id="tg-now">Jetzt schon auflösen</button></div>`;
      tick(); B.Run.timers.push(setInterval(tick, 30000));
      $('#tg-now', panel).onclick = () => { my.early = true; B.save(); showSol(); };
      return;
    }
    const opts = B.options(img, 4);
    panel.innerHTML = `<p class="bx-k">${esc(B.modTag(img))}${B.pt(img) ? ' · ' + esc(B.pt(img)) : ''}</p><h2 class="bx-q">${esc(B.frage(img))}</h2>${B.mcHTML(opts)}${B.confHTML('tg-conf')}<div class="bx-actrow"><button type="button" class="btn pri" id="tg-ok" disabled>Diagnose abgeben</button></div>`;
    let pick = -1; const conf = B.bindConf(panel), ok = $('#tg-ok', panel);
    $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => { pick = i; $$('.bx-opt', panel).forEach((x, k) => x.setAttribute('aria-pressed', String(k === i))); ok.disabled = false; });
    ok.onclick = () => {
      const o = opts[pick], s = o.ok ? 1 : 0, c = conf.get();
      st.tag[dk] = { id: img.id, label: o.label, s, c, why: o.ok ? '' : B.whyWrong(img, o), t: B.now() };
      B.record({ id: img.id, mode: 'tag', s, c, a: o.label, comp: { mu: s } });
      P.tag(v);
    };
    B.keys = ev => { if (/^[1-4]$/.test(ev.key)) { const b = $$('.bx-opt', panel)[+ev.key - 1]; b && b.click(); return true; } if (conf.key(ev.key)) return true; if (ev.key === 'Enter' && !ok.disabled) { ok.click(); return true; } };
  };

  /* ============ Tägliche Challenge ============ */
  const CH = [['speed', 'Speed Challenge mit 10 Bildern', { n: 10 }], ['klassisch', '10 Blickdiagnosen aus deinem schwächsten Fach', { n: 10 }], ['ddx', '5 Differenzialdiagnosen', { n: 5 }], ['reveal', 'Progressive Reveal mit 5 Bildern', { n: 5 }], ['detektiv', 'Fehlerdetektiv: 6 Befunde prüfen', { n: 6 }], ['kette', 'Hinweiskette mit 4 Fällen', { n: 4 }], ['fall', '3 klinische Fälle von Bild bis Therapie', { n: 3 }]];
  B.challenge = () => {
    const dk = B.dayKey(), i = B.hashStr('ch-' + dk) % CH.length, [mode, text, cfg] = CH[i];
    const fs = B.fachStats(); const weak = Object.entries(fs).filter(([, o]) => o.n >= 3).sort((a, b) => a[1].sum / a[1].n - b[1].sum / b[1].n)[0];
    const c = { ...cfg, title: 'Tägliche Challenge' };
    let t = text;
    if (mode === 'klassisch') { if (weak) { c.faecher = [weak[0]]; t = `10 Blickdiagnosen aus ${B.FACH[weak[0]][0]} (dein schwächstes Fach)`; } else t = '10 Blickdiagnosen quer durch alle Fächer'; }
    return { mode, cfg: c, text: t, done: B.st().ch[dk] };
  };
  B.startChallenge = () => {
    const c = B.challenge();
    if (B.Run.start(c.mode, c.cfg)) { B.Run.S.challenge = B.dayKey(); }
  };
  // Challenge als erledigt speichern, sobald die Runde endet
  const oldSummary = B.Run.summary.bind(B.Run);
  B.Run.summary = function () { const S = this.S; oldSummary(); if (S && S.challenge) { const d = S.res.filter(Boolean); const s = d.length ? d.reduce((a, r) => a + r.s, 0) / d.length : 0; B.st().ch[S.challenge] = { s, t: B.now() }; B.save(); S.challenge = null; } };

  /* ============ Fachbereich ============ */
  P.fach = (v, f) => {
    if (!B.FACH[f]) return P.home(v);
    const imgs = B.D.imgs.filter(i => (i.fa || []).includes(f));
    const ents = B.D.ents.filter(e => (e.faecher || []).includes(f));
    const es = B.entStats(), st = B.st();
    const groups = {}; ents.forEach(e => (groups[e.fach === f ? e.gruppe : 'Aus anderen Fächern'] = groups[e.fach === f ? e.gruppe : 'Aus anderen Fächern'] || []).push(e));
    const bts = {}; imgs.forEach(i => bts[i.bt] = (bts[i.bt] || 0) + 1);
    const done = imgs.filter(i => st.items[i.id]), right = done.filter(i => st.items[i.id].ls >= 0.6);
    v.innerHTML = `<div class="wrap">${subnav('')}<p class="bx-crumb"><a href="#blick">Blickdiagnosen</a> › Fachbereich</p><h1>${esc(B.FACH[f][0])}</h1><p class="sub">${esc(B.FACH[f][1])}</p>
      <ul class="bx-kpis"><li><b>${imgs.length}</b><span>Bilder</span></li><li><b>${ents.length}</b><span>Krankheitsbilder</span></li><li><b>${done.length}</b><span>bearbeitet</span></li><li><b>${done.length ? pct(right.length / done.length) + ' %' : '–'}</b><span>zuletzt richtig</span></li></ul>
      <div class="bx-actrow wrap0"><button type="button" class="btn pri" data-mode="klassisch" data-preset='${JSON.stringify({ faecher: [f] })}'>${esc(B.FACH[f][0])} trainieren</button><button type="button" class="btn ghost" data-mode="speed" data-preset='${JSON.stringify({ faecher: [f] })}'>Speed</button><button type="button" class="btn ghost" data-mode="ddx" data-preset='${JSON.stringify({ faecher: [f] })}'>Differenzialdiagnosen</button><button type="button" class="btn ghost" data-mode="pruefung" data-preset='${JSON.stringify({ faecher: [f], n: 20 })}'>Prüfung</button></div>
      <h2 class="bx-h2">Bildtypen</h2><div class="chips">${Object.entries(bts).sort((a, b) => b[1] - a[1]).map(([bt, n]) => `<button type="button" class="chip" data-bt="${esc(bt)}">${esc(bt)} <small>${n}</small></button>`).join('')}</div>
      <h2 class="bx-h2">Krankheitsgruppen</h2>
      ${Object.entries(groups).sort((a, b) => (a[0] === 'Aus anderen Fächern') - (b[0] === 'Aus anderen Fächern') || b[1].length - a[1].length).map(([g, L]) => `<section class="bx-grp"><div class="bx-grph"><h3>${esc(g)}</h3><button type="button" class="link" data-grp="${esc(g)}">Gruppe üben</button></div><div class="bx-ents">${L.sort((a, b) => b.relevanz - a.relevanz || a.name.localeCompare(b.name)).map(e => entCard(e, es[e.id])).join('')}</div></section>`).join('')}
    </div>`;
    bindModes(v);
    $$('[data-bt]', v).forEach(b => b.onclick = () => B.Run.setup('klassisch', { faecher: [f], title: `${B.FACH[f][0]}: ${b.dataset.bt}`, ...btPreset(b.dataset.bt) }));
    $$('[data-grp]', v).forEach(b => b.onclick = () => { const L = groups[b.dataset.grp]; B.Run.start('klassisch', { ents: L.map(e => e.id), n: Math.min(15, L.reduce((a, e) => a + e.n, 0)), title: b.dataset.grp, format: B.st().settings.format }); });
    bindEnts(v);
  };
  const btPreset = bt => ({ ids: B.D.imgs.filter(i => i.bt === bt).map(i => i.id) });
  const entCard = (e, s) => { const img = B.imgsOf(e.id)[0]; return `<article class="bx-ecard"><a href="#blick-dx-${esc(e.id)}"><img ${B.ia(img)} alt="" loading="lazy"><span><b>${esc(e.name)}</b><small>${plural(e.n, 'Bild', 'Bilder')}${e.relevanz === 3 ? ' · Prüfungsklassiker' : ''}</small></span></a>${s ? `<div class="bar" title="${pct(s.sum / s.n)} % richtig"><i class="${s.sum / s.n >= 0.6 ? 'ok' : 'low'}" style="width:${pct(s.sum / s.n)}%"></i></div>` : ''}<button type="button" class="link" data-ent="${esc(e.id)}">Üben</button></article>`; };
  const bindEnts = v => $$('[data-ent]', v).forEach(b => b.onclick = () => { const e = B.D.E[b.dataset.ent]; const ids = [e.id, ...(e.ddx || []).map(d => d.id).filter(id => id && B.D.E[id])]; B.Run.start('klassisch', { ents: ids, n: Math.min(10, ids.reduce((a, id) => a + B.D.E[id].n, 0)), title: e.name + ' und Verwechslungen', format: B.st().settings.format }); });

  /* ============ Lernkarte einer Diagnose ============ */
  P.ent = (v, id) => {
    const e = B.D.E[id]; if (!e) return P.atlas(v);
    const imgs = B.imgsOf(id), st = B.st();
    const verg = B.D.verg.filter(x => x.entities.includes(id));
    v.innerHTML = `<div class="wrap">${subnav('')}<p class="bx-crumb"><a href="#blick">Blickdiagnosen</a> › <a href="#blick-fach-${e.fach}">${esc(B.FACH[e.fach] ? B.FACH[e.fach][0] : e.fach)}</a> › ${esc(e.gruppe)}</p>
      <h1>${esc(e.name)}</h1><p class="sub">${fmt(e.kurzbild)}</p>
      <p class="bx-tags">${(e.faecher || []).map(f => `<a class="tag" href="#blick-fach-${f}">${esc(B.FACH[f] ? B.FACH[f][0] : f)}</a>`).join(' ')} <span class="tag">${esc(B.STUFE[e.stufe] || '')}</span>${e.relevanz === 3 ? ' <span class="tag red">Prüfungsklassiker</span>' : ''}${(e.synonyme || []).length ? ` <span class="hint">auch: ${esc(e.synonyme.join(', '))}</span>` : ''}</p>
      <div class="bx-actrow wrap0"><button type="button" class="btn pri" data-ent="${esc(id)}">Mit Verwechslungen üben</button>${e.fall ? `<button type="button" class="btn ghost" id="ek-fall">Als klinischen Fall spielen</button>` : ''}${verg.length ? `<button type="button" class="btn ghost" id="ek-vgl">Im Vergleich üben</button>` : ''}</div>
      <h2 class="bx-h2">${plural(imgs.length, 'Bild', 'Bilder')} im Archiv</h2><div class="bx-gal">${imgs.map(i => `<button type="button" class="bx-gi ${B.itemState(i.id)}" data-exp="${i.id}"><img ${B.ia(i)} alt="" loading="lazy"><span>${esc(i.ml)} · ${B.DIFF[i.d]}</span></button>`).join('')}</div>
      <h2 class="bx-h2">Lernkarte</h2><div class="bx-sol card">${B.tenHTML(e, null)}</div>
      <p class="bx-small bx-ki">Erklärtexte KI-gestützt erstellt, noch nicht fachärztlich freigegeben.</p></div>`;
    bindEnts(v);
    $$('[data-exp]', v).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
    const ef = $('#ek-fall', v); if (ef) ef.onclick = () => B.Run.start('fall', { ents: [id], n: Math.min(3, imgs.length), title: 'Klinischer Fall' });
    const ev = $('#ek-vgl', v); if (ev) ev.onclick = () => B.Run.start('vergleich', { n: verg.length, setIds: verg.map(x => x.id) });
  };

  /* ============ Dashboard ============ */
  P.dash = v => {
    const st = B.st(), items = Object.entries(st.items).filter(([id]) => B.D.byId[id]);
    const n = items.length, right = items.filter(([, it]) => it.ls >= 0.6).length;
    const fs = B.fachStats(), es = B.entStats();
    const rank = Object.entries(fs).filter(([, o]) => o.n).map(([f, o]) => [f, o.sum / o.n, o]).sort((a, b) => b[1] - a[1]);
    const ent = Object.entries(es).filter(([, o]) => o.n >= 2).map(([id, o]) => [id, o.sum / o.n, o]);
    const strong = [...ent].sort((a, b) => b[1] - a[1]).slice(0, 4), weak = [...ent].sort((a, b) => a[1] - b[1]).filter(x => x[1] < 0.8).slice(0, 4);
    const wk = B.weekCount(), goal = st.week || 60, ch = B.challenge();
    const si = B.siScore();
    const comp = Object.keys(B.COMP).map(k => k === 'si' ? [k, si.n ? si.v : null, si.n] : [k, st.comp[k] && st.comp[k].n ? st.comp[k].sum / st.comp[k].n : null, st.comp[k] ? st.comp[k].n : 0]);
    const untried = Object.keys(B.FACH).filter(f => !fs[f] && B.D.imgs.some(i => (i.fa || []).includes(f))).slice(0, 4);
    const act = [...Array(28)].map((_, k) => { const d = B.dayKey(B.now() - (27 - k) * B.DAY); return [d, st.days[d] || 0]; }), amax = Math.max(1, ...act.map(a => a[1]));
    const cal = [['0.33', 'Geraten', 33], ['0.66', 'Eher sicher', 66], ['0.9', 'Sicher', 90]].map(([k, l, p]) => [l, p, st.cal[k]]);
    const danger = B.dangerList();
    v.innerHTML = `<div class="wrap">${subnav('blick-dashboard')}<h1>Mein Blickdiagnosen-Dashboard</h1>
      ${n ? '' : '<p class="sub">Noch keine Lerndaten. Sobald du trainierst, erscheinen hier deine echten Werte – keine Beispielzahlen.</p>'}
      <ul class="bx-kpis big"><li><b>${n}</b><span>Fälle bearbeitet</span></li><li><b>${n ? pct(right / n) + ' %' : '–'}</b><span>richtig beantwortet</span></li><li><b>${B.errList().length}</b><span>Fälle zur Wiederholung${B.dueList().length ? ` · ${B.dueList().length} fällig` : ''}</span></li><li><b>${B.streak()}</b><span>Trainingstage in Folge</span></li></ul>
      <div class="bx-dgrid">
        <section class="bx-panelc"><h2>Meine Fachbereiche</h2>${rank.length ? `<ol class="bx-bars rank">${rank.map(([f, p, o]) => `<li><span><a href="#blick-fach-${f}">${esc(B.FACH[f][0])}</a></span><div class="bar"><i class="${p >= 0.6 ? 'ok' : 'low'}" style="width:${pct(p)}%"></i></div><b>${pct(p)} %</b></li>`).join('')}</ol><p class="hint">Rangfolge deiner Fächer nach Erkennungsquote.</p>` : '<p class="hint">Noch keine Daten.</p>'}${untried.length ? `<p class="bx-small">Noch nicht probiert: ${untried.map(f => `<a href="#blick-fach-${f}">${esc(B.FACH[f][0])}</a>`).join(' · ')}</p>` : ''}</section>
        <section class="bx-panelc"><h2>Diagnostisches Kompetenzprofil</h2>${radar(comp)}<ul class="bx-comp">${comp.map(([k, val, cnt]) => `<li><b>${B.COMP[k][0]}</b><span>${val == null ? 'noch offen' : pct(val) + ' %'} <small>${B.COMP[k][1]}${cnt ? ` · ${cnt}×` : ''}</small></span></li>`).join('')}</ul></section>
        <section class="bx-panelc"><h2>Stärken und Schwächen</h2>${strong.length ? `<h3 class="bx-h">Stärken</h3><ul class="bx-elist">${strong.map(([id, p]) => `<li><a href="#blick-dx-${esc(id)}">${esc(B.D.E[id].name)}</a><b class="good">${pct(p)} %</b></li>`).join('')}</ul>` : ''}${weak.length ? `<h3 class="bx-h">Schwächen</h3><ul class="bx-elist">${weak.map(([id, p]) => `<li><a href="#blick-dx-${esc(id)}">${esc(B.D.E[id].name)}</a><b class="bad">${pct(p)} %</b><button type="button" class="link" data-ent="${esc(id)}">Üben</button></li>`).join('')}</ul>` : ''}${!strong.length && !weak.length ? '<p class="hint">Ab zwei Versuchen je Krankheitsbild erscheinen hier Stärken und Schwächen.</p>' : ''}</section>
        <section class="bx-panelc"><h2>Diagnostische Sicherheit</h2><p class="hint">Wie oft lagst du richtig, wenn du dir so sicher warst? Gut kalibriert heißt: Die Balken treffen die Markierung.</p><ul class="bx-cal">${cal.map(([l, p, c]) => `<li><span>${l} <small>(≈ ${p} %)</small></span><div class="bar"><i class="${c && c.ok / c.n * 100 >= p - 12 ? 'ok' : 'low'}" style="width:${c ? pct(c.ok / c.n) : 0}%"></i><u style="left:${p}%"></u></div><b>${c ? pct(c.ok / c.n) + ' %' : '–'}</b><small>${c ? plural(c.n, 'Antwort', 'Antworten') : ''}</small></li>`).join('')}</ul>
          ${danger.length ? `<h3 class="bx-h">Gefährliche Wissenslücken <span class="tag red">${danger.length}</span></h3><p class="hint">Sicher und trotzdem falsch – diese Bilder zuerst wiederholen.</p><div class="bx-gal small">${danger.slice(0, 8).map(id => `<button type="button" class="bx-gi" data-exp="${id}"><img ${B.ia(B.D.byId[id])} alt="" loading="lazy"><span>${esc(B.ent(B.D.byId[id]).name)}</span></button>`).join('')}</div><button type="button" class="btn ghost" id="db-danger">Gefährliche Lücken üben</button>` : ''}</section>
        <section class="bx-panelc"><h2>Lernserie und Wochenziel</h2><p class="bx-big2"><b>${wk}</b> von ${goal} Bildern diese Woche</p><div class="bar big"><i class="ok" style="width:${pct(wk / goal)}%"></i></div>
          <p class="bx-small">Wochenziel: <span class="seg2">${[30, 60, 100, 150].map(g => `<button type="button" data-goal="${g}" aria-checked="${g === goal}" role="radio">${g}</button>`).join('')}</span></p>
          <div class="bx-act" aria-label="Aktivität der letzten 28 Tage">${act.map(([d, c]) => `<i title="${d}: ${c}" style="height:${Math.max(4, c / amax * 100)}%" class="${c ? 'on' : ''}"></i>`).join('')}</div><p class="hint">Aktivität der letzten 28 Tage</p></section>
        <section class="bx-panelc"><h2>Tägliche Challenge</h2><p>${esc(ch.text)}</p>${ch.done ? `<p class="good"><b>Heute geschafft: ${pct(ch.done.s)} %</b></p>` : '<button type="button" class="btn pri" id="db-ch">Challenge starten</button>'}
          <h2 class="bx-h2">Empfehlungen</h2><ul class="bx-rec">${recs(rank, weak).map(r => `<li>${r}</li>`).join('')}</ul></section>
      </div></div>`;
    bindEnts(v); bindModes(v);
    $$('[data-exp]', v).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
    $$('[data-goal]', v).forEach(b => b.onclick = () => { st.week = +b.dataset.goal; B.save(); P.dash(v); });
    const c = $('#db-ch', v); if (c) c.onclick = () => B.startChallenge();
    const dg = $('#db-danger', v); if (dg) dg.onclick = () => B.Run.start('klassisch', { ids: danger, n: danger.length, title: 'Gefährliche Lücken', format: B.st().settings.format });
    $$('[data-recfach]', v).forEach(b => b.onclick = () => B.Run.setup('klassisch', { faecher: [b.dataset.recfach] }));
  };
  function recs(rank, weak) {
    const out = [];
    const due = B.dueList().length; if (due) out.push(`<b>${due} fällige Wiederholungen</b> – jetzt ist der beste Zeitpunkt. <button type="button" class="link" data-mode="fehler">Starten</button>`);
    rank.filter(([, p]) => p < 0.6).slice(0, 2).forEach(([f, p]) => out.push(`${esc(B.FACH[f][0])} liegt bei ${pct(p)} %. <button type="button" class="link" data-recfach="${f}">Gezielt üben</button>`));
    weak.slice(0, 2).forEach(([id]) => out.push(`${esc(B.D.E[id].name)}: Lernkarte lesen und mit Verwechslungen üben. <button type="button" class="link" data-ent="${esc(id)}">Üben</button>`));
    if (!B.st().comp.be) out.push('Bildbeschreibung noch nie trainiert – sie ist die Grundlage jeder Blickdiagnose. <button type="button" class="link" data-mode="beschreibung">Ausprobieren</button>');
    if (!B.st().comp.ke) out.push('Klinische Fälle verbinden Bild und Therapie. <button type="button" class="link" data-mode="fall">Fall starten</button>');
    if (!out.length) out.push('Alles im grünen Bereich. Teste dich in der <button type="button" class="link" data-mode="pruefung">Prüfungssimulation</button>.');
    return out.slice(0, 5);
  }
  // Netzdiagramm der sieben Kompetenzen (SVG, Werte 0–1, offene Achsen gestrichelt)
  function radar(comp) {
    const N = comp.length, R = 100, cx = 150, cy = 130;
    const pt = (i, r) => { const a = -Math.PI / 2 + i * 2 * Math.PI / N; return [cx + Math.cos(a) * r, cy + Math.sin(a) * r]; };
    const ring = f => comp.map((_, i) => pt(i, R * f).map(x => x.toFixed(1)).join(',')).join(' ');
    const poly = comp.map(([, v], i) => pt(i, R * (v == null ? 0 : clamp(v))).map(x => x.toFixed(1)).join(',')).join(' ');
    const short = { mo: 'Morphologie', mu: 'Muster', be: 'Beschreibung', dd: 'DDx-Denken', ke: 'Klinik', si: 'Sicherheit', th: 'Therapie' };
    return `<svg class="bx-radar" viewBox="-78 -8 456 286" role="img" aria-label="Kompetenzprofil: ${comp.map(([k, v]) => `${B.COMP[k][0]} ${v == null ? 'offen' : pct(v) + ' Prozent'}`).join(', ')}">
      ${[0.25, 0.5, 0.75, 1].map(f => `<polygon points="${ring(f)}" class="rg"/>`).join('')}
      ${comp.map((_, i) => { const [x, y] = pt(i, R); return `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="ax"/>`; }).join('')}
      <polygon points="${poly}" class="val"/>
      ${comp.map(([k, v], i) => { const [x, y] = pt(i, R + 18); return `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${x < cx - 5 ? 'end' : x > cx + 5 ? 'start' : 'middle'}" dominant-baseline="middle" class="${v == null ? 'off' : ''}">${short[k]}</text>`; }).join('')}
    </svg>`;
  }

  /* ============ Bildatlas mit Suche und Filtern ============ */
  const AT = { q: '', fach: '', bt: '', d: '', stufe: '', status: '', view: 'dx', shown: 48 };
  P.atlas = v => {
    const fachs = Object.keys(B.FACH).filter(f => B.D.imgs.some(i => (i.fa || []).includes(f)));
    const bts = [...new Set(B.D.imgs.map(i => i.bt))].sort();
    v.innerHTML = `<div class="wrap">${subnav('blick-atlas')}<h1>Bildatlas</h1><p class="sub">Suche nach Krankheit, Symptom, Bildtyp oder Fachbereich. Jede Diagnose hat eine Lernkarte nach dem 10-Punkte-Schema.</p>
      <div class="bx-filter"><label class="bx-search"><span class="sr-only">Suche</span><input type="search" id="at-q" placeholder="z. B. Pneumothorax, Juckreiz, Fraktur, EKG …" value="${esc(AT.q)}" autocomplete="off"></label>
        <select id="at-fach" aria-label="Fachbereich"><option value="">Alle Fachbereiche</option>${fachs.map(f => `<option value="${f}"${AT.fach === f ? ' selected' : ''}>${esc(B.FACH[f][0])}</option>`).join('')}</select>
        <select id="at-bt" aria-label="Bildtyp"><option value="">Alle Bildtypen</option>${bts.map(b => `<option${AT.bt === b ? ' selected' : ''}>${esc(b)}</option>`).join('')}</select>
        <select id="at-d" aria-label="Schwierigkeit"><option value="">Jede Schwierigkeit</option>${[1, 2, 3, 4].map(d => `<option value="${d}"${AT.d == d ? ' selected' : ''}>${B.DIFF[d]}</option>`).join('')}</select>
        <select id="at-stufe" aria-label="Studienabschnitt"><option value="">Alle Semester</option>${Object.entries(B.STUFE).map(([k, l]) => `<option value="${k}"${AT.stufe === k ? ' selected' : ''}>${l}</option>`).join('')}</select>
        <select id="at-status" aria-label="Status"><option value="">Jeder Status</option>${[['neu', 'Neu'], ['richtig', 'Richtig'], ['fehler', 'Fehlerliste'], ['fav', 'Favoriten']].map(([k, l]) => `<option value="${k}"${AT.status === k ? ' selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="bx-atop"><div class="seg2" role="radiogroup" aria-label="Ansicht"><button type="button" role="radio" data-view="dx" aria-checked="${AT.view === 'dx'}">Diagnosen</button><button type="button" role="radio" data-view="img" aria-checked="${AT.view === 'img'}">Bilder</button></div><p class="hint" id="at-n" aria-live="polite"></p><button type="button" class="btn ghost" id="at-train">Treffer trainieren</button></div>
      <div id="at-res"></div></div>`;
    const draw = () => {
      const q = B.norm(AT.q), st = B.st();
      let L = B.D.imgs.filter(i => (!AT.fach || (i.fa || []).includes(AT.fach)) && (!AT.bt || i.bt === AT.bt) && (!AT.d || i.d == AT.d) && (!AT.stufe || B.ent(i).stufe === AT.stufe));
      if (AT.status) L = L.filter(i => AT.status === 'fav' ? st.fav[i.id] : B.itemState(i.id) === AT.status);
      if (q) { const words = q.split(' '); L = L.filter(i => { const e = B.ent(i); const hay = B.norm([e.name, ...(e.synonyme || []), e.gruppe, e.klinik, e.kurzbild, i.ml, i.bt, i.re, i.ti, ...(e.faecher || []).map(f => B.FACH[f] ? B.FACH[f][0] : '')].join(' ')); return words.every(w => hay.includes(w)); }); }
      AT.list = L;
      const ents = [...new Set(L.map(i => i.e))].map(id => B.D.E[id]).sort((a, b) => b.relevanz - a.relevanz || a.name.localeCompare(b.name));
      $('#at-n', v).textContent = `${plural(ents.length, 'Diagnose', 'Diagnosen')} · ${plural(L.length, 'Bild', 'Bilder')}`;
      const es = B.entStats(), res = $('#at-res', v);
      if (AT.view === 'dx') res.innerHTML = `<div class="bx-ents">${ents.slice(0, AT.shown).map(e => entCard(e, es[e.id])).join('')}</div>`;
      else res.innerHTML = `<div class="bx-gal">${L.slice(0, AT.shown).map(i => `<button type="button" class="bx-gi ${B.itemState(i.id)}" data-exp="${i.id}"><img ${B.ia(i)} alt="" loading="lazy"><span>${esc(B.ent(i).name)}</span></button>`).join('')}</div>`;
      const total = AT.view === 'dx' ? ents.length : L.length;
      if (total > AT.shown) res.insertAdjacentHTML('beforeend', `<div class="bx-actrow"><button type="button" class="btn ghost" id="at-more">Mehr anzeigen (${total - AT.shown} weitere)</button></div>`);
      const m = $('#at-more', res); if (m) m.onclick = () => { AT.shown += 48; draw(); };
      $$('[data-exp]', res).forEach(b => b.onclick = () => B.explain(b.dataset.exp)); bindEnts(res);
      $('#at-train', v).disabled = !L.length;
    };
    let tmr = 0;
    $('#at-q', v).oninput = e => { clearTimeout(tmr); tmr = setTimeout(() => { AT.q = e.target.value; AT.shown = 48; draw(); }, 180); };
    [['#at-fach', 'fach'], ['#at-bt', 'bt'], ['#at-d', 'd'], ['#at-stufe', 'stufe'], ['#at-status', 'status']].forEach(([s, k]) => $(s, v).onchange = e => { AT[k] = e.target.value; AT.shown = 48; draw(); });
    $$('[data-view]', v).forEach(b => b.onclick = () => { AT.view = b.dataset.view; $$('[data-view]', v).forEach(x => x.setAttribute('aria-checked', String(x === b))); draw(); });
    $('#at-train', v).onclick = () => B.Run.setup('klassisch', { ids: AT.list.map(i => i.id), title: AT.q ? `Suche: ${AT.q}` : 'Bildatlas' });
    draw();
  };
  // Export als Markdown: alle Treffer, nicht nur die gezeichneten
  addEventListener('claude:export', e => { if (location.hash === '#blick-atlas' && AT.list && e.detail && e.detail.setRows) e.detail.setRows('#at-res', AT.list.map(i => ({ Diagnose: B.ent(i).name, Bildtyp: i.ml, Fachbereich: (B.FACH[B.ent(i).fach] || [''])[0], Schwierigkeit: B.DIFF[i.d], Befund: i.bf }))); });

  /* ============ Die 100 wichtigsten Blickdiagnosen ============ */
  B.topProgress = () => {
    const T = B.D.top100 || [], es = B.entStats(); const avail = T.filter(t => t.id && B.D.E[t.id]);
    const ok = avail.filter(t => es[t.id] && es[t.id].sum / es[t.id].n >= 0.6).length;
    return { avail: avail.length, ok, p: avail.length ? pct(ok / avail.length) : 0, text: T.length ? `${ok} von ${avail.length} beherrscht · ${T.length - avail.length} folgen` : 'Liste wird aufgebaut' };
  };
  P.top = v => {
    const T = B.D.top100 || [], es = B.entStats(), tp = B.topProgress();
    v.innerHTML = `<div class="wrap">${subnav('blick-top100')}<h1>Die 100 wichtigsten Blickdiagnosen</h1><p class="sub">Die prüfungsrelevantesten Bilddiagnosen im Medizinstudium. ${tp.avail} davon haben schon echte Bilder im Archiv; für die übrigen werden noch lizenzfreie Bilder gesucht.</p>
      <div class="bx-tophead"><div><p class="bx-big2"><b>${tp.ok}</b> von ${tp.avail} beherrscht</p><div class="bar big"><i class="ok" style="width:${tp.p}%"></i></div></div><button type="button" class="btn pri" id="tp-go">Top 100 trainieren</button></div>
      <ol class="bx-top">${T.map((t, k) => { const e = t.id && B.D.E[t.id], s = e && es[t.id]; const cls = !e ? 'miss' : s ? (s.sum / s.n >= 0.6 ? 'ok' : 'try') : 'new'; return `<li class="${cls}"><span class="bx-rk">${k + 1}</span>${e ? `<a href="#blick-dx-${esc(t.id)}">${esc(t.name)}</a>` : `<span>${esc(t.name)}</span>`}<small>${esc(B.FACH[t.fach] ? B.FACH[t.fach][0] : t.fach || '')}</small><b>${!e ? 'Bild folgt' : !s ? 'neu' : pct(s.sum / s.n) + ' %'}</b></li>`; }).join('')}</ol></div>`;
    $('#tp-go', v).onclick = () => { const ids = T.filter(t => t.id && B.D.E[t.id]).map(t => t.id); B.Run.setup('klassisch', { ents: ids, title: 'Top 100' }); };
  };

  /* ============ Semesterorientiert ============ */
  P.sem = v => {
    const es = B.entStats();
    const col = (k, l, desc, modes) => { const ents = B.D.ents.filter(e => e.stufe === k); const n = ents.reduce((a, e) => a + e.n, 0); const tried = ents.filter(e => es[e.id]).length; return `<section class="bx-semc"><h2>${l}</h2><p>${desc}</p><p class="bx-small">${plural(ents.length, 'Krankheitsbild', 'Krankheitsbilder')} · ${plural(n, 'Bild', 'Bilder')} · ${tried} geübt</p><div class="bar"><i class="ok" style="width:${ents.length ? pct(tried / ents.length) : 0}%"></i></div><ul class="bx-elist">${ents.sort((a, b) => b.relevanz - a.relevanz).slice(0, 8).map(e => `<li><a href="#blick-dx-${esc(e.id)}">${esc(e.name)}</a><small>${esc(B.FACH[e.fach] ? B.FACH[e.fach][0] : '')}</small></li>`).join('')}</ul><div class="bx-actrow">${modes.map(([m, t], i) => `<button type="button" class="btn ${i ? 'ghost' : 'pri'}" data-mode="${m}" data-preset='${JSON.stringify({ stufe: [k] })}'>${t}</button>`).join('')}</div></section>`; };
    v.innerHTML = `<div class="wrap">${subnav('blick-semester')}<h1>Semesterorientiert lernen</h1><p class="sub">Vom Präparat zur Therapieentscheidung: Jeder Studienabschnitt hat seinen eigenen Pfad.</p>
      <div class="bx-sem">${col('vorklinik', 'Vorklinik', 'Normale Anatomie in Querschnitten, Gewebe und Blutzellen, normale Kurven. Die Grundlage, um Abweichungen zu sehen.', [['klassisch', 'Pfad starten'], ['beschreibung', 'Beschreiben üben']])}
      ${col('klinik', '5./6. Semester', 'Klassische klinische Blickdiagnosen: die Bilder, die man auf einen Blick erkennen muss.', [['klassisch', 'Pfad starten'], ['speed', 'Speed'], ['vergleich', 'Vergleich']])}
      ${col('vertiefung', '7.–10. Semester', 'Komplexe und seltene Befunde, Differenzialdiagnostik und Therapie im Fallkontext.', [['fall', 'Fälle starten'], ['ddx', 'Differenzialdiagnosen'], ['osce', 'OSCE']])}</div></div>`;
    bindModes(v);
  };

  /* ============ Fehler und Favoriten ============ */
  P.err = v => {
    const st = B.st(), err = B.errList(), due = new Set(B.dueList()), fav = Object.keys(st.fav).filter(id => B.D.byId[id]), danger = new Set(B.dangerList());
    const row = (id, extra = '') => { const i = B.D.byId[id], it = st.items[id] || {}; return `<li><img ${B.ia(i)} alt="" loading="lazy"><div><b>${esc(B.ent(i).name)}</b><span>${esc(i.ml)}${it.n ? ` · ${plural(it.n, 'Versuch', 'Versuche')}` : ''}${due.has(id) ? ' · <em class="bad">fällig</em>' : it.sr ? ` · wieder ab ${new Date(it.sr.due).toLocaleDateString('de-DE')}` : ''}${danger.has(id) ? ' · <em class="bad">gefährliche Lücke</em>' : ''}</span></div><button type="button" class="link" data-exp="${id}">Erklärung</button>${extra}</li>`; };
    v.innerHTML = `<div class="wrap">${subnav('blick-fehler')}<h1>Fehler und Favoriten</h1><p class="sub">Falsch beantwortete Bilder landen automatisch in deiner Fehlerliste und kommen nach dem Wiederholungsplan (FSRS) zurück – bis du sie zweimal in Folge richtig hast.</p>
      <div class="bx-actrow wrap0"><button type="button" class="btn pri" data-mode="fehler"${err.length ? '' : ' disabled'}>${due.size ? `${due.size} fällige wiederholen` : 'Fehler üben'}</button>${fav.length ? '<button type="button" class="btn ghost" id="fv-go">Favoriten üben</button>' : ''}<a class="btn ghost" href="#blick-export">Als Anki-Stapel exportieren</a></div>
      <div class="tabs" role="tablist"><button type="button" role="tab" aria-selected="true" data-tab="e">Fehlerliste (${err.length})</button><button type="button" role="tab" aria-selected="false" data-tab="f">Favoriten (${fav.length})</button></div>
      <div data-pane="e"><ul class="bx-rlist">${err.length ? err.map(id => row(id)).join('') : '<li class="empty">Noch keine Fehler. Gut so – oder du hast noch nicht trainiert.</li>'}</ul></div>
      <div data-pane="f" hidden><ul class="bx-rlist">${fav.length ? fav.map(id => row(id, `<button type="button" class="link" data-unfav="${id}">Entfernen</button>`)).join('') : '<li class="empty">Merke dir interessante Fälle mit ☆ in der Lösung.</li>'}</ul></div></div>`;
    bindModes(v);
    $$('[data-exp]', v).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
    $$('[data-tab]', v).forEach(b => b.onclick = () => { $$('[data-tab]', v).forEach(x => x.setAttribute('aria-selected', String(x === b))); $$('[data-pane]', v).forEach(p => p.hidden = p.dataset.pane !== b.dataset.tab); });
    $$('[data-unfav]', v).forEach(b => b.onclick = () => { B.toggleFav(b.dataset.unfav); b.closest('li').remove(); });
    const fg = $('#fv-go', v); if (fg) fg.onclick = () => B.Run.start('klassisch', { ids: fav, n: fav.length, title: 'Favoriten', format: st.settings.format });
  };

  /* ============ Anki-Export ============ */
  const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  const crc32 = u => { let c = 0xFFFFFFFF; for (let i = 0; i < u.length; i++) c = CRC[(c ^ u[i]) & 0xFF] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
  // ZIP ohne Kompression (Bilder sind schon komprimiert), Dateinamen in UTF-8
  function zip(files) {
    const enc = new TextEncoder(), parts = [], cd = []; let off = 0;
    const d = new Date(), dt = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate(), tm = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
    for (const f of files) {
      const name = enc.encode(f.name), data = f.data, crc = crc32(data);
      const h = new DataView(new ArrayBuffer(30)); h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true); h.setUint16(10, tm, true); h.setUint16(12, dt, true); h.setUint32(14, crc, true); h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, name.length, true); h.setUint16(28, 0, true);
      parts.push(new Uint8Array(h.buffer), name, data);
      const c = new DataView(new ArrayBuffer(46)); c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true); c.setUint16(10, 0, true); c.setUint16(12, tm, true); c.setUint16(14, dt, true); c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, name.length, true); c.setUint32(42, off, true);
      cd.push(new Uint8Array(c.buffer), name); off += 30 + name.length + data.length;
    }
    const cdSize = cd.reduce((a, x) => a + x.length, 0);
    const e = new DataView(new ArrayBuffer(22)); e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, cdSize, true); e.setUint32(16, off, true);
    return new Blob([...parts, ...cd, new Uint8Array(e.buffer)], { type: 'application/zip' });
  }
  const ankiBack = img => { const e = B.ent(img); return `<b>${esc(e.name)}</b><br>${esc(img.bf)}<br><br><b>Merkmale:</b><ul>${(img.mk || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul><b>Differenzialdiagnosen:</b> ${(e.ddx || []).map(d => esc(d.name)).join(', ')}<br><br><b>Merksatz:</b> ${esc(e.merksatz)}<br><br><small>${esc(img.q.nw)} · ${esc(img.q.lz)}</small>`; };
  P.exp = v => {
    const st = B.st(), fachs = Object.keys(B.FACH).filter(f => B.D.imgs.some(i => (i.fa || []).includes(f)));
    v.innerHTML = `<div class="wrap">${subnav('blick-export')}<h1>Anki-Export</h1><p class="sub">Nimm Fälle als Karteikarten mit: Bild auf der Vorderseite, Diagnose, Merkmale, Differenzialdiagnosen, Merksatz und Bildnachweis auf der Rückseite.</p>
      <fieldset class="bx-expf"><legend>Welche Fälle?</legend><div class="seg2" role="radiogroup">${[['fehler', `Fehlerliste (${B.errList().length})`], ['fav', `Favoriten (${Object.keys(st.fav).length})`], ['fach', 'Ein Fachbereich'], ['alle', `Alle (${B.D.imgs.length})`]].map(([k, l], i) => `<button type="button" role="radio" data-sel="${k}" aria-checked="${i === 0}">${l}</button>`).join('')}</div>
        <select id="ex-fach" hidden aria-label="Fachbereich">${fachs.map(f => `<option value="${f}">${esc(B.FACH[f][0])}</option>`).join('')}</select></fieldset>
      <p class="bx-avail" id="ex-n"></p><div class="bx-actrow"><button type="button" class="btn pri" id="ex-go">Anki-Paket erstellen (ZIP)</button></div><p class="bx-wait" id="ex-st" aria-live="polite"></p>
      <h2 class="bx-h2">So importierst du den Stapel</h2><ol class="bx-steps2"><li>ZIP-Datei entpacken.</li><li>Alle Bilddateien in den Medienordner deines Anki-Profils kopieren (Anki: Extras → Medien prüfen zeigt den Ordner; meist „collection.media“).</li><li>In Anki: Datei → Importieren → <b>blickdiagnosen.txt</b> wählen. Stapel, Notiztyp und Felder sind in der Datei schon festgelegt.</li><li>Fehlerhafte Fälle landen im Unterstapel „Wiederholen“, wenn du die Fehlerliste exportierst.</li></ol></div>`;
    let sel = 'fehler';
    const list = () => sel === 'fehler' ? B.errList() : sel === 'fav' ? Object.keys(st.fav).filter(id => B.D.byId[id]) : sel === 'fach' ? B.D.imgs.filter(i => (i.fa || []).includes($('#ex-fach', v).value)).map(i => i.id) : B.D.imgs.map(i => i.id);
    const upd = () => { const n = list().length; $('#ex-n', v).textContent = n ? `${plural(n, 'Karte', 'Karten')} · etwa ${Math.max(1, Math.round(n * 0.075))} MB` : 'Keine Fälle in dieser Auswahl.'; $('#ex-go', v).disabled = !n; };
    $$('[data-sel]', v).forEach(b => b.onclick = () => { sel = b.dataset.sel; $$('[data-sel]', v).forEach(x => x.setAttribute('aria-checked', String(x === b))); $('#ex-fach', v).hidden = sel !== 'fach'; upd(); });
    $('#ex-fach', v).onchange = upd; upd();
    $('#ex-go', v).onclick = async () => {
      const ids = list(), msg = $('#ex-st', v), btn = $('#ex-go', v);
      let dl = null; try { dl = window.claude && window.claude.use ? await window.claude.use('downloads') : null; } catch (e) { dl = null; }
      if (!dl) { msg.textContent = 'Speichern von Dateien ist in dieser Ansicht nicht verfügbar. Öffne den Klinik Trainer direkt in claude.ai im Browser.'; return; }
      btn.disabled = true; msg.textContent = 'Bilder werden zusammengestellt …';
      try {
        const deck = sel === 'fehler' ? 'Klinik Trainer::Blickdiagnosen::Wiederholen' : 'Klinik Trainer::Blickdiagnosen';
        const lines = ['#separator:tab', '#html:true', '#notetype:Basic', `#deck:${deck}`, '#tags column:3'];
        const files = []; const enc = new TextEncoder();
        for (let k = 0; k < ids.length; k++) {
          const img = B.D.byId[ids[k]], e = B.ent(img), fn = `kt-blick-${img.id.toLowerCase()}.webp`;
          const buf = new Uint8Array(await B.bytes(img));
          files.push({ name: fn, data: buf });
          const front = `<img src="${fn}"><br>${esc(B.frage(img))}<br><small>${esc(img.ml)}${img.pt ? ' · ' + esc(img.pt) : ''}</small>`;
          lines.push([front, ankiBack(img), ['Blickdiagnose', ...(e.faecher || []).map(f => (B.FACH[f] || [f])[0].replace(/[^\wÄÖÜäöüß]+/g, '_')), B.DIFF[img.d]].join(' ')].map(x => x.replace(/[\t\n\r]+/g, ' ')).join('\t'));
          if (k % 10 === 0) msg.textContent = `Bilder werden zusammengestellt … ${k + 1} von ${ids.length}`;
        }
        files.unshift({ name: 'blickdiagnosen.txt', data: enc.encode(lines.join('\n') + '\n') });
        files.push({ name: 'ANLEITUNG.txt', data: enc.encode('Klinik Trainer – Blickdiagnosen als Anki-Stapel\n\n1. Alle .webp-Bilder in den Medienordner deines Anki-Profils kopieren (collection.media).\n2. In Anki: Datei > Importieren > blickdiagnosen.txt.\n3. Stapel, Notiztyp (Basic) und Schlagwörter sind in der Datei festgelegt.\n\nBildnachweise stehen auf der Rückseite jeder Karte. Die Bilder stammen aus frei lizenzierten Datenbanken; die Lizenz jedes Bildes bleibt bestehen (z. B. CC BY: Namensnennung).\n') });
        msg.textContent = 'Paket wird gespeichert …';
        await dl.save({ filename: `klinik-trainer-blickdiagnosen-${sel}.zip`, data: zip(files) });
        msg.textContent = `Gespeichert: ${plural(ids.length, 'Karte', 'Karten')}.`;
      } catch (e) {
        const c = e && e.code;
        msg.textContent = c === 'declined' ? 'Speichern abgebrochen.' : c === 'extension_not_enabled' || c === 'rejected_extension' ? 'ZIP-Dateien können in dieser Ansicht nicht gespeichert werden.' : c === 'rate_limited' ? 'Gerade läuft schon ein Speichervorgang – bitte kurz warten.' : c === 'host_unavailable' ? 'Diese App kann keine Dateien speichern. Öffne den Klinik Trainer im Browser oder am Computer.' : 'Das Paket konnte nicht gespeichert werden.';
      }
      btn.disabled = false;
    };
  };

  /* ============ Bildnachweise ============ */
  P.src = v => {
    const byDb = {}; B.D.imgs.forEach(i => (byDb[i.q.db] = byDb[i.q.db] || []).push(i));
    Object.values(B.D.illus).forEach(i => (byDb[i.q.db] = byDb[i.q.db] || []).push(i));
    v.innerHTML = `<div class="wrap">${subnav('')}<h1>Bildnachweise</h1><p class="sub">Alle Bilder stammen aus frei nutzbaren medizinischen Datenbanken. Jede Quelle wurde vor der Nutzung am Original geprüft, bei „je Datei prüfen“ jedes einzelne Bild. Ursprüngliche Kamera- und Ortsdaten sind entfernt, Dateinamen neutralisiert.</p>
      <p class="hint">Bilder mit erkennbaren Gesichtsanteilen sind nicht enthalten. Bearbeitungen (z. B. eingezeichnete Befundrahmen) sind am Bild vermerkt. Keine Rechtsberatung.</p>
      ${Object.entries(byDb).sort((a, b) => b[1].length - a[1].length).map(([db, L]) => `<details class="bx-src"><summary><b>${esc(db)}</b> · ${plural(L.length, 'Bild', 'Bilder')} · ${esc([...new Set(L.map(i => i.q.lz))].join(', '))}</summary><ul>${L.map(i => `<li><span>${esc(i.ti)}</span> – ${esc(i.q.nw)}${i.q.lurl ? ` · <a href="${esc(i.q.lurl)}" target="_blank" rel="noopener">${esc(i.q.lz)}</a>` : ` · ${esc(i.q.lz)}`}${i.q.url ? ` · <a href="${esc(i.q.url)}" target="_blank" rel="noopener">Original</a>` : ''}</li>`).join('')}</ul></details>`).join('')}</div>`;
  };

  /* ============ Kachel auf „Heute“ ============ */
  // Kommt ohne die großen Bilddaten aus: Zahlen aus dem Lernstand, Bild des Tages nur, wenn die Daten schon geladen sind
  B.heuteCard = () => {
    const w = document.querySelector('#v-heute .wrap'); if (!w || w.querySelector('.bx-heute')) return;
    const st = B.st(), t = B.now(), items = Object.values(st.items);
    const due = items.filter(it => it.err && it.sr && it.sr.due <= t).length, err = items.filter(it => it.err).length;
    const tagDone = !!st.tag[B.dayKey()];
    const el = document.createElement('section'); el.className = 'bx-heute';
    el.innerHTML = `<div><h2>Blickdiagnosen</h2><p>${items.length ? `${plural(items.length, 'Bild', 'Bilder')} bearbeitet · ${due ? `<b>${due} fällig</b>` : `${err} in der Fehlerliste`} · ${tagDone ? 'Bild des Tages gelöst' : 'Bild des Tages wartet'}` : 'Echte Bilder erkennen: Röntgen, EKG, Haut, Endoskopie, Histologie.'}</p></div><div class="bx-actrow"><a class="btn pri" href="#blick">${items.length ? 'Weiter trainieren' : 'Ausprobieren'}</a>${tagDone ? '' : '<a class="btn ghost" href="#blick-tag">Bild des Tages</a>'}</div>`;
    const hello = w.querySelector('.hello'); if (hello) hello.after(el); else w.prepend(el);
  };

  /* ============ Alle Modi ============ */
  P.modi = v => {
    v.innerHTML = `<div class="wrap">${subnav('')}<h1>Alle Trainingsmodi</h1><div class="bx-more">${[...MAIN.map(([m, t, d]) => [m, t, d]), ...MORE].map(([m, t, d]) => `<button type="button" class="bx-mmini" data-mode="${m}"><b>${t}</b><small>${d}</small></button>`).join('')}</div></div>`;
    bindModes(v);
  };
})();
