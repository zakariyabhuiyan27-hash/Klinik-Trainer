# Klinik Trainer – Blickdiagnosen: Wissensbasis-Schema

You write learning content for a German medical image-diagnosis trainer ("Blickdiagnosen-Modus") for medical
students. Every image in your input file must become a quiz case, and every diagnosis gets a full explanation.
All content is **German**. Output is JSON (UTF-8), written as one or more part files, then validated.

## Your input
`<arbeit>/kb/input_<G>.json` – an array of images. Each has the KT-ID and the
curated metadata of the image archive: subject area, modality, body region, title, diagnosis/topic,
**"Was ist zu sehen?"** (detailed expert description, visually verified – this is your ground truth for the
image), learning hints, differences to similar images, patient age/sex, original dataset label, database.

Only describe findings that the description supports. Never invent findings that are not in it.

## Your output: part files
Write files `<arbeit>/kb/parts/<G>_<n>.json` (n = 1, 2, 3 …). Each part file is
one JSON object with any of these keys: `entities`, `images`, `vergleiche`, `reihen` (arrays). The validator
merges all parts of your group. Split the work into several parts (e.g. entities in 1–2 files, images in 2–3
files) so that no single file is huge. Write each file with a heredoc or the Write tool; make sure it is valid
JSON (straight double quotes inside strings must be escaped; prefer „…“ German quotes in text).

Then run:
`python3 -I blick/werkzeuge/validate_kb.py <G> <arbeit>/kb`
and fix every error it reports until it prints `OK`. Warnings should be fixed if reasonable.

## Entity (one per distinct diagnosis / finding type)
```json
{
  "id": "pneumothorax",
  "art": "krankheit",
  "name": "Pneumothorax",
  "synonyme": ["Pneu", "Lungenkollaps", "pneumothorax"],
  "teilrichtig": ["Luft im Pleuraraum"],
  "fach": "radio",
  "faecher": ["radio", "pneumo", "notfall"],
  "gruppe": "Pleura und Mediastinum",
  "stufe": "klinik",
  "relevanz": 3,
  "kurzbild": "Ein Satz: wie sieht das typischerweise im Bild aus.",
  "merkmale": ["typisches Bildzeichen 1", "Zeichen 2", "Zeichen 3"],
  "pathophysiologie": "2–4 Sätze: warum entsteht dieses Bild.",
  "ddx": [{"name": "Hautfalte", "abgrenzung": "Woran man sie im Bild von dieser Diagnose unterscheidet."}],
  "klinik": "2–4 Sätze: typische Symptome und Begleitsymptome.",
  "diagnostik": "2–4 Sätze: wie man die Diagnose sichert.",
  "therapie": "2–4 Sätze: Grundzüge der Behandlung.",
  "pruefung": ["Prüfungsfakt 1", "Prüfungsfakt 2", "Prüfungsfakt 3"],
  "merksatz": "Eine kurze, einprägsame Eselsbrücke.",
  "fall": {
    "leitsymptom": "Vorstellungsanlass in einem Satz, ohne die Diagnose zu verraten.",
    "anamnese": ["Stichpunkt", "Stichpunkt"],
    "befund": ["Untersuchungsbefund / Vitalwerte / Labor", "…"],
    "diagnostik": {"frage": "Was veranlasst du als Nächstes?", "optionen": [
      {"t": "Option", "ok": true, "warum": "1–2 Sätze, warum richtig."},
      {"t": "Option", "ok": false, "warum": "1–2 Sätze, warum falsch oder nachrangig."},
      {"t": "…", "ok": false, "warum": "…"}, {"t": "…", "ok": false, "warum": "…"}]},
    "therapie": {"frage": "Wie behandelst du?", "optionen": ["4 Optionen wie oben, genau eine ok: true"]}
  }
}
```
Field rules:
- `id`: ASCII kebab-case (a–z, 0–9, -), based on the German name: `basalzellkarzinom`, `vorhofflimmern`,
  `normalbefund-roentgen-thorax`. Unique.
- `art`: `krankheit` | `normalbefund` | `anatomie` | `zelle` | `gewebe` | `befundmuster` (e.g. EKG artefact,
  sleep stage, fetal standard plane, normal variant, heart murmur type) | `erreger` (pathogen or vector seen in
  the image, e.g. tick, mosquito, malaria parasites; describe transmitted diseases in `klinik`, prevention and
  treatment in `therapie`). For non-disease entities, write `pathophysiologie` as
  „Bedeutung/Funktion“, set `therapie` to "" and leave out `fall`.
- `name`: the diagnosis as a student should write it in an exam. `synonyme`: names that count as fully correct
  (German and English terms, Latin, common abbreviations, lower-case variants are not needed). `teilrichtig`
  (optional): answers that point the right way but are too unspecific (score 50 %), e.g. „Hautkrebs“ for a
  melanoma. Never put a wrong diagnosis into either list.
- `fach` (primary) and `faecher` (all fitting) use ONLY these keys:
  `derma` Dermatologie · `radio` Radiologie · `kardio` Kardiologie · `auge` Augenheilkunde · `patho` Pathologie ·
  `hno` HNO · `gastro` Gastroenterologie · `ortho` Orthopädie & Unfallchirurgie · `neuro` Neurologie ·
  `anaest` Anästhesie & Intensivmedizin · `gyn` Gynäkologie & Geburtshilfe · `paed` Pädiatrie · `uro` Urologie ·
  `nephro` Nephrologie · `haema` Hämatologie · `infekt` Infektiologie · `gefaess` Gefäßmedizin ·
  `pneumo` Pneumologie · `chir` Chirurgie · `notfall` Notfallmedizin · `onko` Onkologie · `anatomie` Anatomie ·
  `histo` Histologie · `physio` Physiologie
  Choose the primary `fach` by where a student would look for it (an X-ray finding → `radio`; an EKG → `kardio`;
  a skin photo → `derma`; dermoscopy → `derma`; endoscopy → `gastro`; OCT → `auge`; histology → `patho`;
  blood smear → `haema`; an infection skin sign → `infekt` or `derma`, pick the better fit).
- `gruppe`: disease group / sub-category within the primary Fach, short German, e.g. „Pleura und Mediastinum“,
  „Melanozytäre Tumoren“, „Bradykarde Rhythmusstörungen“, „Frakturen der oberen Extremität“.
  Reuse the same few group names consistently (3–8 groups per Fach in your input).
- `stufe`: `vorklinik` (normal anatomy, histology, physiology, normal cells), `klinik` (classic clinical picture,
  5./6. semester), `vertiefung` (complex, rare, subspecialty; 7.–10. semester).
- `relevanz`: 3 = exam must-know classic (Staatsexamen-Klassiker), 2 = important, 1 = rare/subspecialty.
- `ddx`: 3–5 entries. `abgrenzung` = what you would see INSTEAD in the image (and clinically) – this text is shown
  to a student who picked that wrong answer, so it must explain why the picked answer does not fit this image.
  Use the common German name in `name` so it can be matched to other entities.
- `fall`: for every `krankheit` (and where sensible). Questions must have exactly 4 options and exactly one
  `"ok": true`; distractors plausible. Base anamnese/befund on a realistic typical patient (you may use the
  image patient's age/sex). Do not reveal the diagnosis in `leitsymptom`, `anamnese` or `befund`.

## Image item (exactly one per KT-ID of your input)
```json
{
  "kt": "KT-0001",
  "entity": "pneumothorax",
  "neben": ["Pigtail-Drainage rechts"],
  "schwierigkeit": 2,
  "frage": "Was ist die Diagnose?",
  "befund": "1–2 Sätze: das Wesentliche dieses Bildes in einfachen Worten.",
  "merkmale": ["im Bild sichtbares Zeichen 1", "Zeichen 2", "Zeichen 3"],
  "hinweise": ["vager Hinweis", "mittlerer Hinweis", "starker Hinweis"],
  "beschreibung": {"lokalisation": "…", "morphologie": "…", "verteilung": "…", "groesse": "…", "besonderheiten": "…"}
}
```
- `entity`: the id of the main diagnosis of this image. `neben` (optional): other visible findings, devices,
  secondary diagnoses as short German strings.
- `schwierigkeit`: 1 leicht (textbook classic, clearly visible) · 2 mittel · 3 schwer (subtle, atypical, small) ·
  4 Experte (very subtle or needs specialist knowledge). Use the description to judge. Spread realistically.
- `frage` (optional): only if „Was ist die Diagnose?“ does not fit, e.g. „Welche Zelle ist zu sehen?“,
  „Welche Schnittebene zeigt das Bild?“, „Welcher Rhythmus liegt vor?“, „Welches Gewebe ist zu sehen?“.
- `merkmale`: 3–5 features VISIBLE IN THIS IMAGE (from the description) that support the diagnosis.
- `hinweise`: exactly 3 progressive hints that never contain the diagnosis name or an obvious synonym:
  1 = where to look / what kind of change, 2 = key feature, 3 = decisive sign.
- `beschreibung`: structured expert description of this image (each value a short German phrase; „—“ if not
  applicable): Lokalisation, Morphologie (e.g. Effloreszenz, Dichte, Form), Verteilung, Größe, Besonderheiten.

## Optional extras (please add a few where your images allow it)
- `vergleiche`: comparison sets for a side-by-side mode (2–3 entities that are classically confused and are all
  in your images):
  `{"id": "melanom-vs-naevus", "titel": "Melanom oder Nävus?", "entities": ["melanom", "naevus"],
    "merkmale": [{"merkmal": "Symmetrie", "werte": {"melanom": "asymmetrisch", "naevus": "symmetrisch"}}],
    "fazit": "Ein Satz: das entscheidende Unterscheidungsmerkmal."}` – 4–7 Merkmale each. Aim for 2–5 sets.
- `reihen`: ordering tasks (stages, severity or time course) built from images of your input – different
  patients are fine, say so in the text:
  `{"id": "colitis-mayo", "titel": "Colitis ulcerosa: Aktivität ordnen", "frage": "Ordne von leicht nach schwer.",
    "schritte": [{"kt": "KT-0xxx", "label": "Mayo 1", "text": "Warum diese Stufe."}, …]}` – 3–5 steps, in the
  correct order. Aim for 0–3 sets.

## Writing style (important)
- German, short clear sentences, for students who may not know the topic yet. Simple first, then precise.
- Translate Latin terms and explain technical terms briefly in parentheses on first use in a field
  („Erythema migrans (wandernde Rötung)“).
- Spell out abbreviations on first use in a field and say what they mean („PCI (perkutane Koronarintervention,
  Herzkatheter-Aufdehnung)“).
- Medically correct and current (AWMF, ESC, ERC, DDG and similar guidelines). No invented numbers or studies,
  no brand names; drug doses only where they are standard exam knowledge.
- Merksätze: short and catchy (rhymes, acronyms or images are welcome).
- Do not use the image's dataset name or KT-ID in the learning text.
