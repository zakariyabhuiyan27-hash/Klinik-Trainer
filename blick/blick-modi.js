/* Klinik Trainer – Blickdiagnosen · Trainingsmodi
   Eine Sitzung (Run.S) besteht aus Aufgaben; jeder Modus baut seine Aufgaben (build) und zeigt eine Aufgabe (task).
   Ergebnisse gehen über KTB.record in Lernstand, Wiederholung und Kompetenzprofil. */
(() => {
  'use strict';
  const B = window.KTB;
  const { $, $$, esc, fmt, clamp, pct, shuffle } = B;
  const sec = ms => Math.round(ms / 100) / 10;
  const plural = (n, a, b) => `${n} ${n === 1 ? a : b}`;

  /* ============ Sitzung ============ */
  const Run = B.Run = {
    S: null, timers: [], view: null,
    start(mode, cfg = {}) {
      const M = MODES[mode]; if (!M) return;
      const S = { mode, cfg: { ...cfg }, t0: Date.now(), i: 0, res: [], pts: 0, streak: 0, best: 0, done: false };
      S.tasks = M.build(S.cfg, S) || [];
      if (!S.tasks.length) { B.toast('Für diese Auswahl gibt es noch keine passenden Bilder. Wähle weniger Filter.'); return false; }
      this.S = S; B.st().runs++;
      if (location.hash === '#blick-spiel') this.render(); else location.hash = 'blick-spiel';
      return true;
    },
    clear() { this.timers.forEach(t => { clearInterval(t); clearTimeout(t); }); this.timers = []; B.keys = null; if (this.view) { this.view.destroy(); this.view = null; } },
    quit() { this.clear(); const S = this.S; if (S && S.res.length && !S.done) { S.done = true; this.summary(); return; } this.S = null; location.hash = 'blick'; },
    render() {
      const host = $('#v-blick'); const S = this.S;
      if (!S) { location.replace('#blick'); return; }
      this.clear();
      const M = MODES[S.mode];
      host.innerHTML = `<div class="bx-run" data-mode="${S.mode}">
        <div class="bx-runbar"><button type="button" class="bx-quit" aria-label="Training beenden">✕</button>
        <div class="bx-rtitle"><b>${esc(S.cfg.title || M.name)}</b><span class="bx-rcount"></span></div>
        <div class="bx-prog" aria-hidden="true"><i></i></div><div class="bx-score" aria-live="polite"></div></div>
        <div class="bx-stage" id="bx-stage"></div></div>`;
      $('.bx-quit', host).onclick = () => this.quit();
      window.scrollTo(0, 0);
      if (S.done || S.i >= S.tasks.length) { S.done = true; this.summary(); return; }
      this.head(); this.task();
    },
    head() {
      const S = this.S, M = MODES[S.mode], n = S.tasks.length;
      const c = $('.bx-rcount'); if (c) c.textContent = S.done ? 'Auswertung' : (M.unit ? M.unit(S) : `Aufgabe ${S.i + 1} von ${n}`);
      const p = $('.bx-prog i'); if (p) p.style.width = (S.done ? 100 : S.i / n * 100) + '%';
      const sc = $('.bx-score'); if (sc) sc.innerHTML = M.score ? M.score(S) : defaultScore(S);
    },
    task() {
      const S = this.S, M = MODES[S.mode], t = S.tasks[S.i], stage = $('#bx-stage');
      const ui = {
        stage, S, t,
        frame: (img, o = {}) => {
          stage.innerHTML = `<div class="bx-task${o.wide ? ' wide' : ''}"><div class="bx-view"></div><div class="bx-panel"></div></div>`;
          const v = B.viewer($('.bx-view', stage), img, { tag: o.tag || `${S.i + 1}/${S.tasks.length}`, ...o });
          this.view = v; return { view: v, panel: $('.bx-panel', stage) };
        },
        // Ergebnis speichern und Kopfzeile aktualisieren; r wie bei KTB.record plus label (Antwort) und ok
        finish: (r) => {
          const res = { id: r.id, s: clamp(r.s), c: r.c ?? null, ms: r.ms ?? (Date.now() - ui.t0), h: r.h || 0, label: r.label || '', extra: r.extra };
          S.res[S.i] = res;
          if (r.record !== false) B.record({ id: r.id, mode: S.mode, s: res.s, c: res.c, ms: res.ms, h: res.h, comp: r.comp, a: r.label, srs: r.srs });
          if (res.s >= 0.6) { S.streak++; S.best = Math.max(S.best, S.streak); } else S.streak = 0;
          this.head(); B.announce(res.s >= 0.95 ? 'Richtig.' : res.s >= 0.6 ? 'Weitgehend richtig.' : 'Falsch.');
          return res;
        },
        nextBtn: (label = S.i + 1 < S.tasks.length ? 'Weiter' : 'Zur Auswertung') => `<button type="button" class="btn pri bx-next">${label} <span aria-hidden="true">→</span></button>`,
        bindNext: root => { $$('.bx-next', root).forEach(b => b.onclick = () => this.next()); const f = $('.bx-next', root); if (f) setTimeout(() => f.focus({ preventScroll: true }), 30); },
        timer: (fn, ms) => { const id = setInterval(fn, ms); this.timers.push(id); return id; },
        later: (fn, ms) => { const id = setTimeout(fn, ms); this.timers.push(id); return id; },
        t0: Date.now()
      };
      this.head();
      M.task(t, ui);
    },
    next() { const S = this.S; if (!S) return; this.clear(); S.i++; if (S.i >= S.tasks.length) { S.done = true; this.summary(); } else { this.head(); this.task(); window.scrollTo({ top: 0, behavior: 'smooth' }); } },
    summary() {
      const S = this.S, M = MODES[S.mode]; this.clear(); this.head();
      const stage = $('#bx-stage'); if (!stage) return;
      const done = S.res.filter(Boolean), n = done.length;
      const avg = n ? done.reduce((a, r) => a + r.s, 0) / n : 0;
      const right = done.filter(r => r.s >= 0.6).length;
      const cb = done.filter(r => r.c != null).map(r => B.cbmPts(r.s >= 0.6, r.c));
      const wrongIds = done.filter(r => r.s < 0.6 && r.id).map(r => r.id);
      stage.innerHTML = `<div class="bx-sum">
        <div class="bx-sumtop"><div class="bx-big"><b>${pct(avg)}<small>%</small></b><span>${esc(M.name)}</span></div>
        <ul class="bx-kpis"><li><b>${right}/${n}</b><span>richtig</span></li><li><b>${sec(done.reduce((a, r) => a + (r.ms || 0), 0) / Math.max(1, n) * 1)} s</b><span>pro Aufgabe</span></li>${cb.length ? `<li><b>${cb.reduce((a, x) => a + x, 0)}</b><span>Sicherheitspunkte</span></li>` : ''}<li><b>${S.best}</b><span>beste Serie</span></li></ul></div>
        ${M.summary ? M.summary(S) : ''}
        <div class="bx-sumacts"><button type="button" class="btn pri" data-again>Neue Runde</button>${wrongIds.length ? `<button type="button" class="btn ghost" data-wrong>${plural(wrongIds.length, 'Fehler', 'Fehler')} gleich wiederholen</button>` : ''}<a class="btn ghost" href="#blick">Zur Übersicht</a><a class="btn ghost" href="#blick-dashboard">Mein Dashboard</a></div>
        ${M.list === false ? '' : `<h3 class="bx-h">Alle Aufgaben</h3><ul class="bx-rlist">${S.tasks.map((t, i) => { const r = S.res[i]; const img = t.img || (t.imgs && t.imgs[0]); if (!img) return ''; return `<li class="${!r ? 'skip' : r.s >= 0.6 ? 'ok' : 'no'}"><img ${B.ia(img)} alt="" loading="lazy"><div><b>${esc(B.ent(img).name)}</b><span>${r ? (r.label ? 'Deine Antwort: ' + esc(r.label) : '') + ` · ${pct(r.s)} %` : 'nicht bearbeitet'}</span></div><button type="button" class="link" data-exp="${img.id}">Erklärung</button></li>`; }).join('')}</ul>`}
      </div>`;
      $('[data-again]', stage).onclick = () => this.start(S.mode, S.cfg);
      const w = $('[data-wrong]', stage); if (w) w.onclick = () => this.start('klassisch', { ids: wrongIds, n: wrongIds.length, format: S.cfg.format || 'mc', title: 'Fehler wiederholen' });
      $$('[data-exp]', stage).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
      M.afterSummary && M.afterSummary(S, stage);
      B.keys = e => { if (e.key === 'Enter') { $('[data-again]', stage).click(); return true; } };
    }
  };
  function defaultScore(S) { const d = S.res.filter(Boolean); const ok = d.filter(r => r.s >= 0.6).length; return `<span class="ok">✓ ${ok}</span><span class="no">✗ ${d.length - ok}</span>${S.streak >= 3 ? `<span class="streak">Serie ${S.streak}</span>` : ''}`; }

  /* ============ Gemeinsame Aufgabe: Bild + Frage + Antwort ============ */
  // Multiple Choice oder Freitext mit Hinweisen und Sicherheit; ruft onDone(s, ctx) nach der Auswertung
  function askDx(panel, img, o, onDone) {
    const st = B.st(), e = B.ent(img);
    const mc = o.format !== 'frei';
    const opts = mc ? (o.opts || B.options(img, o.n || 4)) : null;
    const withConf = o.conf !== false && st.settings.conf;
    const withHints = o.hints !== false && st.settings.hints;
    panel.innerHTML = `${o.nok ? '' : `<p class="bx-k">${esc(B.modTag(img))}${B.pt(img) && o.patient !== false ? ' · ' + esc(B.pt(img)) : ''}</p>`}
      <h2 class="${o.nok ? 'bx-q2' : 'bx-q'}">${esc(o.q || B.frage(img))}</h2>
      ${mc ? B.mcHTML(opts) : `<label class="bx-frei"><span class="sr-only">Deine Diagnose</span><input type="text" id="bx-frei" autocomplete="off" spellcheck="false" placeholder="Deine Diagnose …"></label>`}
      ${withHints ? B.hintsHTML(img) : ''}
      ${withConf ? B.confHTML() : ''}
      <div class="bx-actrow"><button type="button" class="btn pri" id="bx-check" disabled>Antwort prüfen</button>${mc ? '<span class="hint">Tasten 1–4 wählen, Enter prüft</span>' : ''}</div>
      <div class="bx-fb"></div>`;
    let picked = -1; const t0 = Date.now();
    const chk = $('#bx-check', panel);
    const conf = withConf ? B.bindConf(panel, () => upd()) : { get: () => null, key: () => false, disable() { } };
    const hints = withHints ? B.bindHints(panel, img) : { n: () => 0, disable() { } };
    const frei = $('#bx-frei', panel);
    const upd = () => { chk.disabled = mc ? picked < 0 : !frei.value.trim(); };
    if (mc) $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => { picked = i; $$('.bx-opt', panel).forEach((x, k) => x.setAttribute('aria-pressed', String(k === i))); upd(); });
    else { frei.oninput = upd; frei.onkeydown = ev => { if (ev.key === 'Enter' && !chk.disabled) { ev.preventDefault(); chk.click(); } }; setTimeout(() => frei.focus({ preventScroll: true }), 60); }
    let done = false;
    const finish = (s, ctx) => {
      if (done) return; done = true;
      const c = conf.get(); conf.disable(); hints.disable();
      const factor = B.hintFactor(hints.n()); s = s == null ? 0 : s * factor;
      const pts = B.cbmPts(s >= 0.6, c);
      onDone(s, { ...ctx, conf: c, pts, h: hints.n(), ms: Date.now() - t0, note: hints.n() ? `${plural(hints.n(), 'Hinweis', 'Hinweise')} genutzt` : '' });
    };
    chk.onclick = async () => {
      if (chk.disabled || done) return;
      if (withConf && conf.get() == null && !chk.dataset.warned) { chk.dataset.warned = '1'; B.toast('Tipp: Gib vorher an, wie sicher du bist.'); const g = $('.bx-conf', panel); g && g.classList.add('pulse'); return; }
      chk.disabled = true;
      if (mc) { B.markMC(panel, opts, picked); const o2 = opts[picked]; finish(o2.ok ? 1 : 0, { picked: o2.ok ? null : { label: o2.label, why: B.whyWrong(img, o2) }, label: o2.label, others: opts.filter(x => !x.ok && x !== o2).map(x => ({ label: x.label, why: B.whyWrong(img, x) })) }); return; }
      frei.disabled = true; const ans = frei.value.trim();
      const m = B.match(ans, e);
      if (m.s != null) {
        const pk = m.s < 0.6 ? { label: ans, why: m.ddx ? m.ddx.abgrenzung : m.other ? B.whyWrong(img, { label: B.D.E[m.other].name, ent: m.other }) : '' } : null;
        finish(m.s, { picked: pk, label: ans, note2: m.via }); return;
      }
      const fb = $('.bx-fb', panel);
      fb.innerHTML = '<p class="bx-wait">Deine Antwort wird geprüft …</p>';
      try {
        const j = await B.aiJudge(ans, e);
        fb.innerHTML = ''; finish(j.s, { picked: j.s < 0.6 ? { label: ans, why: '' } : null, label: ans, aiWhy: j.why });
      } catch (err) {
        // Ohne KI: selbst vergleichen
        fb.innerHTML = `<div class="bx-self"><p>Richtige Diagnose: <b>${esc(e.name)}</b>${(e.synonyme || []).length ? ` <span class="hint">(auch: ${esc(e.synonyme.slice(0, 4).join(', '))})</span>` : ''}</p><p>Deine Antwort: „${esc(ans)}“. Meint sie dasselbe?</p><div class="bx-actrow"><button type="button" class="btn ghost" data-self="1">Ja, gleichwertig</button><button type="button" class="btn ghost" data-self="0.5">Teilweise</button><button type="button" class="btn ghost" data-self="0">Nein</button></div></div>`;
        $$('[data-self]', fb).forEach(b => b.onclick = () => { fb.innerHTML = ''; const s = +b.dataset.self; finish(s, { picked: s < 0.6 ? { label: ans, why: '' } : null, label: ans, note: 'selbst bewertet' }); });
      }
    };
    B.keys = ev => {
      if (done) return;
      if (mc && /^[1-9]$/.test(ev.key)) { const b = $$('.bx-opt', panel)[+ev.key - 1]; if (b) { b.click(); return true; } }
      if (withConf && conf.key(ev.key)) return true;
      if (ev.key.toLowerCase() === 'h' && withHints) { const hb = $('.bx-hintbtn', panel); hb && !hb.disabled && hb.click(); return true; }
      if (ev.key === 'Enter' && !chk.disabled) { chk.click(); return true; }
    };
    if (mc) setTimeout(() => { const f = $('.bx-opt', panel); f && f.focus({ preventScroll: true }); }, 60);
    return { panel };
  }
  // Lösung unter der Frage zeigen, Weiter-Knopf, Markierung freischalten
  function showSolution(ui, img, view, panel, ctx, extraTop = '') {
    const fb = $('.bx-fb', panel) || panel;
    fb.innerHTML = `<div class="bx-nextrow">${ui.nextBtn()}</div>${extraTop}${B.solHTML(img, ctx)}<div class="bx-nextrow">${ui.nextBtn()}</div>`;
    B.bindSol(fb, img, view); ui.bindNext(fb);
    if (view && (B.hasMark(img) || img.box)) view.enableMark();
    B.keys = ev => { if (ev.key === 'Enter') { ui.S && Run.next(); return true; } if (ev.key.toLowerCase() === 'f') { B.toggleFav(img.id); B.toast(B.isFav(img.id) ? 'Als Favorit gespeichert' : 'Aus den Favoriten entfernt'); return true; } };
  }

  /* ============ Die Modi ============ */
  const pool = cfg => B.pool(cfg);
  const MODES = B.MODES = {};

  // 1 · Klassische Blickdiagnose
  MODES.klassisch = {
    name: 'Blickdiagnose', kurz: 'Ein Bild – eine Diagnose', comp: ['mu'],
    build: cfg => B.pick(pool(cfg), cfg.n || 10).map(img => ({ img, opts: cfg.format === 'frei' ? null : B.options(img, 4) })),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img);
      askDx(panel, t.img, { format: ui.S.cfg.format, opts: t.opts }, (s, ctx) => {
        ui.finish({ id: t.img.id, s, c: ctx.conf, ms: ctx.ms, h: ctx.h, label: ctx.label, comp: { mu: s } });
        showSolution(ui, t.img, view, panel, { s, ...ctx });
      });
    }
  };

  // 2 · Differenzialdiagnosen: Kandidaten einschätzen, entscheidendes Merkmal wählen
  MODES.ddx = {
    name: 'Differenzialdiagnosen', kurz: 'Ähnliche Bilder unterscheiden', comp: ['dd'],
    flt: i => (B.ent(i).ddx || []).length >= 2,
    build: cfg => B.pick(pool(cfg).filter(MODES.ddx.flt), cfg.n || 8).map(img => {
      const e = B.ent(img);
      const cands = shuffle([{ label: e.name, ok: true, ent: e.id }, ...shuffle(e.ddx).slice(0, 3).map(d => ({ label: d.id && B.D.E[d.id] ? B.D.E[d.id].name : d.name, ent: d.id, why: d.abgrenzung }))]);
      const good = shuffle(img.mk || e.merkmale).slice(0, 1).map(t => ({ t, ok: true }));
      const badPool = []; (e.ddx || []).forEach(d => { const de = d.id && B.D.E[d.id]; if (de) shuffle(de.merkmale || []).slice(0, 1).forEach(t => badPool.push({ t, ok: false, src: de.name })); });
      if (badPool.length < 3) B.D.ents.filter(o => o.fach === e.fach && o.id !== e.id).slice(0, 12).forEach(o => (o.merkmale || []).slice(0, 1).forEach(t => badPool.push({ t, ok: false, src: o.name })));
      const feats = shuffle([...good, ...shuffle(badPool).slice(0, 3)]);
      return { img, cands, feats };
    }),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img); const e = B.ent(t.img);
      panel.innerHTML = `<p class="bx-k">${esc(B.modTag(t.img))}${B.pt(t.img) ? ' · ' + esc(B.pt(t.img)) : ''}</p><h2 class="bx-q">Welche Diagnose ist am wahrscheinlichsten?</h2>
        <p class="hint">Schätze jede Kandidatin ein. Die wahrscheinlichste ist deine Diagnose.</p>
        <div class="bx-dd">${t.cands.map((c, i) => `<div class="bx-ddrow" data-i="${i}"><b>${esc(c.label)}</b><div class="seg2" role="radiogroup" aria-label="${esc(c.label)}">${['wahrscheinlich', 'möglich', 'unwahrscheinlich'].map(v => `<button type="button" role="radio" aria-checked="false" data-v="${v}">${v}</button>`).join('')}</div></div>`).join('')}</div>
        <h3 class="bx-q2">Welches Merkmal ist für deine Diagnose entscheidend?</h3>
        <div class="bx-mc small">${t.feats.map((f, i) => `<button type="button" class="bx-opt" data-f="${i}" aria-pressed="false"><span>${esc(f.t)}</span><em></em></button>`).join('')}</div>
        ${B.confHTML()}<div class="bx-actrow"><button type="button" class="btn pri" id="bx-check" disabled>Begründung prüfen</button></div><div class="bx-fb"></div>`;
      const rate = {}; let feat = -1; const chk = $('#bx-check', panel);
      const conf = B.bindConf(panel);
      const upd = () => { chk.disabled = !(Object.values(rate).includes('wahrscheinlich') && feat >= 0); };
      $$('.bx-ddrow', panel).forEach(r => $$('[data-v]', r).forEach(b => b.onclick = () => {
        const i = +r.dataset.i, v = b.dataset.v;
        if (v === 'wahrscheinlich') Object.keys(rate).forEach(k => { if (rate[k] === 'wahrscheinlich' && +k !== i) { rate[k] = 'möglich'; $$(`.bx-ddrow[data-i="${k}"] [data-v]`, panel).forEach(x => x.setAttribute('aria-checked', String(x.dataset.v === 'möglich'))); } });
        rate[i] = v; $$('[data-v]', r).forEach(x => x.setAttribute('aria-checked', String(x === b))); upd();
      }));
      $$('[data-f]', panel).forEach(b => b.onclick = () => { feat = +b.dataset.f; $$('[data-f]', panel).forEach(x => x.setAttribute('aria-pressed', String(x === b))); upd(); });
      chk.onclick = () => {
        chk.disabled = true; conf.disable(); $$('button', $('.bx-dd', panel)).forEach(b => b.disabled = true); $$('[data-f]', panel).forEach(b => b.disabled = true);
        const pick = +Object.keys(rate).find(k => rate[k] === 'wahrscheinlich'); const ok = t.cands[pick].ok;
        const fOk = t.feats[feat].ok;
        const others = t.cands.map((c, i) => [c, rate[i]]).filter(([c]) => !c.ok);
        const rateOk = others.length ? others.filter(([, v]) => v !== 'wahrscheinlich').length / others.length : 1;
        const s = (ok ? 0.6 : 0) + (fOk ? 0.25 : 0) + 0.15 * (ok ? rateOk : 0);
        $$('[data-f]', panel).forEach((b, i) => { const f = t.feats[i]; if (f.ok) { b.classList.add('ok'); b.querySelector('em').textContent = '✓'; } else if (i === feat) { b.classList.add('no'); b.querySelector('em').textContent = '✗'; } if (!f.ok && f.src) b.insertAdjacentHTML('beforeend', `<small>typisch für ${esc(f.src)}</small>`); });
        $$('.bx-ddrow', panel).forEach((r, i) => r.classList.add(t.cands[i].ok ? 'ok' : 'no'));
        const c = conf.get(), pts = B.cbmPts(ok, c);
        const res = ui.finish({ id: t.img.id, s, c, label: t.cands[pick].label, comp: { dd: s, mu: ok ? 1 : 0 } });
        const table = `<div class="bx-proc"><h4>Was spricht wofür?</h4><table class="bx-ddx"><tbody>${t.cands.map(cn => `<tr class="${cn.ok ? 'ok' : ''}"><th scope="row">${esc(cn.label)}${cn.ok ? ' <span class="tag">Diagnose</span>' : ''}</th><td>${cn.ok ? `<b>Dafür:</b> ${(t.img.mk || []).map(esc).join(' · ')}` : `<b>Dagegen:</b> ${fmt(cn.why || B.whyWrong(t.img, cn))}`}</td></tr>`).join('')}</tbody></table></div>`;
        showSolution(ui, t.img, view, panel, { s: res.s, conf: c, pts, picked: ok ? null : { label: t.cands[pick].label, why: t.cands[pick].why || B.whyWrong(t.img, t.cands[pick]) } }, table);
      };
      B.keys = ev => { if (conf.key(ev.key)) return true; if (ev.key === 'Enter' && !chk.disabled) { chk.click(); return true; } };
    }
  };

  // 3 · Speed Challenge
  const TEMPO = { ruhig: 1.5, normal: 1, turbo: 0.65 };
  MODES.speed = {
    name: 'Speed Challenge', kurz: 'Erkenne so schnell wie möglich', comp: ['mu'],
    build: cfg => B.pick(pool(cfg), cfg.n || 20).map(img => ({ img, opts: B.options(img, 4) })),
    unit: S => `Bild ${Math.min(S.i + 1, S.tasks.length)} von ${S.tasks.length}`,
    score: S => `<span class="pts">${S.pts} Punkte</span>${S.streak >= 3 ? `<span class="streak">×${mult(S.streak)} Serie ${S.streak}</span>` : ''}`,
    task(t, ui) {
      const S = ui.S, lim = (6 + 2 * t.img.d) * (TEMPO[S.cfg.tempo] || 1) * 1000;
      const { view, panel } = ui.frame(t.img, { tools: false, tag: `${S.i + 1}/${S.tasks.length}` });
      panel.innerHTML = `<div class="bx-clock" aria-hidden="true"><i></i><b></b></div><h2 class="bx-q">${esc(B.frage(t.img))}</h2>${B.mcHTML(t.opts)}<div class="bx-fb"></div>`;
      const bar = $('.bx-clock i', panel), lab = $('.bx-clock b', panel); const t0 = Date.now(); let over = false;
      const end = (i) => {
        if (over) return; over = true; Run.timers.forEach(clearInterval);
        const ms = Date.now() - t0, o = i >= 0 ? t.opts[i] : null, ok = !!(o && o.ok);
        B.markMC(panel, t.opts, i);
        let gain = 0;
        if (ok) { gain = Math.round((100 + 100 * Math.max(0, 1 - ms / lim)) * mult(S.streak + 1)); S.pts += gain; }
        ui.finish({ id: t.img.id, s: ok ? 1 : 0, ms, label: o ? o.label : '(Zeit abgelaufen)', comp: { mu: ok ? 1 : 0 } });
        $('.bx-fb', panel).innerHTML = `<p class="bx-flash ${ok ? 'good' : 'bad'}">${ok ? `+${gain} Punkte · ${sec(ms)} s` : i < 0 ? 'Zeit abgelaufen' : 'Falsch'}${ok ? '' : ` · richtig: <b>${esc(B.ent(t.img).name)}</b>`}</p>`;
        ui.later(() => Run.next(), ok ? 650 : 1500);
      };
      $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => end(i));
      ui.timer(() => { const left = Math.max(0, lim - (Date.now() - t0)); bar.style.width = (left / lim * 100) + '%'; lab.textContent = (left / 1000).toFixed(1) + ' s'; bar.parentElement.classList.toggle('low', left < lim * 0.3); if (!left) end(-1); }, 50);
      B.keys = ev => { if (/^[1-4]$/.test(ev.key)) { end(+ev.key - 1); return true; } };
      setTimeout(() => { const f = $('.bx-opt', panel); f && f.focus({ preventScroll: true }); }, 30);
    },
    summary(S) {
      const st = B.st(), key = 'speed' + S.tasks.length, d = S.res.filter(Boolean);
      const acc = d.filter(r => r.s >= 0.6).length / Math.max(1, d.length), okRes = d.filter(r => r.s >= 0.6);
      const avgOk = okRes.length ? okRes.reduce((a, r) => a + r.ms, 0) / okRes.length : 0;
      const prev = st.best[key] || {}, rec = [];
      if (S.pts > (prev.pts || 0)) { prev.pts = S.pts; rec.push('Highscore'); }
      if (acc >= 0.8 && avgOk && (!prev.ms || avgOk < prev.ms)) { prev.ms = Math.round(avgOk); rec.push('persönliche Bestzeit'); }
      prev.at = B.now(); st.best[key] = prev; B.save();
      return `<div class="bx-speed"><p class="bx-pts"><b>${S.pts}</b> Punkte</p>${rec.length ? `<p class="bx-rec">Neu: ${rec.join(' und ')}!</p>` : ''}
        <ul class="bx-kpis"><li><b>${pct(acc)} %</b><span>Trefferquote</span></li><li><b>${avgOk ? sec(avgOk) + ' s' : '–'}</b><span>Ø Zeit bis richtig</span></li><li><b>${prev.pts || 0}</b><span>Highscore (${S.tasks.length} Bilder)</span></li><li><b>${prev.ms ? sec(prev.ms) + ' s' : '–'}</b><span>Bestzeit (ab 80 % richtig)</span></li></ul></div>`;
    }
  };
  const mult = k => k >= 6 ? 2 : k >= 3 ? 1.5 : 1;

  // 4 · Experten-Modus: frei, ohne Hilfen, mit Differenzialdiagnosen und Sicherheit
  MODES.experte = {
    name: 'Experten-Modus', kurz: 'Frei diagnostizieren, ohne Hilfen', comp: ['mu', 'dd'],
    build: cfg => B.pick(pool({ ...cfg, d: cfg.d && cfg.d.length ? cfg.d : [2, 3, 4] }), cfg.n || 8).map(img => ({ img })),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img, { corner: false }); const e = B.ent(t.img);
      panel.innerHTML = `<p class="bx-k">Keine Antwortmöglichkeiten · keine Hinweise</p><h2 class="bx-q">${esc(B.frage(t.img))}</h2>
        <label class="bx-frei"><span>Deine Diagnose</span><input type="text" id="bx-dx" autocomplete="off" spellcheck="false"></label>
        <fieldset class="bx-ddin"><legend>Differenzialdiagnosen (bis zu drei)</legend>${[1, 2, 3].map(i => `<input type="text" id="bx-dd${i}" autocomplete="off" spellcheck="false" aria-label="Differenzialdiagnose ${i}">`).join('')}</fieldset>
        ${B.confHTML()}<div class="bx-actrow"><button type="button" class="btn pri" id="bx-check" disabled>Diagnose abgeben</button></div><div class="bx-fb"></div>`;
      const dx = $('#bx-dx', panel), chk = $('#bx-check', panel); const conf = B.bindConf(panel, () => upd());
      const upd = () => { chk.disabled = !dx.value.trim() || conf.get() == null; };
      dx.oninput = upd; setTimeout(() => dx.focus({ preventScroll: true }), 50);
      chk.onclick = async () => {
        chk.disabled = true; $$('input', panel).forEach(i => i.disabled = true); conf.disable();
        const ans = dx.value.trim(); let m = B.match(ans, e), aiWhy = '';
        if (m.s == null) { try { const j = await B.aiJudge(ans, e); m = { s: j.s }; aiWhy = j.why; } catch (err) { m = { s: null }; } }
        const fin = (s0, note) => {
          const dds = [1, 2, 3].map(i => $('#bx-dd' + i, panel).value.trim()).filter(Boolean);
          const hits = dds.map(d => ({ d, ok: (e.ddx || []).some(x => B.match(d, { name: x.name, synonyme: x.id && B.D.E[x.id] ? [B.D.E[x.id].name, ...(B.D.E[x.id].synonyme || [])] : [] }).s === 1) }));
          const ddS = Math.min(1, hits.filter(h => h.ok).length / Math.min(3, (e.ddx || []).length || 1));
          const s = 0.7 * s0 + 0.3 * ddS, c = conf.get();
          ui.finish({ id: t.img.id, s, c, label: ans, comp: { mu: s0, dd: ddS } });
          const top = `<div class="bx-proc"><h4>Deine Differenzialdiagnosen</h4>${hits.length ? `<ul class="bx-chk">${hits.map(h => `<li class="${h.ok ? 'ok' : 'no'}">${esc(h.d)} <small>${h.ok ? 'passt zur Liste' : 'eher nicht typisch'}</small></li>`).join('')}</ul>` : '<p class="hint">Keine genannt.</p>'}<p class="bx-small">Typische Differenzialdiagnosen: ${(e.ddx || []).map(d => esc(d.name)).join(' · ')}</p></div>`;
          showSolution(ui, t.img, view, panel, { s, conf: c, pts: B.cbmPts(s0 >= 0.6, c), picked: s0 < 0.6 ? { label: ans, why: m.ddx ? m.ddx.abgrenzung : '' } : null, aiWhy, note }, top);
        };
        if (m.s != null) return fin(m.s);
        const fb = $('.bx-fb', panel);
        fb.innerHTML = `<div class="bx-self"><p>Richtige Diagnose: <b>${esc(e.name)}</b>. Deine Antwort: „${esc(ans)}“. Meint sie dasselbe?</p><div class="bx-actrow"><button type="button" class="btn ghost" data-self="1">Ja</button><button type="button" class="btn ghost" data-self="0.5">Teilweise</button><button type="button" class="btn ghost" data-self="0">Nein</button></div></div>`;
        $$('[data-self]', fb).forEach(b => b.onclick = () => fin(+b.dataset.self, 'selbst bewertet'));
      };
      B.keys = ev => { if (conf.key(ev.key)) return true; };
    }
  };

  // 5 · Klinischer Fall: Bild als Einstieg, dann Diagnose, Diagnostik, Therapie
  MODES.fall = {
    name: 'Klinischer Fall', kurz: 'Vom Bild zur Therapie', comp: ['mu', 'ke', 'th'],
    flt: i => !!B.ent(i).fall,
    build: cfg => B.pick(pool(cfg).filter(MODES.fall.flt), cfg.n || 5).map(img => ({ img, opts: B.options(img, 4) })),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img); const e = B.ent(t.img), f = e.fall;
      const part = { dx: null, dg: null, th: null }, chosen = {};
      panel.innerHTML = `<div class="bx-case"><p class="bx-k">Patientin/Patient${B.pt(t.img) ? ': ' + esc(B.pt(t.img)) : ''}</p><h2 class="bx-q">${esc(f.leitsymptom)}</h2>
        <div class="bx-cgrid"><div><h4>Anamnese</h4><ul>${f.anamnese.map(x => `<li>${fmt(x)}</li>`).join('')}</ul></div><div><h4>Befund</h4><ul>${f.befund.map(x => `<li>${fmt(x)}</li>`).join('')}</ul></div></div></div>
        <ol class="bx-steps"><li class="on" id="st-dx"><h3>Was ist die Diagnose?</h3>${B.mcHTML(t.opts)}<div class="bx-sfb"></div></li>
        <li id="st-dg" hidden><h3>${esc(f.diagnostik.frage)}</h3>${B.mcHTML(f.diagnostik.optionen.map(o => ({ label: o.t })))}<div class="bx-sfb"></div></li>
        <li id="st-th" hidden><h3>${esc(f.therapie.frage)}</h3>${B.mcHTML(f.therapie.optionen.map(o => ({ label: o.t })))}<div class="bx-sfb"></div></li></ol><div class="bx-fb"></div>`;
      const step = (id, opts, okIdx, why, next, key) => {
        const li = $('#' + id, panel); li.hidden = false; li.classList.add('on');
        $$('.bx-opt', li).forEach((b, i) => b.onclick = () => {
          if (chosen[key] != null) return; chosen[key] = i;
          $$('.bx-opt', li).forEach((x, k) => { x.disabled = true; if (k === okIdx) { x.classList.add('ok'); x.querySelector('em').textContent = '✓'; } else if (k === i) { x.classList.add('no'); x.querySelector('em').textContent = '✗'; } });
          part[key] = i === okIdx ? 1 : 0;
          $('.bx-sfb', li).innerHTML = `<p class="bx-small ${i === okIdx ? 'good' : 'bad'}">${why(i)}</p>`;
          li.classList.remove('on'); next();
        });
        B.keys = ev => { if (/^[1-4]$/.test(ev.key)) { const b = $$('.bx-opt', li)[+ev.key - 1]; b && !b.disabled && b.click(); return true; } };
        setTimeout(() => li.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 50);
      };
      const okDx = t.opts.findIndex(o => o.ok);
      const okDg = f.diagnostik.optionen.findIndex(o => o.ok), okTh = f.therapie.optionen.findIndex(o => o.ok);
      step('st-dx', t.opts, okDx, i => i === okDx ? `Richtig: ${esc(e.name)}.` : `Falsch. ${fmt(B.whyWrong(t.img, t.opts[i]) || '')} Richtig ist: <b>${esc(e.name)}</b>.`, () =>
        step('st-dg', null, okDg, i => `${fmt(f.diagnostik.optionen[i].warum)}${i !== okDg ? ` <b>Besser:</b> ${esc(f.diagnostik.optionen[okDg].t)}. ${fmt(f.diagnostik.optionen[okDg].warum)}` : ''}`, () =>
          step('st-th', null, okTh, i => `${fmt(f.therapie.optionen[i].warum)}${i !== okTh ? ` <b>Besser:</b> ${esc(f.therapie.optionen[okTh].t)}. ${fmt(f.therapie.optionen[okTh].warum)}` : ''}`, () => {
            const s = 0.4 * part.dx + 0.3 * part.dg + 0.3 * part.th;
            ui.finish({ id: t.img.id, s, label: t.opts[chosen.dx].label, comp: { mu: part.dx, ke: part.dg, th: part.th } });
            showSolution(ui, t.img, view, panel, { s, picked: part.dx ? null : { label: t.opts[chosen.dx].label, why: B.whyWrong(t.img, t.opts[chosen.dx]) } }, `<p class="bx-small">Diagnose ${part.dx ? '✓' : '✗'} · Diagnostik ${part.dg ? '✓' : '✗'} · Therapie ${part.th ? '✓' : '✗'}</p>`);
          }, 'th'), 'dg'), 'dx');
    }
  };

  // 6 · Bildbeschreibung: erst beschreiben, dann vergleichen, dann diagnostizieren
  const BS = [['lokalisation', 'Lokalisation', 'Wo? Seite, Region, Bezug zu Strukturen'], ['morphologie', 'Morphologie', 'Was? Art, Form, Farbe, Dichte, Begrenzung'], ['verteilung', 'Verteilung', 'Einzeln, gruppiert, symmetrisch, segmental …'], ['groesse', 'Größe', 'Ausdehnung, im Verhältnis zu bekannten Strukturen'], ['besonderheiten', 'Auffälligkeiten', 'Begleitbefunde, Fremdmaterial, Besonderheiten']];
  MODES.beschreibung = {
    name: 'Bildbeschreibung', kurz: 'Erst beschreiben, dann benennen', comp: ['be', 'mu'],
    build: cfg => B.pick(pool(cfg), cfg.n || 5).map(img => ({ img, opts: B.options(img, 4) })),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img); const img = t.img;
      panel.innerHTML = `<p class="bx-k">${esc(B.modTag(img))}</p><h2 class="bx-q">Beschreibe, was du siehst – noch ohne Diagnose.</h2>
        <div class="bx-desc">${BS.map(([k, l, p]) => `<label><span>${l}</span><textarea id="ds-${k}" rows="2" placeholder="${esc(p)}"></textarea></label>`).join('')}</div>
        <div class="bx-actrow"><button type="button" class="btn pri" id="bx-cmp">Mit Expertenbeschreibung vergleichen</button></div><div class="bx-fb"></div>`;
      const mine = {};
      $('#bx-cmp', panel).onclick = async () => {
        BS.forEach(([k]) => { const a = $('#ds-' + k, panel); mine[k] = a.value.trim(); a.disabled = true; });
        $('#bx-cmp', panel).remove();
        const fb = $('.bx-fb', panel);
        fb.innerHTML = `<div class="bx-proc"><h4>Dein Abgleich</h4><p class="hint">Bewerte jede Zeile: Hast du das Wesentliche getroffen?</p>
          <table class="bx-cmp"><thead><tr><th scope="col">Merkmal</th><th scope="col">Du</th><th scope="col">Expertin/Experte</th><th scope="col">Bewertung</th></tr></thead><tbody>${BS.map(([k, l]) => `<tr data-k="${k}"><th scope="row">${l}</th><td>${esc(mine[k] || '–')}</td><td>${fmt((img.bs || {})[k] || '—')}</td><td><div class="seg2" role="radiogroup" aria-label="${l}">${[['1', 'getroffen'], ['0.5', 'teils'], ['0', 'fehlt']].map(([v, lab]) => `<button type="button" role="radio" aria-checked="false" data-v="${v}">${lab}</button>`).join('')}</div></td></tr>`).join('')}</tbody></table>
          <details class="bx-full"><summary>Vollständige Expertenbeschreibung</summary><p>${fmt(img.tx)}</p></details>
          <div class="bx-actrow"><button type="button" class="btn ghost" id="bx-ai" hidden>Von der KI bewerten lassen</button><button type="button" class="btn pri" id="bx-go" disabled>Weiter zur Diagnose</button></div></div><div class="bx-dxq"></div>`;
        const val = {};
        const upd = () => { $('#bx-go', fb).disabled = Object.keys(val).length < BS.length; };
        $$('tr[data-k]', fb).forEach(r => $$('[data-v]', r).forEach(b => b.onclick = () => { val[r.dataset.k] = +b.dataset.v; $$('[data-v]', r).forEach(x => x.setAttribute('aria-checked', String(x === b))); upd(); }));
        if (await B.ai()) {
          const ab = $('#bx-ai', fb); ab.hidden = false;
          ab.onclick = async () => {
            ab.disabled = true; ab.textContent = 'KI bewertet …';
            try {
              const j = await B.aiJSON(`Bewerte die Bildbeschreibung einer/eines Medizinstudierenden im Vergleich zur Expertenbeschreibung. Für jedes Merkmal: 1 = Wesentliches getroffen, 0.5 = teilweise, 0 = fehlt oder falsch.\nExperte: ${JSON.stringify(img.bs)}\nVolltext Experte: ${img.tx}\nStudent: ${JSON.stringify(mine)}\nAntworte nur als JSON: {"lokalisation":0|0.5|1,"morphologie":…,"verteilung":…,"groesse":…,"besonderheiten":…,"feedback":"zwei kurze Sätze auf Deutsch: was gut war, was fehlte"}`);
              BS.forEach(([k]) => { const v = [0, 0.5, 1].includes(+j[k]) ? +j[k] : 0; val[k] = v; $$(`tr[data-k="${k}"] [data-v]`, fb).forEach(x => x.setAttribute('aria-checked', String(+x.dataset.v === v))); });
              ab.insertAdjacentHTML('afterend', `<p class="bx-small"><span class="aitag">KI</span> ${esc(j.feedback || '')} Du kannst die Bewertung ändern.</p>`); ab.remove(); upd();
            } catch (err) { ab.textContent = 'KI gerade nicht erreichbar'; }
          };
        }
        $('#bx-go', fb).onclick = () => {
          $('#bx-go', fb).disabled = true; $$('[data-v]', fb).forEach(b => b.disabled = true);
          const be = BS.reduce((a, [k]) => a + (val[k] || 0), 0) / BS.length;
          const q = $('.bx-dxq', fb);
          askDx(q, img, { opts: t.opts, hints: false, patient: false, nok: true, q: 'Und jetzt: Was ist die Diagnose?' }, (s, ctx) => {
            const total = 0.6 * be + 0.4 * s;
            ui.finish({ id: img.id, s: total, c: ctx.conf, label: ctx.label, comp: { be, mu: s } });
            showSolution(ui, img, view, q, { s: total, ...ctx }, `<p class="bx-small">Beschreibung ${pct(be)} % · Diagnose ${pct(s)} %</p>`);
          });
          q.scrollIntoView({ block: 'start', behavior: 'smooth' });
        };
      };
    }
  };

  // 7 · Vergleichs-Modus: zwei bis drei Bilder zuordnen, dann Unterschiede
  function compSets(cfg) {
    let sets = B.D.verg.filter(v => v.entities.every(id => B.D.E[id] && B.D.E[id].imgs && B.D.E[id].imgs.length));
    if (cfg.setIds) sets = sets.filter(v => cfg.setIds.includes(v.id));
    if (cfg.fach) sets = sets.filter(v => v.entities.some(id => (B.D.E[id].faecher || []).includes(cfg.fach)));
    if (cfg.faecher && cfg.faecher.length) sets = sets.filter(v => v.entities.some(id => (B.D.E[id].faecher || []).some(f => cfg.faecher.includes(f))));
    return sets;
  }
  MODES.vergleich = {
    name: 'Vergleich', kurz: 'Zwei, drei Bilder nebeneinander', comp: ['dd'],
    build: cfg => shuffle(compSets(cfg)).slice(0, cfg.n || 5).map(v => ({ v, imgs: shuffle(v.entities.map(id => shuffle(B.imgsOf(id))[0])) })),
    unit: S => `Vergleich ${Math.min(S.i + 1, S.tasks.length)} von ${S.tasks.length}`,
    task(t, ui) {
      const names = t.v.entities.map(id => B.D.E[id].name);
      ui.stage.innerHTML = `<div class="bx-vgl"><h2 class="bx-q">${esc(t.v.titel)}</h2><p class="hint">Ordne jedem Bild die passende Diagnose zu. Tippe ein Bild an, um es groß zu sehen.</p>
        <div class="bx-vgrid n${t.imgs.length}">${t.imgs.map((img, i) => `<figure class="bx-vcell"><button type="button" class="bx-thumb" data-big="${i}" aria-label="Bild ${'ABC'[i]} vergrößern"><img ${B.ia(img)} alt="" loading="lazy"></button><figcaption><b>Bild ${'ABC'[i]}</b><label class="sr-only" for="vs${i}">Diagnose für Bild ${'ABC'[i]}</label><select id="vs${i}"><option value="">Diagnose wählen …</option>${names.map((n, k) => `<option value="${k}">${esc(n)}</option>`).join('')}</select><span class="bx-vres"></span></figcaption></figure>`).join('')}</div>
        <div class="bx-actrow"><button type="button" class="btn pri" id="bx-check" disabled>Zuordnung prüfen</button></div><div class="bx-fb"></div></div>`;
      const sels = $$('select', ui.stage), chk = $('#bx-check', ui.stage);
      sels.forEach(s => s.onchange = () => { chk.disabled = sels.some(x => x.value === ''); });
      $$('[data-big]', ui.stage).forEach(b => b.onclick = () => { const img = t.imgs[+b.dataset.big]; const body = B.dialog('Bild ' + 'ABC'[+b.dataset.big], '<div class="bx-dview"></div>', 'wide'); B.viewer($('.bx-dview', body), img, { tag: 'Bild ' + 'ABC'[+b.dataset.big] }); });
      chk.onclick = () => {
        chk.disabled = true; sels.forEach(s => s.disabled = true);
        let ok = 0;
        t.imgs.forEach((img, i) => { const right = t.v.entities.indexOf(img.e); const good = +sels[i].value === right; ok += good ? 1 : 0; const r = $$('.bx-vres', ui.stage)[i]; r.innerHTML = good ? '<b class="good">✓ richtig</b>' : `<b class="bad">✗</b> richtig: ${esc(names[right])}`; r.parentElement.parentElement.classList.add(good ? 'ok' : 'no'); });
        const s = ok / t.imgs.length;
        t.imgs.forEach((img, i) => B.record({ id: img.id, mode: 'vergleich', s: +sels[i].value === t.v.entities.indexOf(img.e) ? 1 : 0, comp: { dd: +sels[i].value === t.v.entities.indexOf(img.e) ? 1 : 0 } }));
        ui.finish({ id: t.imgs[0].id, s, label: `${ok}/${t.imgs.length} richtig zugeordnet`, record: false });
        $('.bx-fb', ui.stage).innerHTML = `<div class="bx-proc"><h4>Gemeinsamkeiten und Unterschiede</h4><div class="scroll"><table class="bx-vtab"><thead><tr><th scope="col">Merkmal</th>${t.v.entities.map(id => `<th scope="col">${esc(B.D.E[id].name)}</th>`).join('')}</tr></thead><tbody>${t.v.merkmale.map(m => `<tr><th scope="row">${esc(m.merkmal)}</th>${t.v.entities.map(id => `<td>${fmt(m.werte[id] || '–')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
          <p class="bx-tip"><b>Entscheidend:</b> ${fmt(t.v.fazit)}</p><p class="bx-small">${t.imgs.map((img, i) => `Bild ${'ABC'[i]}: <button type="button" class="link" data-exp="${img.id}">${esc(B.ent(img).name)} – Erklärung</button>`).join(' ')}</p></div><div class="bx-nextrow">${ui.nextBtn()}</div>`;
        $$('[data-exp]', ui.stage).forEach(b => b.onclick = () => B.explain(b.dataset.exp));
        ui.bindNext(ui.stage);
        B.keys = ev => { if (ev.key === 'Enter') { Run.next(); return true; } };
      };
    }
  };

  // 8 · Prüfungssimulation: keine Auflösung, Gesamtzeit, Auswertung am Ende
  MODES.pruefung = {
    name: 'Prüfungssimulation', kurz: 'Teste dein Wissen', comp: ['mu'],
    build: (cfg, S) => { S.limit = (cfg.n || 20) * (cfg.format === 'frei' ? 60 : 45) * 1000; return B.pick(pool(cfg), cfg.n || 20).map(img => ({ img, opts: cfg.format === 'frei' ? null : B.options(img, 5) })); },
    score: S => { const left = Math.max(0, S.limit - (Date.now() - S.t0)); return `<span class="bx-exam ${left < 60000 ? 'low' : ''}">⏱ ${Math.floor(left / 60000)}:${String(Math.floor(left / 1000) % 60).padStart(2, '0')}</span>`; },
    task(t, ui) {
      const S = ui.S; const { panel } = ui.frame(t.img);
      const mc = S.cfg.format !== 'frei';
      panel.innerHTML = `<p class="bx-k">Prüfung · ohne Rückmeldung</p><h2 class="bx-q">${esc(B.frage(t.img))}</h2>${mc ? B.mcHTML(t.opts) : '<label class="bx-frei"><span class="sr-only">Deine Diagnose</span><input type="text" id="bx-frei" autocomplete="off" spellcheck="false" placeholder="Deine Diagnose …"></label>'}${B.confHTML()}<div class="bx-actrow"><button type="button" class="btn pri" id="bx-check" disabled>Speichern und weiter</button><button type="button" class="btn ghost" id="bx-skip">Überspringen</button></div>`;
      let picked = -1; const chk = $('#bx-check', panel), conf = B.bindConf(panel), fr = $('#bx-frei', panel);
      if (mc) $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => { picked = i; $$('.bx-opt', panel).forEach((x, k) => x.setAttribute('aria-pressed', String(k === i))); chk.disabled = false; });
      else { fr.oninput = () => chk.disabled = !fr.value.trim(); fr.onkeydown = ev => { if (ev.key === 'Enter' && !chk.disabled) chk.click(); }; setTimeout(() => fr.focus({ preventScroll: true }), 50); }
      const save = (skip) => {
        const c = conf.get();
        if (skip) { ui.finish({ id: t.img.id, s: 0, c: null, label: '(übersprungen)' }); return Run.next(); }
        if (mc) { const o = t.opts[picked]; ui.finish({ id: t.img.id, s: o.ok ? 1 : 0, c, label: o.label, comp: { mu: o.ok ? 1 : 0 }, extra: { why: o.ok ? '' : B.whyWrong(t.img, o) } }); return Run.next(); }
        const ans = fr.value.trim(), m = B.match(ans, B.ent(t.img));
        if (m.s == null) { S.res[S.i] = { id: t.img.id, s: 0, c, label: ans, open: true, ms: Date.now() - ui.t0 }; return Run.next(); }
        ui.finish({ id: t.img.id, s: m.s, c, label: ans, comp: { mu: m.s } }); Run.next();
      };
      chk.onclick = () => save(false); $('#bx-skip', panel).onclick = () => save(true);
      ui.timer(() => { Run.head(); if (Date.now() - S.t0 > S.limit) { B.toast('Die Zeit ist um.'); S.done = true; Run.summary(); } }, 1000);
      B.keys = ev => { if (mc && /^[1-5]$/.test(ev.key)) { const b = $$('.bx-opt', panel)[+ev.key - 1]; b && b.click(); return true; } if (conf.key(ev.key)) return true; if (ev.key === 'Enter' && !chk.disabled) { chk.click(); return true; } };
    },
    summary(S) {
      const by = {}; S.tasks.forEach((t, i) => { const r = S.res[i]; const f = B.ent(t.img).fach; const o = by[f] || (by[f] = { n: 0, s: 0 }); o.n++; o.s += r ? r.s : 0; });
      const open = S.res.filter(r => r && r.open);
      const total = S.tasks.reduce((a, t, i) => a + (S.res[i] ? S.res[i].s : 0), 0) / S.tasks.length;
      return `<p class="bx-pass ${total >= 0.6 ? 'good' : 'bad'}">${total >= 0.6 ? 'Bestanden' : 'Noch nicht bestanden'} · ${pct(total)} % von ${S.tasks.length} Aufgaben (Bestehensgrenze wie im Staatsexamen: 60 %)</p>
        ${open.length ? `<div class="bx-open"><h3 class="bx-h">Bitte selbst bewerten (${open.length})</h3><p class="hint">Diese Freitexte konnte der Trainer nicht eindeutig zuordnen.</p><ul class="bx-rlist">${open.map(r => { const img = B.D.byId[r.id]; return `<li data-open="${r.id}"><div><b>„${esc(r.label)}“</b><span>Richtig wäre: ${esc(B.ent(img).name)}</span></div><span class="seg2">${[['1', 'gleichwertig'], ['0.5', 'teilweise'], ['0', 'falsch']].map(([v, l]) => `<button type="button" data-ov="${v}">${l}</button>`).join('')}</span></li>`; }).join('')}</ul></div>` : ''}
        <h3 class="bx-h">Nach Fachbereich</h3><ul class="bx-bars">${Object.entries(by).sort((a, b) => b[1].n - a[1].n).map(([f, o]) => `<li><span>${esc((B.FACH[f] || [f])[0])}</span><div class="bar"><i class="${o.s / o.n >= 0.6 ? 'ok' : 'low'}" style="width:${pct(o.s / o.n)}%"></i></div><b>${pct(o.s / o.n)} %</b></li>`).join('')}</ul>`;
    },
    afterSummary(S, stage) {
      $$('[data-open]', stage).forEach(li => $$('[data-ov]', li).forEach(b => b.onclick = () => {
        const r = S.res.find(x => x && x.id === li.dataset.open); if (!r || !r.open) return;
        r.open = false; r.s = +b.dataset.ov; B.record({ id: r.id, mode: 'pruefung', s: r.s, c: r.c, a: r.label, comp: { mu: r.s } });
        li.innerHTML = `<div><b>„${esc(r.label)}“</b><span>bewertet: ${pct(r.s)} %</span></div>`;
      }));
    }
  };

  // 9 · Progressive Reveal: je früher erkannt, desto mehr Punkte
  MODES.reveal = {
    name: 'Progressive Reveal', kurz: 'Erkenne es, bevor es scharf ist', comp: ['mu'],
    flt: i => !/EKG|EEG|Polysomnographie|Phonokardiogramm/.test(i.bt),
    build: cfg => B.pick(pool(cfg).filter(MODES.reveal.flt), cfg.n || 8).map(img => ({ img, opts: B.options(img, 6) })),
    score: S => `<span class="pts">${S.pts} Punkte</span>`,
    task(t, ui) {
      const S = ui.S; const { view, panel } = ui.frame(t.img, { tools: false });
      let step = 0, done = false; view.reveal(0);
      panel.innerHTML = `<p class="bx-k">Stufe <b id="rv-st">1</b> von 5 · jetzt erkannt: <b id="rv-pt">5</b> Punkte</p><h2 class="bx-q">${esc(B.frage(t.img))}</h2>${B.mcHTML(t.opts)}<div class="bx-actrow"><button type="button" class="btn ghost" id="rv-more">Mehr aufdecken</button></div><div class="bx-fb"></div>`;
      const upd = () => { $('#rv-st', panel).textContent = step + 1; $('#rv-pt', panel).textContent = Math.max(1, 5 - step); };
      const more = () => { if (step >= 4) return; step++; view.reveal(step); upd(); if (step >= 4) $('#rv-more', panel).disabled = true; };
      const end = ok => {
        done = true; view.revealDone(); B.markMC(panel, t.opts, -1);
        const gain = ok ? Math.max(1, 5 - step) : 0; S.pts += gain;
        ui.finish({ id: t.img.id, s: gain / 5 >= 0.6 ? gain / 5 : ok ? 0.6 : 0, label: ok ? `bei Stufe ${step + 1} erkannt` : 'nicht erkannt', comp: { mu: ok ? 1 : 0 } });
        showSolution(ui, t.img, view, panel, { s: ok ? 1 : 0, note: ok ? `Erkannt bei Stufe ${step + 1}: +${gain} Punkte` : '' });
      };
      $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => {
        if (done) return; const o = t.opts[i];
        if (o.ok) { b.classList.add('ok'); end(true); return; }
        b.classList.add('no'); b.disabled = true; b.querySelector('em').textContent = '✗'; S.pts = Math.max(0, S.pts - 1); Run.head();
        if (step >= 4) end(false); else more();
      });
      $('#rv-more', panel).onclick = more;
      B.keys = ev => { if (/^[1-6]$/.test(ev.key)) { const b = $$('.bx-opt', panel)[+ev.key - 1]; b && !b.disabled && b.click(); return true; } if (ev.key === ' ' || ev.key.toLowerCase() === 'm') { more(); return true; } };
    },
    summary(S) { const st = B.st(); const prev = (st.best.reveal || {}).pts || 0; const rec = S.pts > prev; if (rec) { st.best.reveal = { pts: S.pts, n: S.tasks.length, at: B.now() }; B.save(); } return `<p class="bx-pts"><b>${S.pts}</b> Punkte${rec ? ' · neuer Rekord!' : ` · Rekord ${prev}`}</p>`; }
  };

  // 10 · Find the Odd One Out
  MODES.oddone = {
    name: 'Odd One Out', kurz: 'Welches Bild gehört nicht dazu?', comp: ['dd', 'mo'],
    build: cfg => {
      const ok = B.D.ents.filter(e => (e.imgs || []).length >= 3 && (!cfg.fach || (e.faecher || []).includes(cfg.fach)) && (!(cfg.faecher || []).length || (e.faecher || []).some(f => cfg.faecher.includes(f))));
      return shuffle(ok).slice(0, cfg.n || 6).map(e => {
        const cand = (e.ddx || []).map(d => d.id).filter(id => id && B.D.E[id] && B.D.E[id].imgs && B.D.E[id].imgs.length);
        const alt = cand.length ? B.D.E[shuffle(cand)[0]] : shuffle(B.D.ents.filter(o => o.id !== e.id && o.gruppe === e.gruppe && o.imgs && o.imgs.length))[0] || shuffle(B.D.ents.filter(o => o.id !== e.id && o.fach === e.fach && o.imgs && o.imgs.length))[0];
        if (!alt) return null;
        const three = shuffle(B.imgsOf(e.id)).slice(0, 3), odd = shuffle(B.imgsOf(alt.id))[0];
        return { e, alt, odd, imgs: shuffle([...three, odd]), img: odd };
      }).filter(Boolean);
    },
    task(t, ui) {
      ui.stage.innerHTML = `<div class="bx-odd"><h2 class="bx-q">Drei Bilder zeigen dieselbe Diagnose. Welches gehört nicht dazu?</h2><p class="hint">Tippe ein Bild an. Mit „Groß“ siehst du es im Detail.</p>
        <div class="bx-ogrid">${t.imgs.map((img, i) => `<figure class="bx-ocell"><button type="button" class="bx-thumb" data-o="${i}" aria-label="Bild ${i + 1} wählen"><img ${B.ia(img)} alt="" loading="lazy"><span class="bx-onum">${i + 1}</span></button><figcaption><button type="button" class="link" data-big="${i}">Groß ansehen</button><span class="bx-ores"></span></figcaption></figure>`).join('')}</div><div class="bx-fb"></div></div>`;
      $$('[data-big]', ui.stage).forEach(b => b.onclick = () => { const body = B.dialog('Bild ' + (+b.dataset.big + 1), '<div class="bx-dview"></div>', 'wide'); B.viewer($('.bx-dview', body), t.imgs[+b.dataset.big], { tag: 'Bild ' + (+b.dataset.big + 1) }); });
      let done = false;
      const pick = i => {
        if (done) return; done = true; const img = t.imgs[i], ok = img === t.odd;
        $$('.bx-ocell', ui.stage).forEach((c, k) => { const m = t.imgs[k]; c.classList.add(m === t.odd ? 'odd' : 'same'); if (k === i) c.classList.add('picked'); $('.bx-ores', c).textContent = B.ent(m).name; $('.bx-thumb', c).disabled = true; });
        ui.finish({ id: t.odd.id, s: ok ? 1 : 0, label: ok ? 'richtig erkannt' : 'falsches Bild gewählt', comp: { dd: ok ? 1 : 0, mo: ok ? 1 : 0 }, srs: false });
        const back = (t.e.ddx || []).find(d => d.id === t.alt.id);
        $('.bx-fb', ui.stage).innerHTML = `<div class="bx-verdict ${ok ? 'good' : 'bad'}"><b>${ok ? 'Richtig erkannt' : 'Nicht ganz'}</b></div><div class="bx-proc"><p><b>Drei Bilder zeigen ${esc(t.e.name)}:</b> ${fmt(t.e.kurzbild)}</p><p><b>Das vierte zeigt ${esc(t.alt.name)}:</b> ${fmt(t.alt.kurzbild)}</p>${back ? `<p class="bx-tip"><b>Unterscheidung:</b> ${fmt(back.abgrenzung)}</p>` : ''}<p class="bx-small"><button type="button" class="link" data-exp="${t.odd.id}">Erklärung zum vierten Bild</button> <button type="button" class="link" data-exp="${t.imgs.find(x => x !== t.odd).id}">Erklärung: ${esc(t.e.name)}</button></p></div><div class="bx-nextrow">${ui.nextBtn()}</div>`;
        $$('[data-exp]', ui.stage).forEach(b => b.onclick = () => B.explain(b.dataset.exp)); ui.bindNext(ui.stage);
        B.keys = ev => { if (ev.key === 'Enter') { Run.next(); return true; } };
      };
      $$('[data-o]', ui.stage).forEach(b => b.onclick = () => pick(+b.dataset.o));
      B.keys = ev => { if (/^[1-4]$/.test(ev.key)) { pick(+ev.key - 1); return true; } };
    }
  };

  // 11 · Diagnose-Duell: zwei Personen an einem Gerät
  MODES.duell = {
    name: 'Diagnose-Duell', kurz: 'Zwei Spieler, ein Bild', comp: [], list: false,
    flt: i => i.d <= 3,
    build: (cfg, S) => { S.duo = [{ n: cfg.p1 || 'Spieler 1', p: 0 }, { n: cfg.p2 || 'Spieler 2', p: 0 }]; return B.pick(pool(cfg).filter(MODES.duell.flt), cfg.n || 10).map(img => ({ img, opts: B.options(img, 4) })); },
    unit: S => `Runde ${Math.min(S.i + 1, S.tasks.length)} von ${S.tasks.length}`,
    score: S => S.duo ? `<span class="bx-duo">${esc(S.duo[0].n)} <b>${S.duo[0].p}</b> : <b>${S.duo[1].p}</b> ${esc(S.duo[1].n)}</span>` : '',
    task(t, ui) {
      const S = ui.S; const { view, panel } = ui.frame(t.img, { tools: false, wide: true });
      const keys = [['1', '2', '3', '4'], ['7', '8', '9', '0']];
      panel.innerHTML = `<h2 class="bx-q">${esc(B.frage(t.img))}</h2><div class="bx-pads">${S.duo.map((p, k) => `<div class="bx-pad" data-p="${k}"><p><b>${esc(p.n)}</b> <span class="hint">Tasten ${keys[k].join(' ')}</span></p>${t.opts.map((o, i) => `<button type="button" class="bx-opt" data-i="${i}"><kbd>${keys[k][i]}</kbd><span>${esc(o.label)}</span><em></em></button>`).join('')}</div>`).join('')}</div><div class="bx-clock" aria-hidden="true"><i></i><b></b></div><div class="bx-fb"></div>`;
      const lock = [false, false]; let over = false; const t0 = Date.now(), lim = 20000;
      const end = (win) => {
        if (over) return; over = true; Run.timers.forEach(clearInterval);
        $$('.bx-pad', panel).forEach(pd => $$('.bx-opt', pd).forEach((b, i) => { b.disabled = true; if (t.opts[i].ok) b.classList.add('ok'); }));
        if (win != null) S.duo[win].p++;
        ui.finish({ id: t.img.id, s: win != null ? 1 : 0, label: win != null ? S.duo[win].n + ' war schneller' : 'kein Punkt', record: false });
        $('.bx-fb', panel).innerHTML = `<p class="bx-flash ${win != null ? 'good' : 'bad'}">${win != null ? `Punkt für <b>${esc(S.duo[win].n)}</b> · ${sec(Date.now() - t0)} s` : 'Kein Punkt in dieser Runde'} · Diagnose: <b>${esc(B.ent(t.img).name)}</b></p><div class="bx-nextrow">${ui.nextBtn(S.i + 1 < S.tasks.length ? 'Nächste Runde' : 'Ergebnis')}</div><details class="bx-full"><summary>Erklärung ansehen</summary>${B.solHTML(t.img)}</details>`;
        ui.bindNext(panel); B.bindSol(panel, t.img, view);
        B.keys = ev => { if (ev.key === 'Enter') { Run.next(); return true; } };
      };
      const press = (k, i) => {
        if (over || lock[k]) return; const b = $$(`.bx-pad[data-p="${k}"] .bx-opt`, panel)[i];
        if (t.opts[i].ok) { b.classList.add('ok'); end(k); return; }
        lock[k] = true; b.classList.add('no'); $(`.bx-pad[data-p="${k}"]`, panel).classList.add('locked');
        if (lock[0] && lock[1]) end(null);
      };
      $$('.bx-pad', panel).forEach(pd => $$('.bx-opt', pd).forEach(b => b.onclick = () => press(+pd.dataset.p, +b.dataset.i)));
      const bar = $('.bx-clock i', panel), lab = $('.bx-clock b', panel);
      ui.timer(() => { const left = Math.max(0, lim - (Date.now() - t0)); bar.style.width = left / lim * 100 + '%'; lab.textContent = Math.ceil(left / 1000) + ' s'; if (!left) end(null); }, 100);
      B.keys = ev => { const a = keys[0].indexOf(ev.key), c = keys[1].indexOf(ev.key); if (a >= 0) { press(0, a); return true; } if (c >= 0) { press(1, c); return true; } };
    },
    summary(S) { const [a, b] = S.duo; return `<p class="bx-pts">${a.p === b.p ? 'Unentschieden' : `<b>${esc(a.p > b.p ? a.n : b.n)}</b> gewinnt`} · ${esc(a.n)} ${a.p} : ${b.p} ${esc(b.n)}</p>`; }
  };

  // 12 · Fehlerdetektiv: Stimmt der Befund?
  MODES.detektiv = {
    name: 'Fehlerdetektiv', kurz: 'Finde die falsche Diagnose', comp: ['dd'],
    build: cfg => B.pick(pool(cfg), cfg.n || 8).map(img => {
      const e = B.ent(img); const wrongs = B.options(img, 4).filter(o => !o.ok);
      const truth = Math.random() < 0.3 || !wrongs.length;
      return { img, claim: truth ? { label: e.name, ok: true } : wrongs[0], opts: B.options(img, 4) };
    }),
    task(t, ui) {
      const { view, panel } = ui.frame(t.img); const e = B.ent(t.img);
      panel.innerHTML = `<div class="bx-report"><p class="bx-k">Vorläufiger Befund</p><p class="bx-claim">${esc(t.claim.label)}</p><p class="hint">Eine Kollegin hat diesen Befund diktiert. Stimmt er?</p></div>
        <div class="bx-actrow"><button type="button" class="btn ghost" data-v="1">Stimmt</button><button type="button" class="btn ghost" data-v="0">Stimmt nicht</button></div><div class="bx-step2"></div><div class="bx-fb"></div>`;
      let done = false;
      const final = (verdictOk, dxOk, pickedLabel) => {
        done = true; const s = t.claim.ok ? (verdictOk ? 1 : 0) : (verdictOk ? 0.5 : 0) + (dxOk ? 0.5 : 0);
        ui.finish({ id: t.img.id, s, label: pickedLabel || (verdictOk ? 'richtig beurteilt' : 'falsch beurteilt'), comp: { dd: s } });
        const top = `<div class="bx-proc"><p>${t.claim.ok ? `Der Befund <b>stimmte</b>: ${esc(e.name)}.` : `Der Befund war <b>falsch</b>: Nicht „${esc(t.claim.label)}“, sondern <b>${esc(e.name)}</b>.`}</p>${t.claim.ok ? '' : `<p class="bx-tip"><b>Warum nicht ${esc(t.claim.label)}?</b> ${fmt(B.whyWrong(t.img, t.claim))}</p>`}</div>`;
        showSolution(ui, t.img, view, panel, { s }, top);
      };
      $$('[data-v]', panel).forEach(b => b.onclick = () => {
        if (done) return; $$('[data-v]', panel).forEach(x => { x.disabled = true; x.setAttribute('aria-pressed', String(x === b)); });
        const saysTrue = b.dataset.v === '1', verdictOk = saysTrue === !!t.claim.ok;
        if (saysTrue || t.claim.ok) return final(verdictOk, false);
        const s2 = $('.bx-step2', panel);
        s2.innerHTML = `<h3 class="bx-q2">Gut erkannt? Was liegt tatsächlich vor?</h3>${B.mcHTML(t.opts)}`;
        $$('.bx-opt', s2).forEach((x, i) => x.onclick = () => { B.markMC(s2, t.opts, i); final(true, t.opts[i].ok, t.opts[i].label); });
        B.keys = ev => { if (/^[1-4]$/.test(ev.key)) { const x = $$('.bx-opt', s2)[+ev.key - 1]; x && !x.disabled && x.click(); return true; } };
      });
      B.keys = ev => { if (ev.key.toLowerCase() === 'j') { $('[data-v="1"]', panel).click(); return true; } if (ev.key.toLowerCase() === 'n') { $('[data-v="0"]', panel).click(); return true; } };
    }
  };

  // 13 · Hinweiskette: „Was ist die wahrscheinlichste Diagnose?“
  MODES.kette = {
    name: 'Hinweiskette', kurz: 'Hinweis für Hinweis zur Diagnose', comp: ['ke', 'mu'],
    flt: i => !!B.ent(i).fall,
    build: cfg => B.pick(pool(cfg).filter(MODES.kette.flt), cfg.n || 6).map(img => ({ img, opts: B.options(img, 6) })),
    task(t, ui) {
      const e = B.ent(t.img), f = e.fall;
      const clues = [['Patient', `${B.pt(t.img) ? B.pt(t.img) + ' · ' : ''}${f.leitsymptom}`], ['Anamnese', f.anamnese.join(' · ')], ['Befund', f.befund.join(' · ')], ['Bild', null], ['Bildmerkmal', (t.img.mk || [])[0] || e.merkmale[0]]];
      ui.stage.innerHTML = `<div class="bx-task"><div class="bx-view"><div class="bx-veil"><p>Das Bild erscheint mit Hinweis 4.</p></div></div><div class="bx-panel"><h2 class="bx-q">Was ist die wahrscheinlichste Diagnose?</h2><ol class="bx-clues"></ol>${B.mcHTML(t.opts)}<div class="bx-actrow"><button type="button" class="btn pri" id="kt-next" disabled>Nächster Hinweis</button></div><p class="hint">Du kannst deine Einschätzung nach jedem Hinweis ändern. Je früher du richtig liegst und dabei bleibst, desto mehr Punkte.</p><div class="bx-fb"></div></div></div>`;
      const panel = $('.bx-panel', ui.stage), list = $('.bx-clues', panel), btn = $('#kt-next', panel); let k = -1, cur = -1, view = null; const hist = [];
      const show = () => {
        k++; const [lab, txt] = clues[k];
        if (txt == null) { view = B.viewer($('.bx-view', ui.stage), t.img, { tag: 'Hinweis 4' }); Run.view = view; list.insertAdjacentHTML('beforeend', `<li><b>${lab}:</b> jetzt sichtbar</li>`); }
        else list.insertAdjacentHTML('beforeend', `<li><b>${lab}:</b> ${fmt(txt)}</li>`);
        btn.textContent = k >= clues.length - 1 ? 'Endgültig festlegen' : 'Nächster Hinweis'; btn.disabled = cur < 0;
      };
      $$('.bx-opt', panel).forEach((b, i) => b.onclick = () => { cur = i; $$('.bx-opt', panel).forEach((x, j) => x.setAttribute('aria-pressed', String(j === i))); btn.disabled = false; });
      btn.onclick = () => {
        hist[k] = cur;
        if (k < clues.length - 1) { show(); return; }
        btn.disabled = true; B.markMC(panel, t.opts, cur);
        // Erster Hinweis, ab dem die Wahl bis zum Ende richtig blieb
        let from = clues.length; for (let j = hist.length - 1; j >= 0; j--) { if (t.opts[hist[j]].ok) from = j; else break; }
        const s = from < clues.length ? (clues.length - from) / clues.length : 0;
        ui.finish({ id: t.img.id, s: s > 0 ? Math.max(0.6, s) : 0, label: t.opts[cur].label, comp: { ke: s, mu: t.opts[cur].ok ? 1 : 0 } });
        const tl = `<div class="bx-proc"><h4>Deine Einschätzung im Verlauf</h4><ol class="bx-tl">${hist.map((h, j) => `<li class="${t.opts[h].ok ? 'ok' : 'no'}"><b>${clues[j][0]}</b><span>${esc(t.opts[h].label)}</span></li>`).join('')}</ol><p class="bx-small">${from < clues.length ? `Richtig ab Hinweis ${from + 1}: ${clues.length - from} von ${clues.length} Punkten.` : 'Am Ende nicht richtig.'}</p></div>`;
        showSolution(ui, t.img, view, panel, { s: t.opts[cur].ok ? 1 : 0, picked: t.opts[cur].ok ? null : { label: t.opts[cur].label, why: B.whyWrong(t.img, t.opts[cur]) } }, tl);
      };
      show();
      B.keys = ev => { if (/^[1-6]$/.test(ev.key)) { const b = $$('.bx-opt', panel)[+ev.key - 1]; b && !b.disabled && b.click(); return true; } if (ev.key === 'Enter' && !btn.disabled) { btn.click(); return true; } };
    }
  };

  // 14 · Befund lokalisieren (Bild-Markierung)
  MODES.lokalisieren = {
    name: 'Befund lokalisieren', kurz: 'Markiere, wo der Befund liegt', comp: ['mo', 'mu'],
    flt: i => !!i.box,
    build: cfg => B.pick(pool(cfg).filter(MODES.lokalisieren.flt), cfg.n || 8).map(img => ({ img, opts: B.options(img, 4) })),
    task(t, ui) {
      let pin = null;
      const { view, panel } = ui.frame(t.img, { pin: true, onPin: p => { pin = p; btn.disabled = false; } });
      panel.innerHTML = `<p class="bx-k">${esc(B.modTag(t.img))}${B.pt(t.img) ? ' · ' + esc(B.pt(t.img)) : ''}</p><h2 class="bx-q">Wo liegt der auffällige Befund?</h2><p class="hint">Tippe ins Bild, um deine Markierung zu setzen. Zoomen geht mit den Werkzeugen oder zwei Fingern.</p><div class="bx-actrow"><button type="button" class="btn pri" id="lk-ok" disabled>Markierung prüfen</button></div><div class="bx-step2"></div><div class="bx-fb"></div>`;
      const btn = $('#lk-ok', panel);
      btn.onclick = () => {
        btn.disabled = true; view.setPinMode(false);
        const [x, y, w, h] = t.img.box, m = 0.04;
        const inside = pin.x >= x - m && pin.x <= x + w + m && pin.y >= y - m && pin.y <= y + h + m;
        const dist = Math.hypot(Math.max(0, x - pin.x, pin.x - x - w), Math.max(0, y - pin.y, pin.y - y - h));
        const mo = inside ? 1 : clamp(1 - dist / 0.25);
        view.showBox(true); view.enableMark();
        const s2 = $('.bx-step2', panel);
        s2.innerHTML = `<p class="bx-flash ${inside ? 'good' : mo > 0.4 ? 'mid' : 'bad'}">${inside ? 'Treffer: Deine Markierung liegt im Befund.' : mo > 0.4 ? 'Knapp daneben.' : 'Der Befund liegt woanders (blauer Rahmen).'}</p>`;
        const q = document.createElement('div'); s2.appendChild(q);
        askDx(q, t.img, { opts: t.opts, hints: false, patient: false, nok: true, q: 'Und welche Diagnose passt?' }, (s, ctx) => {
          const total = 0.5 * mo + 0.5 * s;
          ui.finish({ id: t.img.id, s: total, c: ctx.conf, label: ctx.label, comp: { mo, mu: s } });
          showSolution(ui, t.img, view, q, { s: total, ...ctx }, `<p class="bx-small">Lokalisation ${pct(mo)} % · Diagnose ${pct(s)} %</p>`);
        });
      };
    }
  };

  // 15 · OSCE: mündlich erklären (Diktat), Bewertungsbogen, KI-Auswertung wenn verfügbar
  const OSCE_Q = [['sehe', 'Was sehe ich?', 'Bild systematisch beschreiben'], ['dx', 'Wie lautet meine Verdachtsdiagnose?', 'Eine Diagnose, begründet'], ['ddx', 'Welche Differenzialdiagnosen bestehen?', 'Zwei bis drei, mit Abgrenzung'], ['weiter', 'Wie würde ich weiter vorgehen?', 'Diagnostik und Therapie']];
  MODES.osce = {
    name: 'OSCE-Station', kurz: 'Mündlich erklären, Bewertungsbogen', comp: ['be', 'mu', 'dd', 'ke'],
    flt: i => B.ent(i).art === 'krankheit',
    build: cfg => B.pick(pool(cfg).filter(MODES.osce.flt), cfg.n || 3).map(img => ({ img })),
    unit: S => `Station ${Math.min(S.i + 1, S.tasks.length)} von ${S.tasks.length}`,
    task(t, ui) {
      const S = ui.S, e = B.ent(t.img), lim = (S.cfg.min || 3) * 60000;
      const { view, panel } = ui.frame(t.img);
      panel.innerHTML = `<p class="bx-k">OSCE-Station · ${S.cfg.min || 3} Minuten</p><h2 class="bx-q">Stelle den Befund vor, als stünde die Prüferin neben dir.</h2>
        <div class="bx-clock" aria-hidden="true"><i></i><b></b></div>
        <div class="bx-osce">${OSCE_Q.map(([k, q, p], i) => `<label><span><b>${i + 1}</b> ${q}</span><textarea id="os-${k}" rows="3" placeholder="${p}"></textarea><button type="button" class="btn ghost bx-mic" data-mic="${k}" hidden>Sprechen</button></label>`).join('')}</div>
        <div class="bx-actrow"><button type="button" class="btn pri" id="os-done">Fertig: Bewertung</button></div><div class="bx-fb"></div>`;
      // Diktat (Fähigkeit „dictation“ des Artefakts): Spracheingabe in das jeweilige Feld
      (async () => {
        let d = null; try { d = window.claude && window.claude.use ? await window.claude.use('dictation') : null; } catch (err) { d = null; }
        if (!d) return;
        let active = null;
        d.onState && d.onState(({ state }) => { $$('[data-mic]', panel).forEach(b => { const on = state === 'listening' && b.dataset.mic === active; b.classList.toggle('on', on); b.textContent = on ? 'Stopp' : 'Sprechen'; }); });
        $$('[data-mic]', panel).forEach(b => {
          b.hidden = false;
          b.onclick = () => {
            const k = b.dataset.mic, ta = $('#os-' + k, panel);
            if (active === k && b.classList.contains('on')) { d.stop().catch(() => { }); return; }
            active = k; const base = ta.value;
            d.onPartial(({ text }) => { if (active === k) ta.value = (base ? base + ' ' : '') + text; });
            d.onFinal(({ text }) => { if (active === k) ta.value = (base ? base + ' ' : '') + text; });
            d.start().catch(() => B.toast('Mikrofon nicht verfügbar'));
          };
        });
      })();
      const t0 = Date.now(), bar = $('.bx-clock i', panel), lab = $('.bx-clock b', panel);
      ui.timer(() => { const left = Math.max(0, lim - (Date.now() - t0)); bar.style.width = left / lim * 100 + '%'; lab.textContent = `${Math.floor(left / 60000)}:${String(Math.floor(left / 1000) % 60).padStart(2, '0')}`; bar.parentElement.classList.toggle('low', left < 30000); if (!left) { B.toast('Zeit um – jetzt die Bewertung.'); $('#os-done', panel).click(); } }, 250);
      $('#os-done', panel).onclick = async () => {
        Run.timers.forEach(clearInterval); $('#os-done', panel).remove(); $$('textarea', panel).forEach(x => x.disabled = true); $$('[data-mic]', panel).forEach(x => x.hidden = true);
        const ans = Object.fromEntries(OSCE_Q.map(([k]) => [k, $('#os-' + k, panel).value.trim()]));
        const all = Object.values(ans).join(' ');
        const items = [
          ...(t.img.mk || []).slice(0, 4).map(m => ({ g: 'be', t: 'Beschreibt: ' + m })),
          { g: 'mu', t: 'Nennt die Diagnose: ' + e.name, auto: B.match(ans.dx || all, e).s === 1 },
          ...(e.ddx || []).slice(0, 3).map(d => ({ g: 'dd', t: 'Nennt als DDx: ' + d.name, auto: B.norm(ans.ddx + ' ' + all).includes(B.norm(d.name)) })),
          ...(e.fall ? [{ g: 'ke', t: 'Nächster diagnostischer Schritt: ' + e.fall.diagnostik.optionen.find(o => o.ok).t }, { g: 'ke', t: 'Therapie: ' + e.fall.therapie.optionen.find(o => o.ok).t }] : []),
          { g: 'be', t: 'Strukturiert: erst Beschreibung, dann Diagnose' }
        ];
        const fb = $('.bx-fb', panel);
        fb.innerHTML = `<div class="bx-proc"><h4>Bewertungsbogen</h4><p class="hint" id="os-hint">Hake ab, was du genannt hast. Automatisch erkannte Punkte sind vorausgewählt.</p><ul class="bx-rubric">${items.map((it, i) => `<li><label><input type="checkbox" data-r="${i}" ${it.auto ? 'checked' : ''}> ${esc(it.t)}</label></li>`).join('')}</ul><div class="bx-actrow"><button type="button" class="btn ghost" id="os-ai" hidden>KI-Prüferin bewerten lassen</button><button type="button" class="btn pri" id="os-fin">Bewertung abschließen</button></div></div>`;
        if (await B.ai()) {
          const ab = $('#os-ai', fb); ab.hidden = false;
          ab.onclick = async () => {
            ab.disabled = true; ab.textContent = 'KI bewertet …';
            try {
              const j = await B.aiJSON(`Du bist Prüferin in einer OSCE-Station (Medizinstudium). Bild: ${e.name}. Expertenbefund: ${t.img.tx}\nAntworten der Person: ${JSON.stringify(ans)}\nBewertungsbogen (Index: Kriterium): ${items.map((it, i) => i + ': ' + it.t).join(' | ')}\nGib zurück, welche Kriterien erfüllt sind, und ein kurzes Feedback (3 Sätze, Deutsch, freundlich, konkret). Nur JSON: {"erfuellt":[Indizes],"feedback":"…"}`, 'default');
              const set = new Set((j.erfuellt || []).map(Number));
              $$('[data-r]', fb).forEach(c => c.checked = set.has(+c.dataset.r));
              ab.insertAdjacentHTML('afterend', `<p class="bx-small"><span class="aitag">KI</span> ${esc(j.feedback || '')} Du kannst die Haken ändern.</p>`); ab.remove();
            } catch (err) { ab.textContent = 'KI gerade nicht erreichbar'; }
          };
        }
        $('#os-fin', fb).onclick = () => {
          $('#os-fin', fb).remove(); $$('[data-r]', fb).forEach(c => c.disabled = true);
          const got = items.map((it, i) => $(`[data-r="${i}"]`, fb).checked);
          const s = got.filter(Boolean).length / items.length;
          const comp = {}; ['be', 'mu', 'dd', 'ke'].forEach(g => { const ix = items.map((it, i) => i).filter(i => items[i].g === g); if (ix.length) comp[g] = ix.filter(i => got[i]).length / ix.length; });
          ui.finish({ id: t.img.id, s, label: (ans.dx || '').slice(0, 60), comp });
          const st = B.st(); st.osce.push({ t: B.now(), i: t.img.id, s: Math.round(s * 100) / 100, a: ans }); if (st.osce.length > 40) st.osce.shift(); B.save();
          showSolution(ui, t.img, view, panel, { s }, `<p class="bx-small">OSCE-Punkte: ${got.filter(Boolean).length} von ${items.length}</p>`);
        };
      };
    }
  };

  // 16 · Verlauf und Stadien ordnen
  MODES.verlauf = {
    name: 'Verlauf & Stadien', kurz: 'Bilder in die richtige Reihenfolge bringen', comp: ['ke', 'dd'],
    build: cfg => shuffle(B.D.reihen.filter(r => r.schritte.every(x => B.D.byId[x.kt]))).slice(0, cfg.n || 4).map(r => ({ r, order: shuffle(r.schritte.map((x, i) => i)), img: B.D.byId[r.schritte[0].kt] })),
    unit: S => `Reihe ${Math.min(S.i + 1, S.tasks.length)} von ${S.tasks.length}`,
    task(t, ui) {
      const steps = t.r.schritte; const pick = [];
      ui.stage.innerHTML = `<div class="bx-vgl"><h2 class="bx-q">${esc(t.r.titel)}</h2><p class="hint">${esc(t.r.frage)} Tippe die Bilder in der richtigen Reihenfolge an. Die Bilder stammen von verschiedenen Patientinnen und Patienten.</p>
        <div class="bx-vgrid n${Math.min(steps.length, 4)}">${t.order.map((si, k) => { const img = B.D.byId[steps[si].kt]; return `<figure class="bx-vcell"><button type="button" class="bx-thumb" data-k="${k}" aria-label="Bild ${k + 1} als Nächstes wählen"><img ${B.ia(img)} alt="" loading="lazy"><span class="bx-onum" hidden></span></button><figcaption><button type="button" class="link" data-big="${k}">Groß ansehen</button><span class="bx-vres"></span></figcaption></figure>`; }).join('')}</div>
        <div class="bx-actrow"><button type="button" class="btn ghost" id="vl-reset">Zurücksetzen</button><button type="button" class="btn pri" id="bx-check" disabled>Reihenfolge prüfen</button></div><div class="bx-fb"></div></div>`;
      const thumbs = $$('[data-k]', ui.stage), chk = $('#bx-check', ui.stage);
      const draw = () => { thumbs.forEach((b, k) => { const p = pick.indexOf(k); const n = $('.bx-onum', b); n.hidden = p < 0; n.textContent = p + 1; b.setAttribute('aria-pressed', String(p >= 0)); }); chk.disabled = pick.length < steps.length; };
      thumbs.forEach(b => b.onclick = () => { const k = +b.dataset.k; const p = pick.indexOf(k); if (p >= 0) pick.splice(p, 1); else pick.push(k); draw(); });
      $('#vl-reset', ui.stage).onclick = () => { pick.length = 0; draw(); };
      $$('[data-big]', ui.stage).forEach(b => b.onclick = () => { const img = B.D.byId[steps[t.order[+b.dataset.big]].kt]; const body = B.dialog('Bild ' + (+b.dataset.big + 1), '<div class="bx-dview"></div>', 'wide'); B.viewer($('.bx-dview', body), img, { tag: 'Bild ' + (+b.dataset.big + 1) }); });
      chk.onclick = () => {
        chk.disabled = true; thumbs.forEach(b => b.disabled = true); $('#vl-reset', ui.stage).disabled = true;
        const got = pick.map(k => t.order[k]); const right = got.filter((si, pos) => si === pos).length;
        thumbs.forEach((b, k) => { const si = t.order[k], pos = pick.indexOf(k); const r = $$('.bx-vres', ui.stage)[k]; r.innerHTML = `${si === pos ? '<b class="good">✓</b>' : '<b class="bad">✗</b>'} Platz ${si + 1}: ${esc(steps[si].label)}`; });
        const s = right / steps.length;
        ui.finish({ id: steps[0].kt, s, label: `${right} von ${steps.length} an der richtigen Stelle`, comp: { ke: s, dd: s }, srs: false });
        $('.bx-fb', ui.stage).innerHTML = `<div class="bx-proc"><h4>Richtige Reihenfolge</h4><ol class="bx-order">${steps.map(x => { const img = B.D.byId[x.kt]; return `<li><img ${B.ia(img)} alt="" loading="lazy"><div><b>${esc(x.label)}</b><p>${fmt(x.text)}</p><button type="button" class="link" data-exp="${x.kt}">Erklärung</button></div></li>`; }).join('')}</ol></div><div class="bx-nextrow">${ui.nextBtn()}</div>`;
        $$('[data-exp]', ui.stage).forEach(b => b.onclick = () => B.explain(b.dataset.exp)); ui.bindNext(ui.stage);
        B.keys = ev => { if (ev.key === 'Enter') { Run.next(); return true; } };
      };
    }
  };

  /* ============ Einstellungen vor dem Start ============ */
  // Welche Optionen ein Modus anbietet
  const OPT = {
    klassisch: { n: [10, 20, 30], format: true }, ddx: { n: [5, 8, 12] }, speed: { n: [10, 20, 50], tempo: true }, experte: { n: [5, 8, 12] },
    fall: { n: [3, 5, 8] }, beschreibung: { n: [3, 5, 8] }, vergleich: { n: [3, 5, 8], nodiff: true }, pruefung: { n: [20, 40, 60], format: true },
    reveal: { n: [5, 8, 12] }, oddone: { n: [5, 8, 12], nodiff: true }, duell: { n: [5, 10, 15], names: true }, detektiv: { n: [6, 8, 12] },
    kette: { n: [4, 6, 10] }, lokalisieren: { n: [5, 8, 12] }, osce: { n: [1, 3, 5], min: true }, verlauf: { n: [2, 4, 6], nodiff: true, nofilter: true }
  };
  Run.setup = (mode, preset = {}) => {
    const M = MODES[mode], o = OPT[mode] || {}, st = B.st();
    const cfg = { n: o.n ? o.n[1] : 10, format: st.settings.format || 'mc', faecher: [], d: [], stufe: [], tempo: 'normal', min: 3, ...preset };
    const faecher = Object.keys(B.FACH).filter(f => B.D.imgs.some(i => (i.fa || []).includes(f)));
    const body = B.dialog(M.name, `<div class="bx-setup">
      <p class="sub">${esc(M.kurz)}</p>
      ${o.nofilter ? '' : `<fieldset><legend>Fachbereiche <span class="hint">(leer = alle)</span></legend><div class="chips">${faecher.map(f => `<button type="button" class="chip" data-f="${f}" aria-pressed="${cfg.faecher.includes(f)}">${esc(B.FACH[f][0])}</button>`).join('')}</div></fieldset>`}
      ${o.nodiff || o.nofilter ? '' : `<fieldset><legend>Schwierigkeit</legend><div class="chips">${[1, 2, 3, 4].map(d => `<button type="button" class="chip" data-d="${d}" aria-pressed="${cfg.d.includes(d)}">${B.DIFF[d]}</button>`).join('')}</div></fieldset>
      <fieldset><legend>Studienabschnitt</legend><div class="chips">${Object.entries(B.STUFE).map(([k, l]) => `<button type="button" class="chip" data-s="${k}" aria-pressed="${cfg.stufe.includes(k)}">${l}</button>`).join('')}</div></fieldset>`}
      <fieldset><legend>${mode === 'duell' ? 'Runden' : mode === 'osce' ? 'Stationen' : 'Anzahl'}</legend><div class="seg2" role="radiogroup">${(o.n || [10]).map(n => `<button type="button" role="radio" data-n="${n}" aria-checked="${n === cfg.n}">${n}</button>`).join('')}</div></fieldset>
      ${o.format ? `<fieldset><legend>Antwortformat</legend><div class="seg2" role="radiogroup"><button type="button" role="radio" data-fm="mc" aria-checked="${cfg.format !== 'frei'}">Multiple Choice</button><button type="button" role="radio" data-fm="frei" aria-checked="${cfg.format === 'frei'}">Freitext</button></div></fieldset>` : ''}
      ${o.tempo ? `<fieldset><legend>Tempo</legend><div class="seg2" role="radiogroup">${[['ruhig', 'Ruhig'], ['normal', 'Normal'], ['turbo', 'Turbo']].map(([k, l]) => `<button type="button" role="radio" data-tp="${k}" aria-checked="${cfg.tempo === k}">${l}</button>`).join('')}</div></fieldset>` : ''}
      ${o.min ? `<fieldset><legend>Zeit je Station</legend><div class="seg2" role="radiogroup">${[2, 3, 5].map(m => `<button type="button" role="radio" data-min="${m}" aria-checked="${cfg.min === m}">${m} min</button>`).join('')}</div></fieldset>` : ''}
      ${o.names ? `<fieldset><legend>Spielerinnen und Spieler</legend><div class="bx-names"><label>Links <input type="text" id="p1" value="${esc(cfg.p1 || 'Spieler 1')}" maxlength="20"></label><label>Rechts <input type="text" id="p2" value="${esc(cfg.p2 || 'Spieler 2')}" maxlength="20"></label></div><p class="hint">Auf dem Handy: jede Person tippt auf ihrer Seite. Mit Tastatur: links 1–4, rechts 7–0.</p></fieldset>` : ''}
      ${o.nofilter ? '' : `<fieldset><legend>Auswahl</legend><div class="seg2" role="radiogroup">${[['', 'Alle Bilder'], ['neu', 'Nur neue'], ['fehler', 'Nur Fehler'], ['fav', 'Favoriten']].map(([k, l]) => `<button type="button" role="radio" data-only="${k}" aria-checked="${(cfg.only || '') === k}">${l}</button>`).join('')}</div></fieldset>`}
      <p class="bx-avail" aria-live="polite"></p>
      <div class="bx-actrow"><button type="button" class="btn pri" id="bx-go">Training starten</button></div></div>`);
    const tog = (arr, v) => { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); };
    const avail = () => {
      const c2 = mode === 'experte' && !cfg.d.length ? { ...cfg, d: [2, 3, 4] } : cfg;
      const n = mode === 'vergleich' ? compSets(cfg).length : mode === 'verlauf' ? B.D.reihen.length : mode === 'oddone' ? MODES.oddone.build({ ...cfg, n: 9999 }).length : B.pool(c2).filter(M.flt || (() => true)).length;
      $('.bx-avail', body).textContent = n ? `${n} passende ${mode === 'vergleich' ? 'Vergleiche' : mode === 'verlauf' ? 'Reihen' : 'Aufgaben'} verfügbar` : 'Keine passenden Bilder – bitte Filter lockern.';
      $('#bx-go', body).disabled = !n;
    };
    $$('[data-f]', body).forEach(b => b.onclick = () => { tog(cfg.faecher, b.dataset.f); b.setAttribute('aria-pressed', String(cfg.faecher.includes(b.dataset.f))); avail(); });
    $$('[data-d]', body).forEach(b => b.onclick = () => { tog(cfg.d, +b.dataset.d); b.setAttribute('aria-pressed', String(cfg.d.includes(+b.dataset.d))); avail(); });
    $$('[data-s]', body).forEach(b => b.onclick = () => { tog(cfg.stufe, b.dataset.s); b.setAttribute('aria-pressed', String(cfg.stufe.includes(b.dataset.s))); avail(); });
    const radio = (sel, key, conv = x => x) => $$(sel, body).forEach(b => b.onclick = () => { cfg[key] = conv(b.dataset[Object.keys(b.dataset)[0]]); $$(sel, body).forEach(x => x.setAttribute('aria-checked', String(x === b))); avail(); });
    radio('[data-n]', 'n', Number); radio('[data-fm]', 'format'); radio('[data-tp]', 'tempo'); radio('[data-min]', 'min', Number); radio('[data-only]', 'only');
    avail();
    $('#bx-go', body).onclick = () => {
      if (o.names) { cfg.p1 = $('#p1', body).value.trim() || 'Spieler 1'; cfg.p2 = $('#p2', body).value.trim() || 'Spieler 2'; }
      if (o.format) { st.settings.format = cfg.format; B.save(); }
      document.getElementById('bx-dlg').close();
      Run.start(mode, cfg);
    };
  };
})();
