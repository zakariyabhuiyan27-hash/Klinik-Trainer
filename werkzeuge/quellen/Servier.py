"""Servier Medical Art (SMART) – kuratierte medizinische Illustrationen für Klinik Trainer.

Quelle
------
https://smart.servier.com/ (WordPress-Site von Les Laboratoires Servier). Jedes Bild ist ein
Beitrag vom Typ ``smart_image`` (Bildseite ``/smart_image/<slug>/``); die Kategorie-Seiten
(``/category/<pfad>/page/<n>/``) listen pro Bild Titel, Bildseite und den Link
„Download“ auf das Original-PNG unter ``/wp-content/uploads/<jahr>/<monat>/<datei>.png``.
Die Auswahl unten wurde anhand dieser Kategorie-Seiten getroffen; Bild-ID (WordPress-Post-ID),
Titel, Bildseite und PNG-URL sind je Bild fest eingetragen.

Lizenz (am Original verifiziert am 14.12.2026)
----------------------------------------------
- Startseite / Fußzeile jeder Bildseite: „Servier Medical Art is licensed under CC BY 4.0 …
  It allows reusers to distribute, remix, adapt, and build upon the material in any medium or
  format, even for commercial purposes.“
- https://smart.servier.com/how-to-cite-servier-medical-art/ – empfohlene Namensnennung:
  „Image(s) provided by Servier Medical Art (https://smart.servier.com), licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/).“
- https://smart.servier.com/using-smart-images-what-you-can-do/ (FAQ): Nutzung in E-Learning-Kursen
  und mobilen Apps erlaubt („Yes, go ahead. Just add the attribution somewhere visible …“), bei
  Lern-Apps „as long as it's not marketed as a standalone image library or collection“.
- https://smart.servier.com/terms-of-use/ Abschnitt 3: Bilder unter CC BY 4.0; Marken/Logos
  von Servier ausgenommen.

Zugriff / Schonung des Servers
------------------------------
Nur wenige Kategorie-Seiten (Auswahl) und die einzelnen PNG-Dateien, sequentiell mit Pause.
Die Volltextsuche (``/?s=…``) antwortet für den Projekt-User-Agent mit HTTP 403 und wird
bewusst NICHT genutzt (kein Umgehen von Schutzmechanismen).

Nutzungsbedingungen Abschnitt 3 („User Obligations“): „Not use automated methods (bots,
scrapers, etc.) to access or download Site Content“. „Site Content“ ist dort definiert als
Texte, Layout, Navigation, Logos, Datenbanken und Seitenstruktur – ausdrücklich „not covered
under the CC BY 4.0 license“, also NICHT die Bilder. Die einmalige Auswahl lief über ca. 45
Kategorie-Seiten (sequentiell, mit Pause). Dieses Skript ruft deshalb KEINE HTML-Seiten mehr
ab, sondern lädt nur die fest eingetragenen PNG-Dateien (CC BY 4.0). Weitere Bilder bitte von
Hand auf der Website auswählen und unten eintragen; das Skript nicht zu einem Crawler ausbauen.

Aufbereitung
------------
Original-PNG (RGBA, transparenter Hintergrund) wird unverändert in den Staging-Ordner kopiert;
nur Bilder mit längster Seite > 2048 px werden proportional verkleinert (kt.fit_max).

Aufruf:  python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/Servier.py
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import shutil
import time

from PIL import Image

KEY = "Servier"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
ABRUF = "14.12.2026"

LIZENZ = "CC BY 4.0"
LIZENZ_URL = kt.LIZENZ_URLS[LIZENZ]
URHEBER = "Servier Medical Art (Les Laboratoires Servier, Suresnes, Frankreich)"
MODALITAET = "Medizinische Illustration (Vektorgrafik, als PNG mit transparentem Hintergrund)"
PATIENT = "entfällt (Illustration)"
GEPRUEFT = "Ja – Bildinhalt visuell geprüft (KI-Sichtung), ärztliche Freigabe empfohlen"

HINWEIS_ALLG = (
    "PNG mit transparentem Hintergrund (Alphakanal); bei Darstellung auf farbigem/dunklem Grund ggf. "
    "weißen Hintergrund hinterlegen und dann als bearbeitet kennzeichnen. "
    "Laut SMART-FAQ ist die Nutzung in kostenpflichtigen Kursen sowie E-Learning- und mobilen Apps erlaubt, "
    "sofern die Namensnennung an sichtbarer Stelle (z. B. Credits/Bildnachweis) erfolgt und die Bilder nicht als "
    "eigenständige Bildbibliothek/-sammlung vermarktet werden. Servier-Marken/Logos nicht verwenden, keine "
    "Billigung durch Servier andeuten. Empfohlene Originalformulierung: „Image provided by Servier Medical Art "
    "(https://smart.servier.com/), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).“ – "
    "bei Veränderung „Image adapted from …“."
)

# --------------------------------------------------------------------------------------------
# Auswahl: (pid, Originaltitel, Kategorie laut Liste, Bildseite, PNG-URL) + deutsche Texte
# --------------------------------------------------------------------------------------------
U = "https://smart.servier.com/wp-content/uploads/"
V = "https://smart.servier.com/smart_image/"

BILDER = [
    dict(pid=2482, titel_en="Heart", kat="Cardiovascular system", view=V + "smart-ov-heart/", png=U + "2016/10/Coeur_beau.png",
         fachgebiet="Anatomie; Kardiologie", koerperregion="Herz und große Gefäße (Mediastinum)",
         befund_kurz="Herz-Ansicht-ventral", titel="Herz in der Ansicht von ventral (anatomisch-realistisch)",
         diagnose="Anatomie des Herzens (Normalbefund)",
         beschreibung="Farbige, anatomisch-realistische Vektorillustration des Herzens in der Ansicht von vorn (ventral) auf transparentem Hintergrund. Gut erkennbar sind der rote Aortenbogen mit drei supraaortalen Abgängen, die blaugrün gefärbten Hohlvenen (V. cava superior links im Bild mit quer davor verlaufender linker V. brachiocephalica, V. cava inferior unten) sowie quer verlaufende blaue Pulmonalarterien und rote Pulmonalvenenstümpfe beidseits. Die Herzoberfläche ist von gelbem, lappigem subepikardialem Fettgewebe bedeckt, in dem rote Koronararterien und blaugrüne Koronarvenen verlaufen; dazwischen schimmert das bräunliche Myokard durch. Der rechte Vorhof mit Herzohr liegt links im Bild (Patientenseite rechts), das linke Herzohr rechts oben. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Farbkonvention beachten: Blau steht für sauerstoffarmes Blut – daher sind die Pulmonalarterien blau und die Pulmonalvenen rot. Gut zur Orientierung bei Fällen zu KHK, Herzinsuffizienz oder Perikarderkrankungen; das realistisch gezeichnete Epikardfett verdeckt Teile der Koronargefäße."),
    dict(pid=2486, titel_en="Heart vascularization", kat="Cardiovascular system", view=V + "heart-vascularization/", png=U + "2016/10/Coeur_vascularisation.png",
         fachgebiet="Anatomie; Kardiologie", koerperregion="Herz (Koronargefäße)",
         befund_kurz="Koronargefaesse", titel="Koronararterien und Herzvenen an der Herzvorderfläche",
         diagnose="Koronararterien und Herzvenen (Normalanatomie)",
         beschreibung="Schematische Vektorillustration des Herzens von ventral bzw. leicht links-ventral, ohne Epikardfett, sodass der Verlauf der Herzkranzgefäße frei sichtbar ist. Koronararterien sind orangerot, Herzvenen hellblau dargestellt: Ein kräftiger Ast zieht im Sulcus interventricularis anterior zur Herzspitze (R. interventricularis anterior/LAD, begleitet von der V. cardiaca magna), weitere Äste verzweigen sich über die Vorderwand nach links-lateral, und ein Ast verläuft im rechten Sulcus coronarius (A. coronaria dextra) mit Ästen über den rechten Ventrikel. Oben sind die aufsteigende Aorta (orange), der quer angeschnittene Truncus pulmonalis (hellblau mit Lumen), V. cava superior und inferior (hellblau) sowie die violett gefärbten Vorhöfe bzw. Herzohren zu sehen. Kein Text im Bild.",
         lernhinweise="Zuordnung von EKG-Infarktlokalisation und Versorgungsgebiet üben (z. B. Vorderwand – LAD, Hinterwand meist RCA). Schema ohne individuelle Varianten (Versorgungstyp) – im Fall ggf. ergänzen."),
    dict(pid=2488, titel_en="Heart conduction", kat="Cardiovascular system", view=V + "cardiac-conduction/", png=U + "2016/10/conduction_cardiaque.png",
         fachgebiet="Kardiologie; Physiologie", koerperregion="Herz (Erregungsleitungssystem)",
         befund_kurz="Erregungsleitungssystem", titel="Erregungsbildungs- und Erregungsleitungssystem des Herzens",
         diagnose="Kardiales Erregungsleitungssystem (Normalanatomie)",
         beschreibung="Schematischer Frontalschnitt durch das Herz (Ansicht von ventral) mit eröffneten vier Herzhöhlen: rechter Vorhof und rechter Ventrikel links im Bild, linker Vorhof und linker Ventrikel rechts; das Myokard ist rosa mit Trabekeln, Hohlvenen und Pulmonalarterie hellblau, Aorta und Lungenvenen orange. Das Erregungsleitungssystem ist als schwarze Linie mit Richtungspfeilen eingezeichnet: Sinusknoten (schwarzes Oval im rechten Vorhof nahe der Einmündung der V. cava superior), Leitungsbahnen zum AV-Knoten (zweites Oval am Vorhofseptum), eine interatriale Bahn zum linken Vorhof, His-Bündel und Aufzweigung in rechten und linken Tawara-Schenkel entlang des Kammerseptums bis zu den Purkinje-Fasern an den Ventrikelwänden. Die Pfeile zeigen die Ausbreitung der Erregung von den Vorhöfen zur Herzspitze und entlang der Seitenwände nach basal. Kein Text im Bild.",
         lernhinweise="Grundlage zum Verständnis der EKG-Abschnitte (P-Welle, PQ-Zeit, QRS-Komplex) sowie von AV-Blockierungen und Schenkelblöcken. Merke: Der Sinusknoten liegt im rechten Vorhof an der Einmündung der oberen Hohlvene."),
    dict(pid=2522, titel_en="Myocardial infarction – Anteroseptal infarct", kat="Cardiovascular system", view=V + "myocardial-infarction-anteroseptal-infarct/", png=U + "2016/10/infarct1.png",
         fachgebiet="Kardiologie; Notfallmedizin", koerperregion="Herz (Vorderwand/Septum)",
         befund_kurz="Myokardinfarkt-anteroseptal", titel="Myokardinfarkt der Vorderwand (anteroseptal)",
         diagnose="Anteroseptaler Myokardinfarkt",
         beschreibung="Schematische Vektorillustration des Herzens von ventral mit roter Aorta, hellblauem Truncus pulmonalis, hellblauen Hohlvenen und violetten Vorhöfen; auf der blassrosa Herzoberfläche verlaufen orangerote Koronararterien. In der Vorderwand, im Bereich des Kammerseptums bzw. entlang des vorderen Interventrikularastes, ist ein unregelmäßig begrenztes, violett gefärbtes Infarktareal mit hellem, gesprenkeltem Randsaum dargestellt. Ein dunkler Gefäßast zieht in das Areal hinein und symbolisiert den betroffenen (verschlossenen) Koronarast. Kein Text im Bild.",
         lernhinweise="Ein anteroseptaler Infarkt entspricht typischerweise einem Verschluss des R. interventricularis anterior (LAD); im EKG ST-Hebungen v. a. in V1–V3(V4). Servier bietet dieselbe Herzansicht mit anderen Infarktlokalisationen – gut für Quizfragen zur Lokalisation."),
    dict(pid=6253, titel_en="Trachea and bronchi", kat="Pulmonology", view=V + "lungs/", png=U + "2016/10/poumon_01.png",
         fachgebiet="Anatomie; Pneumologie", koerperregion="Thorax (Trachea und Bronchien)",
         befund_kurz="Trachea-Bronchialbaum", titel="Trachea und Bronchialbaum",
         diagnose="Anatomie der unteren Atemwege (Trachea, Bronchialbaum)",
         beschreibung="Schematische Vektorillustration von Trachea und Bronchialbaum in der Ansicht von ventral auf transparentem Hintergrund. Die Trachea zeigt hellblaue, ringförmig gezeichnete Knorpelspangen; an der Bifurkation (Carina) teilt sie sich in den steileren, kürzeren rechten Hauptbronchus (links im Bild) und den flacher abgehenden, längeren linken Hauptbronchus. Die hautfarbenen Bronchien verzweigen sich weiter in Lappen- und Segmentbronchien bis zu kleinen Bronchien mit offenen Enden; Lungenparenchym, Gefäße und Lymphknoten sind nicht dargestellt. Kein Text im Bild.",
         lernhinweise="Der rechte Hauptbronchus verläuft steiler – aspirierte Fremdkörper und zu tief eingeführte Endotrachealtuben gelangen daher häufiger nach rechts. Geeignet für Fälle zu Aspiration, Intubation und Bronchoskopie."),
    dict(pid=6227, titel_en="Gas exchanges", kat="Pulmonology", view=V + "pulmonary-circulation-ov/", png=U + "2016/10/echanges_pulmonary_circulation.png",
         fachgebiet="Physiologie; Pneumologie", koerperregion="Lunge (Alveolarebene)",
         befund_kurz="Gasaustausch-Lunge", titel="Gasaustausch in der Lunge (Schema)",
         diagnose="Pulmonaler Gasaustausch (O2-Aufnahme, CO2-Abgabe)",
         beschreibung="Schematische, stark vergrößerte Ausschnittsdarstellung in einem rechteckigen Rahmen: rosafarbene Gewebeanschnitte aus Zellen mit Zellkernen und rot umrandeten Wänden, zwischen denen weiße, luftgefüllte Räume liegen. Zwei violette Pfeile mit der Aufschrift „CO2“ weisen aus dem Gewebe in die Lufträume, zwei hellblaue Pfeile mit „O2“ aus den Lufträumen in das Gewebe. Dargestellt ist damit das Prinzip des Gasaustauschs zwischen Alveolarluft und Blut im Lungenkreislauf, ohne exakte histologische Wiedergabe der alveolokapillären Membran. Einziger Text im Bild sind die chemischen Formeln „CO2“ und „O2“ (sprachneutral).",
         lernhinweise="Abstraktes Schema – gut als Einstieg zu Diffusionsstörungen (z. B. Lungenfibrose, Lungenödem) und zu Hypoxämie/Hyperkapnie. In derselben Servier-Serie gibt es ein Gegenstück für den Körperkreislauf (nicht ausgewählt)."),
    dict(pid=6251, titel_en="Pneumothorax", kat="Pulmonology", view=V + "smart-pneumothorax/", png=U + "2016/10/Pneumothorax2.png",
         fachgebiet="Pneumologie; Notfallmedizin; Thoraxchirurgie", koerperregion="Thorax (Lunge und Pleura)",
         befund_kurz="Pneumothorax-links", titel="Pneumothorax mit kollabierter linker Lunge (Schema)",
         diagnose="Pneumothorax (links)",
         beschreibung="Schematischer Frontalschnitt durch den Thorax (Ansicht von ventral) mit Kehlkopf, Trachea und Hauptbronchien in der Mitte, quer angeschnittenen Rippen (beige Ovale) an der Thoraxwand und dem Zwerchfell unten. Die rechte Lunge (links im Bild) ist normal entfaltet, rosa, mit Lappenspalten (Fissura horizontalis und obliqua als gestrichelte Linien) und eng anliegender Pleura (dunkelrote Doppellinie). Die linke Lunge (rechts im Bild) ist zum Hilus hin kollabiert und deutlich verkleinert; der Raum zwischen viszeraler und parietaler Pleura ist hellblau ausgefüllt und markiert die Luft im Pleuraspalt. Das cremefarbene Mediastinum ist nicht verlagert. Kein Text im Bild.",
         lernhinweise="Klinisch einseitig abgeschwächtes Atemgeräusch und hypersonorer Klopfschall; im Röntgenbild Pleuralinie ohne periphere Lungengefäßzeichnung. Die fehlende Mediastinalverschiebung spricht gegen einen Spannungspneumothorax; das Bild „Pneumothorax1“ derselben Serie zeigt den Normalzustand zum Vergleich."),
    dict(pid=6293, titel_en="Kidney", kat="Urology", view=V + "kidney-overview/", png=U + "2016/10/rein_03.png",
         fachgebiet="Anatomie; Nephrologie; Urologie", koerperregion="Retroperitoneum (Nieren, Aorta, V. cava inferior)",
         befund_kurz="Nieren-Frontalschnitt", titel="Beide Nieren im Frontalschnitt mit großen Gefäßen",
         diagnose="Anatomie der Nieren und Nierengefäße",
         beschreibung="Schematische Vektorillustration beider Nieren im Frontalschnitt (Ansicht von ventral); zwischen ihnen verlaufen senkrecht die V. cava inferior (blau, links im Bild) und die Aorta abdominalis (rot, rechts im Bild). Die Nieren zeigen eine dunkelviolette Kapsel, rosafarbene Rinde, hell gestreifte Markpyramiden mit dazwischenliegenden Nierensäulen sowie das gelblich-beige Hohlsystem aus Kelchen und Nierenbecken, das in den Harnleiter übergeht. Nierenarterien (rot) und Nierenvenen (blau) treten am Hilus ein bzw. aus und verzweigen sich bogenförmig an der Rinden-Mark-Grenze bis in die Rinde. Kein Text im Bild.",
         lernhinweise="Topographie: V. cava inferior rechts, Aorta links der Mittellinie – die linke Nierenvene ist daher länger. Grundlage für Fälle zu Nephrolithiasis, Harnstau, Pyelonephritis oder Nierenarterienstenose."),
    dict(pid=6285, titel_en="Nephron", kat="Urology", view=V + "smart-nephron/", png=U + "2016/10/nephron_02.png",
         fachgebiet="Physiologie; Nephrologie", koerperregion="Niere (mikroskopische Ebene)",
         befund_kurz="Nephron", titel="Nephron mit Glomerulum, Tubulussystem und Gefäßversorgung",
         diagnose="Aufbau des Nephrons (funktionelle Einheit der Niere)",
         beschreibung="Schematische Darstellung eines einzelnen Nephrons mit begleitenden Gefäßen. Links oben liegt die ockerfarbene Bowman-Kapsel mit dem roten Kapillarknäuel des Glomerulums, das über ein Vas afferens aus einer Arterie (rot, links) versorgt wird; das Vas efferens speist das rote peritubuläre Kapillarnetz. Das beige Tubulussystem zieht als gewundener proximaler Tubulus nach oben, bildet die lange, U-förmige Henle-Schleife mit absteigendem und aufsteigendem Schenkel und mündet nach dem distalen Tubulus rechts in ein dickeres Sammelrohr mit seitlichen Zuflüssen. Die Kapillaren entlang der Henle-Schleife (Vasa recta) gehen farblich von Rot in Blau über und münden in eine Vene (blau, links). Kein Text im Bild.",
         lernhinweise="Hilft beim Zuordnen der Diuretika-Angriffsorte (Schleifendiuretika – Henle-Schleife, Thiazide – distaler Tubulus, Aldosteronantagonisten – Sammelrohr) und beim Verständnis von GFR, Rückresorption und Harnkonzentrierung."),
    dict(pid=1152, titel_en="Liver and gallbladder", kat="Other digestive system", view=V + "liver-and-gallbladder/", png=U + "2016/10/foie_vesicule.png",
         fachgebiet="Anatomie; Gastroenterologie; Viszeralchirurgie", koerperregion="Rechter Oberbauch (Leber, Gallenblase, Gallenwege)",
         befund_kurz="Leber-Gallenblase", titel="Leber mit Gallenblase und extrahepatischen Gallenwegen",
         diagnose="Anatomie von Leber, Gallenblase und Gallenwegen",
         beschreibung="Vektorillustration der bräunlich-violetten Leber von ventral (leicht von kaudal) mit großem rechtem Leberlappen (links im Bild) und spitz zulaufendem linkem Lappen; die Unterfläche mit Leberpforte ist angedeutet. Die grüne Gallenblase liegt im Gallenblasenbett an der Unterseite des rechten Lappens; ihr Ductus cysticus vereinigt sich mit dem Ductus hepaticus communis zum grünen Ductus choledochus, der nach kaudal zieht. An der Leberpforte sind außerdem die Leberarterie (orangerot, mit angeschnittenen Enden) und die blaue Pfortader dargestellt. Kein Text im Bild.",
         lernhinweise="Grundlage für Fälle zu Cholezystolithiasis, Cholezystitis, Choledocholithiasis und Verschlussikterus; das Calot-Dreieck (Ductus cysticus, Ductus hepaticus communis, Leberunterrand) lässt sich hier gut erklären."),
    dict(pid=1224, titel_en="Complete digestive apparatus", kat="Other digestive system", view=V + "complete-digestive-apparatus-anatamoical/", png=U + "2016/10/syst_dig_complet_coupe.png",
         fachgebiet="Anatomie; Gastroenterologie", koerperregion="Kopf, Hals, Thorax und Abdomen (gesamter Verdauungstrakt)",
         befund_kurz="Verdauungstrakt-Uebersicht", titel="Gesamter Verdauungstrakt (Übersicht)",
         diagnose="Anatomie des Verdauungssystems",
         beschreibung="Hochformatige Übersichtsillustration des Verdauungstrakts vor einer Kopf-Umrisszeichnung im Profil (Blick nach links): Mund- und Nasenhöhle mit Zunge und Rachen im Sagittalschnitt, darunter die lange Speiseröhre durch den Thorax mit einem kurzen Aortenabschnitt dahinter. Im Oberbauch liegen die braune Leber mit grüner Gallenblase und Gallenwegen, der eröffnete Magen mit sichtbarer Schleimhaut, dahinter die violette Milz, Pankreas und Duodenum sowie rote und blaue Gefäße. Den Mittelbauch füllen Dünndarmschlingen (eine Schlinge eröffnet), umrahmt vom Kolon mit Haustren – Colon ascendens mit Zäkum und Appendix (patientenseitig rechts unten, im Bild links), Colon transversum, descendens und sigmoideum – sowie dem Rektum. Kein Text im Bild.",
         lernhinweise="Orientierungsbild für Leitsymptome wie Dysphagie, Oberbauchschmerz, Ikterus oder Appendizitis. Sehr schmales Hochformat – in der App am besten als Ganzseitenbild mit Zoom nutzen."),
    dict(pid=6149, titel_en="Functional areas of the Brain", kat="Neurology", view=V + "brain-section/", png=U + "2016/10/Cerveau_zones_fonctionnelles.png",
         fachgebiet="Neuroanatomie; Neurologie", koerperregion="Gehirn (linke Großhirnhemisphäre, Lateralansicht)",
         befund_kurz="Hirnrinde-funktionelle-Areale", titel="Funktionelle Areale der Großhirnrinde (farbcodiert)",
         diagnose="Funktionelle Gliederung des Kortex",
         beschreibung="Laterale Ansicht der linken Großhirnhemisphäre (frontal links, okzipital rechts) mit Kleinhirn (grau-rosa) und Hirnstamm (rosa) unten; Gyri und Sulci sind stilisiert gezeichnet. Die Rinde ist ohne Legende in kräftig farbige Felder gegliedert, die nach ihrer Lage am ehesten folgenden Arealen entsprechen: magenta präfrontaler Kortex, grün und dunkelblau weitere frontale Felder (prämotorischer Kortex, unterer Frontalgyrus/Broca-Region), rot Gyrus praecentralis (primär motorisch), hellblau Gyrus postcentralis (primär somatosensibel), orange und violett parietale Assoziationsfelder. Gelb ist der Temporallappen mit einem grünen Band im Bereich des oberen Temporalgyrus (Hörrinde/Wernicke-Region), rosaviolett der Okzipitallappen (Sehrinde). Kein Text im Bild.",
         lernhinweise="Da keine Legende vorhanden ist, muss die Zuordnung der Farben im Fall- oder Quiztext erklärt werden. Gut für Fragen zu Ausfallsyndromen (z. B. motorische Aphasie bei Läsion im unteren Frontalgyrus der dominanten Hemisphäre, kontralaterale Parese bei Läsion des Gyrus praecentralis)."),
    dict(pid=6115, titel_en="Ischemic Stroke", kat="Neurology", view=V + "stroke-overview/", png=U + "2016/10/AVC_thrombo.png",
         fachgebiet="Neurologie; Notfallmedizin", koerperregion="Gehirn (Großhirn, koronare Schnittebene)",
         befund_kurz="Ischaemischer-Schlaganfall", titel="Ischämischer Schlaganfall im Versorgungsgebiet der A. cerebri media (Schema)",
         diagnose="Ischämischer Schlaganfall",
         beschreibung="Schematischer koronarer (frontaler) Schnitt durch das Großhirn mit grauer Rinde, heller weißer Substanz, den grauen Seitenventrikeln in der Mitte und kleinen Gefäßquerschnitten im Interhemisphärenspalt und an der Hirnbasis. In der linken Bildhälfte ist die normale arterielle Versorgung rot dargestellt: Die A. cerebri media zieht von der Basis nach lateral und gibt kortikale Äste sowie aufsteigende lentikulostriäre Äste in die Stammganglienregion ab. In der rechten Bildhälfte sind dieselben Gefäße blau gefärbt und ihr Versorgungsgebiet – laterale Rinde, Marklager und tiefe Stammganglienregion – hellblau schattiert; dies markiert das minderperfundierte, ischämische Territorium. Kein Text im Bild.",
         lernhinweise="Ein Mediainfarkt führt typischerweise zu kontralateraler, brachiofazial betonter Hemiparese und Hemihypästhesie, bei Befall der dominanten Hemisphäre zusätzlich zur Aphasie. Die Körperseite (rechts/links) ist im Schema nicht festgelegt."),
    dict(pid=5797, titel_en="Vertebral column", kat="Rheumatology", view=V + "overview-vertebral-column/", png=U + "2016/10/Espace_epidural.png",
         fachgebiet="Anatomie; Orthopädie; Anästhesiologie; Neurologie", koerperregion="Lendenwirbelsäule und Spinalkanal",
         befund_kurz="LWS-Sagittalschnitt-Epiduralraum", titel="Lendenwirbelsäule im Medianschnitt mit Spinalkanal und Epiduralraum",
         diagnose="Anatomie der Lendenwirbelsäule, des Spinalkanals und des Epiduralraums",
         beschreibung="Schematischer Medianschnitt durch die untere Lendenwirbelsäule, ventral links und dorsal rechts im Bild. Links liegen die Wirbelkörper mit gelblich-braun gesprenkelter Spongiosa und dazwischen die blau dargestellten Bandscheiben; rechts die angeschnittenen Dornfortsätze mit grau-weißen Bändern und ganz außen ein rosafarbener Haut-/Weichteilsaum. Im Spinalkanal verläuft das gelbe Nervenfaserbündel (Cauda equina) im dunkel begrenzten Duralsack, umgeben vom grauen Epiduralraum; in jeder Etage zweigt eine gelbe Nervenwurzel nach ventral-kaudal ab. Kein Text im Bild.",
         lernhinweise="Geeignet zur Erklärung von Lumbalpunktion und Periduralanästhesie (Zugang zwischen den Dornfortsätzen, Epiduralraum vor dem Duralsack) sowie von Bandscheibenvorfällen mit Wurzelkompression."),
    dict(pid=5691, titel_en="Normal joint", kat="Rheumatology", view=V + "normal-joint/", png=U + "2016/10/Articulation_normale.png",
         fachgebiet="Anatomie; Orthopädie; Rheumatologie", koerperregion="Gelenk (schematisches Synovialgelenk)",
         befund_kurz="Gelenk-normal", titel="Gesundes Synovialgelenk im Längsschnitt",
         diagnose="Normales Synovialgelenk",
         beschreibung="Schematischer Längsschnitt durch ein Synovialgelenk mit zwei gegenüberliegenden Knochenenden aus beigefarbener, braun gesprenkelter Spongiosa. Beide Gelenkflächen sind von einer gleichmäßig dicken, hellblauen Knorpelschicht überzogen; der dazwischenliegende Gelenkspalt ist regelmäßig weit und als dunkelrote Gelenkhöhle mit seitlichen keilförmigen Gewebefalten dargestellt. Außen umschließt eine graue fibröse Gelenkkapsel mit innen anliegender rosafarbener Synovialmembran das Gelenk. Kein Text im Bild; kleines Format.",
         lernhinweise="Vergleichsbild zum Arthrose-Bild derselben Serie (identische Perspektive): auf erhaltene Knorpeldicke und gleichmäßigen Gelenkspalt achten."),
    dict(pid=5689, titel_en="Osteoarthritis", kat="Rheumatology", view=V + "osteoarthritis-3/", png=U + "2016/10/Articulation_arthrose.png",
         fachgebiet="Orthopädie; Rheumatologie", koerperregion="Gelenk (schematisches Synovialgelenk)",
         befund_kurz="Arthrose", titel="Arthrose im Längsschnitt durch ein Synovialgelenk",
         diagnose="Arthrose (Osteoarthrose)",
         beschreibung="Derselbe schematische Gelenklängsschnitt wie beim Normalbefund der Serie, jedoch mit arthrotischen Veränderungen: Der hellblaue Gelenkknorpel ist zentral weitgehend aufgebraucht und nur randständig in Resten erhalten. Die Knochenoberflächen sind unregelmäßig, der Gelenkspalt ist verschmälert und unregelmäßig begrenzt. In der dunkelroten Gelenkhöhle liegen zahlreiche kleine hellblaue und beige Knorpel- bzw. Knochenfragmente (Detritus). Kapsel und Synovialmembran entsprechen dem Normalbild; kein Text im Bild, kleines Format.",
         lernhinweise="Radiologisches Korrelat: Gelenkspaltverschmälerung, subchondrale Sklerose, Osteophyten und Geröllzysten; klinisch Anlauf- und Belastungsschmerz. Abgrenzung zur rheumatoiden Arthritis (Synovitis, Erosionen) – dazu enthält die Servier-Serie eigene Bilder."),
    dict(pid=4181, titel_en="Skin", kat="Dermatology", view=V + "skin/", png=U + "2016/10/peau.png",
         fachgebiet="Dermatologie; Histologie", koerperregion="Haut",
         befund_kurz="Haut-Schichten", titel="Aufbau der Haut (3D-Blockschema)",
         diagnose="Anatomie und Schichten der Haut",
         beschreibung="Dreidimensionales Blockdiagramm eines Hautausschnitts mit drei Schichten: oben die beigefarbene, mehrschichtige Epidermis mit rosa Basalzellschicht und welliger Grenze zur Dermis (Papillen), darunter die hellblaue Dermis und unten die gelbe Subkutis mit Fettgewebe. Rechts ein Haarfollikel mit braunem Haarschaft, violetter Haarwurzel und Papille sowie seitlich ansitzender Talgdrüse; daneben eine dunkelgrüne, geknäuelte ekkrine Schweißdrüse, deren Ausführungsgang spiralig zur Hautoberfläche zieht (Schweißtropfen an der Oberfläche). In der Dermis liegen rote Arterien und graublaue Venen mit Kapillarschlingen, gelbe freie Nervenendigungen bis in die Epidermis, ovale Tastkörperchen in den Papillen, kugelige Rezeptoren an Nervenfasern und links unten ein großes, zwiebelschalenartiges Lamellenkörperchen (Vater-Pacini). Kein Text im Bild.",
         lernhinweise="Grundlage für Verbrennungstiefen (Grad 1–3 je nach betroffener Schicht), Hauttumoren (Basalzellschicht, Melanozyten) und Wundheilung; für Quizfragen eignen sich Hautanhangsgebilde und Mechanorezeptoren."),
    dict(pid=2342, titel_en="Neutrophil granulocyte", kat="Immunology and haematology", view=V + "smart-neutrophil-granulocyte/", png=U + "2016/10/neutrophile_04.png",
         fachgebiet="Hämatologie; Immunologie", koerperregion="Blut (Zellebene)",
         befund_kurz="Neutrophiler-Granulozyt", titel="Neutrophiler Granulozyt (Schema)",
         diagnose="Neutrophiler (segmentkerniger) Granulozyt",
         beschreibung="Schematische Einzelzelldarstellung eines neutrophilen Granulozyten: rundliche Zelle mit blassrosa Zytoplasma und zahlreichen kleinen, hellen Granula. Der dunkel weinrote Zellkern ist in mehrere (etwa vier bis fünf) unregelmäßige Segmente gegliedert, die über dünne Chromatinbrücken verbunden sind. Glanzpunkte deuten eine räumliche Form an. Kein Text im Bild; kleines Format.",
         lernhinweise="Typisch ist der segmentierte Kern (meist 3–5 Segmente). Eine Linksverschiebung (vermehrt stabkernige Formen) spricht für eine akute bakterielle Infektion, eine Übersegmentierung (> 5 Segmente) z. B. für Vitamin-B12- oder Folsäuremangel."),
    dict(pid=6461, titel_en="Atheroma", kat="Arteries", view=V + "atheroma-9/", png=U + "2016/10/Artere_proco.png",
         fachgebiet="Kardiologie; Angiologie; Pathologie", koerperregion="Arterie (Gefäßwand und Lumen)",
         befund_kurz="Atherom-mit-Thrombus", titel="Arterie mit Atherom und aufgelagertem Thrombus (Querschnitt)",
         diagnose="Atherosklerotische Plaque (Atherom) mit Atherothrombose",
         beschreibung="Schräg-räumliche Darstellung eines quer angeschnittenen Arteriensegments mit rosa-orangefarbener Außenseite. Am Schnittrand sind die Wandschichten erkennbar (Adventitia außen, Media mit konzentrischen Muskelzügen, Intima innen). Eine große, exzentrische gelbe Plaque mit dunkler gelben Lipid-/Nekrosearealen verdickt die Intima über fast den gesamten Umfang und engt das Lumen stark ein. Der Plaque sitzt ein violett-grauer, höckeriger Thrombus auf, sodass oben rechts nur ein kleines, sichelförmiges weißes Restlumen bleibt. Kein Text im Bild.",
         lernhinweise="Veranschaulicht die Atherothrombose als gemeinsame Endstrecke von akutem Koronarsyndrom, ischämischem Schlaganfall und akuter Extremitätenischämie (Plaqueruptur mit Thrombusbildung). Begriffe Intima/Media/Adventitia und Stenosegrad lassen sich daran erklären."),
    dict(pid=3307, titel_en="Normal thyroid", kat="Glands", view=V + "normal-thyroid/", png=U + "2016/10/Thyroide_normale.png",
         fachgebiet="Endokrinologie; Anatomie", koerperregion="Vorderer Hals (Schilddrüse)",
         befund_kurz="Schilddruese-normal", titel="Normale Schilddrüse in der Halsansicht von vorn",
         diagnose="Schilddrüse, Normalbefund",
         beschreibung="Vektorillustration von Hals und unterem Gesicht von vorn als zarte Umrisszeichnung (Nase, Lippen, Kinn, Halskontur und Konturen der Mm. sternocleidomastoidei angedeutet; keine identifizierbare Person). Die rosafarbene, feinlappige Schilddrüse liegt mit zwei Seitenlappen und schmalem Isthmus vor der Trachea mit hellblauen Knorpelspangen, unmittelbar unterhalb des hellblauen Schildknorpels des Kehlkopfs. Die Drüse ist normal groß, symmetrisch und ohne Knoten. Kein Text im Bild.",
         lernhinweise="Vergleichsbild zu den Servier-Bildern „Hyperthyroidism“ und „Hypothyroidism“ derselben Serie; geeignet zur Erklärung von Palpation (Verschieblichkeit beim Schlucken) und Struma."),
    dict(pid=19421, titel_en="Pancreas Anatomy and Physiology", kat="Gastroenterology", view=V + "pancreas-anatomy-and-physiology-2/", png=U + "2025/09/Pancreas-Anatomy-and-Physiology-2.png",
         fachgebiet="Anatomie; Gastroenterologie; Endokrinologie", koerperregion="Oberbauch/Retroperitoneum (Pankreas, Duodenum, Milz)",
         befund_kurz="Pankreas-Anatomie", titel="Pankreas mit Gangsystem, Duodenum und Milz",
         diagnose="Anatomie des Pankreas (Gangsystem, Langerhans-Inseln, Lagebeziehungen)",
         beschreibung="Vektorillustration des Pankreas von ventral: Der gelbe, läppchenförmige Drüsenkörper liegt mit dem Kopf in der C-förmigen, rosafarbenen Duodenalschlinge (absteigender Teil mit eröffnetem Fenster, Schleimhautfalten sichtbar) und reicht mit dem Schwanz bis an die violette Milz. Das Organ ist teiltransparent gezeichnet, sodass der olivgrüne Ductus pancreaticus mit Seitenästen, der von kranial einmündende Ductus choledochus und drei kreisförmige Langerhans-Inseln sichtbar sind. Dahinter verlaufen senkrecht Aorta (rot) und V. cava inferior (blau), entlang des Pankreasoberrands die geschlängelte A. lienalis (rot) zur Milz sowie blaue Venen; hinter dem Duodenum liegende Gefäßabschnitte sind gestrichelt. Kein Text im Bild.",
         lernhinweise="Hilft beim Verständnis der biliären Pankreatitis (gemeinsame Mündung von Ductus choledochus und Ductus pancreaticus an der Papilla duodeni major) und des Pankreaskopfkarzinoms mit schmerzlosem Ikterus (Courvoisier-Zeichen)."),
    dict(pid=5557, titel_en="Female genital apparatus", kat="Reproductive system", view=V + "genital-apparatus/", png=U + "2016/10/app_fem.png",
         fachgebiet="Gynäkologie; Anatomie; Urologie", koerperregion="Weibliches Becken",
         befund_kurz="weibliches-Genitale", titel="Weibliche innere Geschlechtsorgane mit Harnblase (Frontalansicht)",
         diagnose="Anatomie der weiblichen Geschlechtsorgane",
         beschreibung="Frontale Ansicht eines weiblichen Unterbauchs bzw. Beckens als zarte Körperumrisszeichnung mit Nabel und angedeuteten Leistenlinien. Eingezeichnet sind der rosafarbene Uterus mit Fundus und Korpus, beidseits die Tuben mit Fimbrientrichtern und die dunkelrosa Ovarien sowie darunter Zervix und Vagina. Vor bzw. unter dem Uterus liegt die beigefarbene Harnblase, in die von kranial die beiden Ureteren münden und von der nach kaudal die Urethra abgeht. Äußere Genitalien sind nur als Umriss angedeutet; kein Text im Bild.",
         lernhinweise="Orientierungsbild für Fälle zu Unterbauchschmerz (Extrauteringravidität, Adnexitis, Ovarialtorsion) und Harnwegsinfekt (kurze weibliche Urethra); Lagebeziehung von Uterus und Harnblase beachten."),
    dict(pid=5559, titel_en="Male genital apparatus", kat="Reproductive system", view=V + "penis/", png=U + "2016/10/app_masc.png",
         fachgebiet="Urologie; Andrologie; Anatomie", koerperregion="Männliches Becken und äußeres Genitale",
         befund_kurz="maennliches-Genitale", titel="Männliche Geschlechtsorgane mit Harnblase (Frontalansicht)",
         diagnose="Anatomie der männlichen Geschlechtsorgane",
         beschreibung="Frontale, leicht schräge Ansicht eines männlichen Unterbauchs bzw. Beckens als Körperumrisszeichnung. Dargestellt sind die beigefarbene Harnblase mit den von kranial einmündenden Ureteren, dahinter die dunkelrosa Samenbläschen und unterhalb der Blase die Prostata. Die beiden Samenleiter ziehen als dünne beige Schläuche von den Hoden schleifenförmig über die Blase nach dorsal. Der Penis ist rosafarben mit Schwellkörpern und Glans gezeichnet, darunter liegen beide Hoden mit Nebenhoden im angedeuteten Skrotum. Kein Text im Bild.",
         lernhinweise="Geeignet für Fälle zu benigner Prostatahyperplasie (Harnabflussstörung durch die Prostata unterhalb der Blase), Hodentorsion und Epididymitis; schematische, nicht explizite Lehrdarstellung."),
    dict(pid=4270, titel_en="Eye structure", kat="Visual system", view=V + "eye-structure/", png=U + "2016/10/Eye-structure.png",
         fachgebiet="Ophthalmologie; Anatomie", koerperregion="Auge (Bulbus oculi)",
         befund_kurz="Auge-Sagittalschnitt", titel="Augapfel im Längsschnitt (Seitenansicht)",
         diagnose="Anatomie des Auges",
         beschreibung="Seitliche Schnittdarstellung des Augapfels mit Blickrichtung nach rechts: vorn (rechts) die hellblaue Hornhaut, dahinter Vorderkammer, Iris und die beigefarbene, bikonvexe Linse mit Ziliarkörper. Die graue Sklera umgibt den Bulbus; ein Ausschnitt der Bulbuswand gibt den Blick auf die orangefarbene Netzhaut mit roten Arterien und blauvioletten Venen frei, die von der Papille ausstrahlen, unten ist die Schichtung der Bulbuswand angeschnitten. Links verlässt der Sehnerv mit Zentralgefäßen den Bulbus; oben und unten sind angeschnittene äußere Augenmuskeln (rosa) dargestellt. Kein Text im Bild.",
         lernhinweise="Grundlage für Fälle zu Katarakt (Linse), Glaukom (Kammerwinkel), Netzhautablösung und Zentralarterienverschluss; die Servier-Serie enthält passende Pathologie-Bilder (z. B. Katarakt, Glaukom, diabetische Retinopathie)."),
    dict(pid=4364, titel_en="Ear", kat="Otolaryngology", view=V + "ear/", png=U + "2016/10/Oreille.png",
         fachgebiet="HNO-Heilkunde; Anatomie", koerperregion="Ohr und Felsenbein",
         befund_kurz="Ohr-Frontalschnitt", titel="Ohr im Frontalschnitt (äußeres Ohr, Mittelohr, Innenohr)",
         diagnose="Anatomie des Ohres",
         beschreibung="Frontalschnitt durch das Ohr, lateral links und medial rechts im Bild. Links die Ohrmuschel mit hellgrauen Knorpelanteilen und der äußere Gehörgang, der zum grau-weißen, trichterförmigen Trommelfell führt. Dahinter liegt die rosafarbene Paukenhöhle mit den olivbraunen Gehörknöchelchen (Hammer, Amboss, Steigbügel) und der nach unten-medial ziehenden Ohrtrompete (Tuba auditiva). Im spongiös gezeichneten Felsenbein befinden sich das violette Innenohr mit Bogengängen, Vestibulum und Schnecke (Cochlea) sowie der gelbe N. vestibulocochlearis, der nach medial zieht; oben rechts der blassrosa Schädelinnenraum, oben links Kopfhaar. Kein Text im Bild.",
         lernhinweise="Gut zur Unterscheidung von Schallleitungsstörung (äußeres Ohr/Mittelohr) und Schallempfindungsstörung (Innenohr/Hörnerv) sowie für Otitis media (Belüftung über die Tuba auditiva)."),
    dict(pid=1252, titel_en="Bacterium", kat="Infectiology", view=V + "smart-bacterium-cell/", png=U + "2016/10/bacterie_o.png",
         fachgebiet="Mikrobiologie; Infektiologie", koerperregion="entfällt (Mikroorganismus)",
         befund_kurz="Bakterienzelle-Aufbau", titel="Aufbau einer Bakterienzelle (Stäbchen, Schema)",
         diagnose="Aufbau einer prokaryotischen Zelle (Bakterium)",
         beschreibung="Schematische Darstellung eines stäbchenförmigen Bakteriums, teilweise aufgeschnitten. Von außen nach innen sind eine gelbgrüne Kapsel, eine hellere Zellwandschicht und die blau-rosa gezeichnete Zellmembran zu erkennen; im hellen Zytoplasma liegen das grüne, knäuelförmige Kernäquivalent (Nukleoid, DNA) und zahlreiche magentafarbene Ribosomen. Die Oberfläche trägt viele dünne, weiße Pili (Fimbrien), an einem Pol entspringt eine lange, orangerote Geißel (Flagellum), die in der Zellhülle verankert ist. Generisches Schema ohne bestimmte Spezies; kein Text im Bild.",
         lernhinweise="Strukturen als Angriffspunkte von Antibiotika erklären: Zellwand (Betalaktame, Glykopeptide), Ribosomen (Makrolide, Aminoglykoside, Tetrazykline), DNA (Fluorchinolone); Kapsel und Pili als Virulenzfaktoren."),
    dict(pid=4036, titel_en="Perfusion", kat="Equipment", view=V + "perfusion-overview/", png=U + "2016/10/Perfusion_poche.png",
         fachgebiet="Pflege; Notfallmedizin; Innere Medizin", koerperregion="entfällt (Medizinprodukt)",
         befund_kurz="Infusionsbeutel-Infusionsstaender", titel="Infusionsbeutel am Infusionsständer",
         diagnose="Intravenöse Infusion (Infusionsbeutel und Infusionsständer)",
         beschreibung="Vektorillustration eines Infusionsständers mit grauem Metallrohr, gelbem unterem Rohrabschnitt mit schwarzer Feststellschraube und zwei Haken am oberen Querbügel. Am rechten Haken hängt ein transparenter Kunststoff-Infusionsbeutel mit hellblauer Flüssigkeit und Aufhängeöse. Am unteren Beutelende befinden sich zwei Anschlussstutzen; an einem ist ein Infusionsschlauch angeschlossen, der nach unten aus dem Bild führt. Keine Beschriftung des Beutels, kein Text im Bild.",
         lernhinweise="Neutrales Bild für Fälle zu Volumentherapie, Elektrolytsubstitution oder i.v.-Antibiose; Art, Menge und Laufgeschwindigkeit der Lösung im Falltext angeben."),
]


def main():
    m = kt.Manifest(KEY)
    for b in BILDER:
        fn = b["png"].rsplit("/", 1)[-1]
        raw = RAW / f"{b['pid']}_{fn}"
        if not raw.exists():
            kt.download(b["png"], raw)
            time.sleep(1.5)  # Server schonen
        dest = STAGING / f"Servier_{b['pid']}_{kt.slug(b['befund_kurz'])}.png"
        with Image.open(raw) as im:
            im.load()
            size = im.size
            if max(size) > 2048:
                kt.save_png(im, dest)  # verkleinert auf 2048 px (Alphakanal bleibt erhalten)
                with Image.open(dest) as im2:
                    neu = im2.size
                bearbeitung = (f"proportional verkleinert von {size[0]} × {size[1]} px auf {neu[0]} × {neu[1]} px "
                               "(längste Seite 2048 px, Lanczos); sonst unverändert, Transparenz erhalten")
                nennung_zusatz = ", bearbeitet (verkleinert)"
            else:
                shutil.copyfile(raw, dest)  # Originaldatei unverändert
                bearbeitung = "unverändert"
                nennung_zusatz = ""
        hinweise = HINWEIS_ALLG
        if b["pid"] == 6227:
            hinweise = "Text im Bild: nur die chemischen Formeln „CO2“ und „O2“. " + hinweise
        else:
            hinweise = "Keine Beschriftungen/kein Text im Bild. " + hinweise
        if max(size) < 500:
            hinweise = f"Kleines Originalformat ({size[0]} × {size[1]} px) – nicht vergrößern. " + hinweise
        m.add(
            quelle_key=KEY,
            staging_datei=str(dest),
            fachgebiet=b["fachgebiet"],
            modalitaet=MODALITAET,
            modalitaet_kurz="Illustration",
            koerperregion=b["koerperregion"],
            befund_kurz=b["befund_kurz"],
            titel=b["titel"],
            diagnose=b["diagnose"],
            beschreibung=b["beschreibung"],
            lernhinweise=b["lernhinweise"],
            patient=PATIENT,
            label_original=f"{b['titel_en']} (SMART-Kategorie: {b['kat']})",
            original_id=f"{fn} (SMART-Bild-ID {b['pid']})",
            original_url=b["png"],
            datensatz_url=b["view"],
            lizenz=LIZENZ,
            lizenz_url=LIZENZ_URL,
            urheber=URHEBER,
            namensnennung=("Bild: Servier Medical Art (https://smart.servier.com), lizenziert unter CC BY 4.0 "
                           "(https://creativecommons.org/licenses/by/4.0/)" + nennung_zusatz),
            zitation=(f"Les Laboratoires Servier. Servier Medical Art (SMART): „{b['titel_en']}“ [{fn}]. "
                      f"Online-Bildbibliothek, {b['view']} (abgerufen am {ABRUF}). Lizenz: CC BY 4.0."),
            bearbeitung=bearbeitung,
            hinweise=hinweise,
            geprueft=GEPRUEFT,
        )
        print("ok", dest.name, size)
    print(len(m.entries()), "Einträge in", m.path)


if __name__ == "__main__":
    main()
