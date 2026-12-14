"""OpenStax „Anatomy and Physiology 2e“ – kuratierte Lehrbuch-Illustrationen für Klinik Trainer.

Quelle
------
Buch: https://openstax.org/details/books/anatomy-and-physiology-2e (OpenStax, Rice University, 2022;
Senior Contributing Authors J. Gordon Betts, Peter Desaix, Eddie Johnson, Jody E. Johnson, Oksana Korol,
Dean Kruse, Brandon Poe, James A. Wise, Mark Womble, Kelly A. Young).
Quelldateien: GitHub-Repositorium ``openstax/osbooks-anatomy-physiology`` (CNXML-Module + ``media/``).
Bilder werden direkt über raw.githubusercontent.com aus einem FESTEN Commit geladen (unveränderliche URL).

Lizenz – WICHTIG (am Original verifiziert am 14.12.2026)
--------------------------------------------------------
- Aktueller Stand (Branch main, seit Commit fdfa6e2 vom 19.03.2026 „updating license to CC BY NC-SA“):
  LICENSE = „Attribution-NonCommercial-ShareAlike 4.0 International“ → für Klinik Trainer NICHT nutzbar.
- Letzter Commit unter CC BY 4.0: b0058a743bdd2cc08196abaaa7d5469970c0d80c (11.03.2026, „fixed alt text“).
  Dort: LICENSE = „Attribution 4.0 International“; collections/anatomy-and-physiology-2e.collection.xml:
  <md:license url="http://creativecommons.org/licenses/by/4.0/">; Vorwort (modules/m46844):
  „Anatomy and Physiology 2e is licensed under a Creative Commons Attribution 4.0 International (CC BY)
  license, which means that you can distribute, remix, and build upon the content, as long as you provide
  attribution to OpenStax and its content contributors.“
- CC BY 4.0 ist unwiderruflich (Lizenztext Abschnitt 2(a)(1) „irrevocable“, Abschnitt 6(c): Lizenzgeber
  kann später andere Bedingungen anbieten, „however, doing so will not terminate this Public License“).
  Deshalb werden AUSSCHLIESSLICH Dateien aus Commit b0058a7 verwendet (Git-Blob-ID wird geprüft).
- Nur Abbildungen ohne Fremd-Credit in der Bildunterschrift (keine „credit: …“, keine Mikrofotos der
  University of Michigan o. Ä.) und ohne eingebettete Fotos.

Aufbereitung
------------
JPEG-Originale mit RGB-Farbraum und längster Seite ≤ 2048 px werden bytegleich kopiert („unverändert“).
Sonst (CMYK-Farbraum, > 2048 px, beschädigtes Dateiende): dekodieren, ggf. CMYK → sRGB (eingebettetes
ICC-Profil), ggf. auf 2048 px verkleinern (Lanczos) und verlustfrei als PNG speichern (Grafik → PNG).

Aufruf:  python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/OpenStax.py
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import hashlib
import io
import shutil
import time
import urllib.parse

from PIL import Image, ImageCms, ImageFile

KEY = "OpenStax"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
ABRUF = "14.12.2026"

SHA = "b0058a743bdd2cc08196abaaa7d5469970c0d80c"   # letzter Commit unter CC BY 4.0 (11.03.2026)
REPO = "openstax/osbooks-anatomy-physiology"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{SHA}/media/"
BUCH_URL = "https://openstax.org/details/books/anatomy-and-physiology-2e"

LIZENZ = "CC BY 4.0"
LIZENZ_URL = kt.LIZENZ_URLS[LIZENZ]
URHEBER = ("OpenStax, Rice University (Houston, TX); Senior Contributing Authors: J. Gordon Betts, "
           "Peter Desaix, Eddie Johnson, Jody E. Johnson, Oksana Korol, Dean Kruse, Brandon Poe, "
           "James A. Wise, Mark Womble, Kelly A. Young")
AUTOREN_ZIT = ("Betts JG, Desaix P, Johnson E, Johnson JE, Korol O, Kruse D, Poe B, Wise JA, Womble M, "
               "Young KA")
MODALITAET = "Medizinische Illustration (Lehrbuchabbildung im Vektorgrafik-Stil, beschriftet)"
PATIENT = "entfällt (Illustration)"
GEPRUEFT = "Ja – Bildinhalt visuell geprüft (KI-Sichtung), ärztliche Freigabe empfohlen"

HINWEIS_LIZENZ = (
    "LIZENZSTATUS BEACHTEN: Verwendet wird ausschließlich die Fassung der OpenStax-Quelldateien vom "
    "11.03.2026 (GitHub openstax/osbooks-anatomy-physiology, Commit b0058a7), die laut LICENSE-Datei, "
    "Collection-Metadaten und Vorwort unter CC BY 4.0 stand. Seit 19.03.2026 steht die aktuelle Buchfassung "
    "unter CC BY-NC-SA 4.0 (kommerzielle Nutzer sollen OpenStax kontaktieren). Die CC-BY-4.0-Lizenz der "
    "älteren Fassung ist unwiderruflich (Lizenztext Abschn. 2(a)(1) und 6(c)); Bilddatei daher nur aus "
    "dieser Fassung (Original-URL mit Commit) verwenden, nicht durch Dateien der aktuellen Buchfassung "
    "ersetzen. Vor Veröffentlichung juristische Kurzprüfung empfohlen. "
)
HINWEIS_ALLG = (
    "Beschriftungen im Bild englisch. Namen und Logos von OpenStax und Rice University sind Marken und "
    "nicht von der CC-Lizenz umfasst; sie dürfen nicht so verwendet werden, dass eine Billigung oder "
    "Unterstützung durch OpenStax suggeriert wird."
)

# --------------------------------------------------------------------------------------------------
# Auswahl (Abbildungsnummern nach Zählung im Buch; Titel/Unterschrift wörtlich aus dem CNXML-Modul)
# --------------------------------------------------------------------------------------------------
BILDER = [
    dict(
        num="5.2", datei="501_Structure_of_the_skin.jpg", blob="4bddf1fd47dce824ed7140abf4991e2c8866a71a",
        modul="m46060", fig_id="fig-ch05_01_01", titel_en="Layers of Skin",
        caption_en="The skin is composed of two main layers: the epidermis, made of closely packed epithelial cells, and the dermis, made of dense, irregular connective tissue that houses blood vessels, hair follicles, sweat glands, and other structures. Beneath the dermis lies the hypodermis, which is composed mainly of loose connective and fatty tissues.",
        fachgebiet="Anatomie; Dermatologie; Histologie",
        koerperregion="Haut (Integument)",
        befund_kurz="Hautschichten",
        titel="Aufbau der Haut – Schichten und Hautanhangsgebilde",
        diagnose="Normalanatomie der Haut: Epidermis, Dermis und Hypodermis mit Hautanhangsgebilden",
        beschreibung=(
            "Farbige, dreidimensionale Blockdarstellung eines Hautausschnitts in Schrägansicht von oben mit "
            "mehreren Haaren; rechts gliedern Klammern in Epidermis, Dermis und Hypodermis. In der rosafarbenen "
            "Dermis verlaufen rote Arterien, blaue Venen und gelbe Nervenfasern; zu sehen sind ein Haarfollikel "
            "mit Haarwurzel, Talgdrüsen und schräg ansetzendem M. arrector pili sowie eine geknäuelte ekkrine "
            "Schweißdrüse, deren Ausführungsgang an der Oberfläche mündet. Ein zwiebelschalenartiges "
            "Vater-Pacini-Körperchen liegt tief in der Dermis; die Hypodermis besteht aus gelben Fettläppchen "
            "mit dem kutanen Gefäßplexus. Englische Beschriftungen: Hair shaft, Pore of sweat gland duct, "
            "Epidermis, Dermis, Hypodermis, Arrector pili muscle, Hair follicle, Sebaceous (oil) gland, Hair root "
            "plexus, Sensory nerve fiber, Hair root, Hair follicle receptor, Adipose tissue, Motor nerve fiber, "
            "Eccrine sweat gland, Pacinian corpuscle, Cutaneous vascular plexus."),
        lernhinweise=(
            "Schichtenfolge von außen nach innen (Epidermis – Dermis – Subkutis) und Lage der Hautanhangsgebilde "
            "einprägen; Vater-Pacini-Körperchen registrieren Vibration und Druck. Klinischer Bezug: "
            "Verbrennungstiefe und Dekubitusstadien orientieren sich an diesen Schichten."),
    ),
    dict(
        num="7.20", datei="715_Vertebral_Column-408a.jpg", blob="cbedc056e7bf781239a80b842f933335a75d63a8",
        modul="m46352", fig_id="fig-ch07_03_01", titel_en="Vertebral Column",
        caption_en="The adult vertebral column consists of 24 vertebrae, plus the sacrum and coccyx. The vertebrae are divided into three regions: cervical C1–C7 vertebrae, thoracic T1–T12 vertebrae, and lumbar L1–L5 vertebrae. The vertebral column is curved, with two primary curvatures (thoracic and sacrococcygeal curves) and two secondary curvatures (cervical and lumbar curves).",
        fachgebiet="Anatomie; Orthopädie",
        koerperregion="Wirbelsäule (gesamt)",
        befund_kurz="Wirbelsäule-Abschnitte",
        titel="Wirbelsäule – Abschnitte und physiologische Krümmungen",
        diagnose="Normalanatomie der Wirbelsäule: Hals-, Brust- und Lendenwirbelsäule, Kreuz- und Steißbein",
        beschreibung=(
            "Zwei braune Körpersilhouetten ohne Gesichtszüge: links Frontalansicht mit eingezeichneter "
            "Wirbelsäule, rechts Seitenansicht (Blick von rechts) mit den physiologischen Krümmungen. Die Wirbel "
            "sind weiß gezeichnet und je Abschnitt nummeriert (C1–C7, T1–T12, L1–L5), darunter Kreuz- und "
            "Steißbein. Klammern ordnen die Abschnitte zu: „7 Cervical vertebrae (C1–C7) form cervical curve“, "
            "„12 Thoracic vertbrae (T1–T12) form thoracic curve“, „5 Lumbar vertebrae (L1–L5) form lumbar "
            "curve“ und „Fused vertebrae of sacrum and coccyx form sacrococcygeal curve“; links zusätzlich "
            "Intervertebral disc, Sacrum und Coccyx. In der Seitenansicht sind Hals- und Lendenlordose sowie "
            "Brust- und Sakralkyphose gut zu erkennen."),
        lernhinweise=(
            "Wirbelzahl je Abschnitt (7 – 12 – 5) und primäre (kyphotische) gegenüber sekundären (lordotischen) "
            "Krümmungen merken. Klinischer Bezug: Höhenlokalisation bei Bandscheibenvorfall und Wirbelfraktur, "
            "Punktionshöhe bei Lumbalpunktion."),
        hinweise_extra="Tippfehler im Original: „Thoracic vertbrae“.",
    ),
    dict(
        num="8.2", datei="801_Appendicular_Skeleton.jpg", blob="656a91569c3ec0a80e77135b0fbdd795364b5834",
        modul="m46374", fig_id="fig-ch08_01_01", titel_en="Axial and Appendicular Skeletons",
        caption_en="The axial skeleton forms the central axis of the body and consists of the skull, vertebral column, and thoracic cage. The appendicular skeleton consists of the pectoral and pelvic girdles, the limb bones, and the bones of the hands and feet.",
        fachgebiet="Anatomie; Orthopädie; Unfallchirurgie",
        koerperregion="Gesamtes Skelett",
        befund_kurz="Skelett-Übersicht",
        titel="Menschliches Skelett – Achsen- und Extremitätenskelett",
        diagnose="Normalanatomie des Skeletts: Achsenskelett und Extremitätenskelett mit Schulter- und Beckengürtel",
        beschreibung=(
            "Ganzkörperskelett in Ansicht von vorn (links, „Anterior view“) und von hinten (rechts, „Posterior "
            "view“). Laut Farbschlüssel („Key“) ist das Achsenskelett (Schädel, Wirbelsäule, Brustkorb) beige, "
            "das Extremitätenskelett mit Schulter- und Beckengürtel graugrün dargestellt; Gelenkknorpel und "
            "Bandscheiben sind hellblau angedeutet. Englische Beschriftungen in der Bildmitte gelten für beide "
            "Ansichten: Skull (Cranial portion, Facial portion), Pectoral (shoulder) girdle (Clavicle, Scapula), "
            "Thoracic cage (Sternum, Ribs), Upper limb (Humerus, Ulna, Radius, Carpals, Metacarpals, Phalanges), "
            "Lower limb (Femur, Patella, Tibia, Fibula, Tarsals, Metatarsals, Phalanges); seitlich Vertebral "
            "column und Pelvic girdle (hip bones)."),
        lernhinweise=(
            "Einteilung in Achsenskelett (80 Knochen) und Extremitätenskelett (126 Knochen) – Schulter- und "
            "Beckengürtel zählen zum Extremitätenskelett, das Kreuzbein zum Achsenskelett. Gut geeignet als "
            "Übersicht zur Knochenbenennung."),
    ),
    dict(
        num="9.8", datei="907_Synovial_Joints.jpg", blob="28f3db2aa29db9c945be2dadc8eaf66816c2bbf8",
        modul="m46394", fig_id="fig-ch09_04_01", titel_en="Synovial Joints",
        caption_en="Synovial joints allow for smooth movements between the adjacent bones. The joint is surrounded by an articular capsule that defines a joint cavity filled with synovial fluid. The articulating surfaces of the bones are covered by a thin layer of articular cartilage. Ligaments support the joint by holding the bones together and resisting excess or abnormal joint motions.",
        fachgebiet="Anatomie; Orthopädie; Rheumatologie",
        koerperregion="Gelenk (Synovialgelenk, allgemein)",
        befund_kurz="Synovialgelenk",
        titel="Aufbau eines echten Gelenks (Synovialgelenk)",
        diagnose="Normalanatomie eines Synovialgelenks (Articulatio synovialis)",
        beschreibung=(
            "Schematischer Längsschnitt durch ein echtes Gelenk zwischen zwei Knochenenden, deren Inneres als "
            "spongiöser Knochen mit dunklerer Markhöhle gezeichnet ist. Die Gelenkflächen sind von "
            "bläulich-grauem Gelenkknorpel überzogen, dazwischen liegt die blassgelbe, mit Synovialflüssigkeit "
            "gefüllte Gelenkhöhle. Die Gelenkkapsel besteht aus der inneren, orange-rot gezeichneten Membrana "
            "synovialis und der äußeren, grau-blauen Membrana fibrosa. Englische Beschriftungen: Bone (2×), "
            "Articular cartilage, Articular capsule, Synovial membrane (inner), Fibrous membrane (outer), Joint "
            "cavity containing synovial fluid."),
        lernhinweise=(
            "Zweischichtige Gelenkkapsel (Membrana fibrosa außen, Membrana synovialis innen) und gefäßlosen "
            "Gelenkknorpel unterscheiden. Klinischer Bezug: Arthrose (Knorpelverlust), Arthritis/Synovitis, "
            "Gelenkerguss und Gelenkpunktion."),
    ),
    dict(
        num="10.3", datei="1007_Muscle_Fibes_(large).jpg", blob="b6a323a802952444b12a43cfe99adec652e0a724",
        modul="m46476", fig_id="fig-ch10_02_01", titel_en="The Three Connective Tissue Layers",
        caption_en="Bundles of muscle fibers, called fascicles, are covered by the perimysium. Muscle fibers are covered by the endomysium.",
        fachgebiet="Anatomie; Histologie; Physiologie",
        koerperregion="Skelettmuskulatur",
        befund_kurz="Skelettmuskel-Aufbau",
        titel="Aufbau des Skelettmuskels – Bindegewebshüllen und Muskelfaser",
        diagnose="Normalanatomie des Skelettmuskels: Epimysium, Perimysium, Endomysium, Faszikel, Muskelfaser, Myofibrillen",
        beschreibung=(
            "Dreistufige Vergrößerungsfolge in Rot- und Lachstönen, durch graue Pfeile verbunden. Oben ein "
            "angeschnittener Skelettmuskel mit Sehne, umhüllt vom Epimysium und im Querschnitt in zahlreiche "
            "Muskelfaszikel mit kleinen Gefäßen und Nerven gegliedert. In der Mitte ein Faszikel mit Perimysium "
            "und einzelnen, von Endomysium umgebenen Muskelfasern sowie einer Satellitenzelle. Unten eine "
            "einzelne Muskelfaser mit randständigen Kernen, Sarkolemm und Querstreifung; im Querschnitt dicht "
            "gepackte Myofibrillen und Mitochondrien, eine Myofibrille ist herausgezogen. Englische "
            "Beschriftungen: Skeletal muscle, Epimysium, Muscle fascicle, Perimysium, Endomysium, Satellite cell, "
            "Muscle fiber, Sarcolemma, Myofibril."),
        lernhinweise=(
            "Hierarchie Muskel → Faszikel → Muskelfaser (Zelle) → Myofibrille und die jeweilige Hülle (Epi-, "
            "Peri-, Endomysium) zuordnen. Satellitenzellen sind die Stammzellen der Muskelregeneration; die Kerne "
            "der Skelettmuskelfaser liegen randständig (Unterschied zur Herzmuskelzelle)."),
    ),
    dict(
        num="13.7", datei="1306_Lobes_of_Cerebral_CortexN.jpg", blob="2e8ee3be28258d82c1b864a39797d2880ed010c6",
        modul="m46533", fig_id="fig-ch13_02_02", titel_en="Lobes of the Cerebral Cortex",
        caption_en="The cerebral cortex is divided into four lobes. Extensive folding increases the surface area available for cerebral functions.",
        fachgebiet="Anatomie; Neurologie; Neurochirurgie",
        koerperregion="Gehirn (Großhirn, Seitenansicht)",
        befund_kurz="Hirnlappen",
        titel="Lappen der Großhirnrinde (Seitenansicht)",
        diagnose="Normalanatomie des Großhirns: Frontal-, Parietal-, Temporal- und Okzipitallappen mit Leitfurchen",
        beschreibung=(
            "Seitenansicht der linken Großhirnhemisphäre (frontal links im Bild) mit Kleinhirn und Hirnstamm. "
            "Die Lappen sind farbig abgesetzt: Frontallappen rötlich, Parietallappen grau-violett, "
            "Temporallappen blau-violett, Okzipitallappen graugrün; Kleinhirn und Hirnstamm beige. Englische "
            "Beschriftungen: Frontal lobe, Precentral gyrus, Central sulcus, Postcentral gyrus, Parietal lobe, "
            "Parieto-occipital sulcus, Lateral sulcus, Occipital lobe, Temporal lobe."),
        lernhinweise=(
            "Der Sulcus centralis trennt Frontal- (Gyrus praecentralis = primär motorischer Kortex) und "
            "Parietallappen (Gyrus postcentralis = primär somatosensibler Kortex); der Sulcus lateralis begrenzt "
            "den Temporallappen. Klinischer Bezug: Zuordnung von Schlaganfallsymptomen wie Hemiparese, Aphasie "
            "oder Hemianopsie zu Hirnregionen."),
    ),
    dict(
        num="13.23", datei="1320_The_Cranial_Nerves.jpg", blob="24ba0e21cf2c510e5de707a314c8bd6bc13e4e63",
        modul="m46553", fig_id="fig-ch13_04_05", titel_en="The Cranial Nerves",
        caption_en="The anatomical arrangement of the roots of the cranial nerves observed from an inferior view of the brain.",
        fachgebiet="Anatomie; Neurologie; HNO; Augenheilkunde",
        koerperregion="Gehirn (Hirnbasis) und Hirnnerven",
        befund_kurz="Hirnnerven",
        titel="Hirnnerven I–XII an der Hirnbasis",
        diagnose="Normalanatomie: Austritt der zwölf Hirnnerven an der Hirnbasis",
        beschreibung=(
            "Ansicht des Gehirns von basal (inferior), Stirnlappen oben, Kleinhirn und Medulla oblongata unten; "
            "das Gehirn ist beige, die Hirnnervenwurzeln sind gelb hervorgehoben. Zu erkennen sind Bulbus und "
            "Tractus olfactorius, die Sehnervenkreuzung sowie die Nervenabgänge an Mittelhirn, Pons und Medulla "
            "oblongata. Englische Beschriftungen mit römischen Ziffern: Olfactory nerve I, Optic nerve II, "
            "Oculomotor nerve III, Trochlear nerve IV, Trigeminal nerve V, Abducens nerve VI, Facial nerve VII, "
            "Vestibulocochlear nerve VIII, Glossopharyngeal nerve IX, Vagus nerve X, Accessory nerve XI, "
            "Hypoglossal nerve XII."),
        lernhinweise=(
            "Reihenfolge der Austrittsstellen von rostral nach kaudal mit Nummerierung lernen; der N. trochlearis "
            "(IV) tritt als einziger dorsal aus dem Hirnstamm aus. Klinischer Bezug: Hirnnervenprüfung in der "
            "neurologischen Untersuchung, z. B. Abduzensparese bei Hirndruck oder periphere Fazialisparese."),
    ),
    dict(
        num="14.5", datei="1404_The_Structures_of_the_Ear.jpg", blob="8bc3e5de6d2ad73bec3fd88dff41e1e675abf936",
        modul="m46577", fig_id="fig-ch14_01_04", titel_en="Structures of the Ear",
        caption_en="The external ear contains the auricle, ear canal, and tympanic membrane. The middle ear contains the ossicles and is connected to the pharynx by the Eustachian tube. The inner ear contains the cochlea and vestibule, which are responsible for audition and equilibrium, respectively.",
        fachgebiet="Anatomie; HNO",
        koerperregion="Ohr (äußeres Ohr, Mittelohr, Innenohr)",
        befund_kurz="Ohr-Aufbau",
        titel="Aufbau des Ohrs – äußeres Ohr, Mittelohr und Innenohr",
        diagnose="Normalanatomie des Ohrs",
        beschreibung=(
            "Frontalschnitt durch das Ohr mit Ohrmuschel links und Innenohr rechts im Bild; Klammern am unteren "
            "Rand gliedern in „External ear“, „Middle ear“ und „Inner ear“. Dargestellt sind Ohrmuschel und "
            "äußerer Gehörgang (hautfarben), Ohrknorpel (hellblau) und Schläfenbein (spongiös gezeichnet), das "
            "Trommelfell, die rot gefärbte Paukenhöhle mit den drei Gehörknöchelchen und der Ohrtrompete sowie "
            "Bogengänge, Vestibulum und Cochlea mit gelben Nervenfasern. Englische Beschriftungen: Auricle, Ear "
            "canal, Malleus, Incus, Stapes (attached to oval window), Vestibule, Vestibular nerve, Cochlear nerve, "
            "Round window, Cochlea, Eustachian tube, Tympanic membrane, Tympanic cavity."),
        lernhinweise=(
            "Schallleitung: Trommelfell → Hammer → Amboss → Steigbügel → ovales Fenster → Cochlea; das runde "
            "Fenster dient dem Druckausgleich. Klinischer Bezug: Otitis media und Tubenventilationsstörung, "
            "Unterscheidung Schallleitungs- vs. Schallempfindungsschwerhörigkeit, Schwindel bei "
            "Vestibularisstörung."),
    ),
    dict(
        num="14.15", datei="1413_Structure_of_the_Eye.jpg", blob="870c68830415e23f91e7e97c870540123d952325",
        modul="m46577", fig_id="fig-ch14_01_14", titel_en="Structure of the Eye",
        caption_en="The sphere of the eye can be divided into anterior and posterior chambers. The wall of the eye is composed of three layers: the fibrous tunic, vascular tunic, and neural tunic. Within the neural tunic is the retina, with three layers of cells and two synaptic layers in between. The center of the retina has a small indentation known as the fovea.",
        fachgebiet="Anatomie; Augenheilkunde",
        koerperregion="Auge (Bulbus oculi) und Orbita",
        befund_kurz="Auge-Aufbau",
        titel="Aufbau des Auges – Schnitt durch den Augapfel",
        diagnose="Normalanatomie des Augapfels (Bulbus oculi)",
        beschreibung=(
            "Längsschnitt durch den Augapfel in der Orbita, Hornhaut rechts und Sehnerv links im Bild; das "
            "Orbitafett ist gelb, oben und unten setzt je ein äußerer Augenmuskel an. Die Wandschichten sind "
            "farbig abgesetzt (Sklera weißgrau, Aderhaut rosa, Netzhaut gelb mit eingezeichneten Netzhautgefäßen); "
            "vorn liegen Hornhaut, Iris mit Pupille, Linse mit Zonulafasern, Ziliarkörper sowie vordere und "
            "hintere Augenkammer, dahinter der Glaskörperraum. Englische Beschriftungen u. a.: Superior/Inferior "
            "rectus muscle, Sclera, Choroid, Retina, Fovea centralis, Optic (II) nerve, Central retinal artery and "
            "vein, Optic disc (blind spot), Vitreous chamber, Scleral venous sinus (canal of schlemm), Suspensory "
            "ligaments, Lens, Cornea, Iris, Pupil, Posterior/Anterior chamber, Ciliary process, Ciliary muscle; "
            "Gruppenüberschriften „Posterior cavity“, „Anterior cavity (contains aqueous humor)“ und „Ciliary "
            "body“. Orientierungsangaben „Lateral“ oben und „Medial“ unten."),
        lernhinweise=(
            "Drei Wandschichten (Tunica fibrosa, vasculosa, interna) und den Kammerwasserweg (Ziliarkörper → "
            "hintere Kammer → Pupille → vordere Kammer → Schlemm-Kanal) nachvollziehen. Klinischer Bezug: "
            "Glaukom (Abflussstörung im Kammerwinkel), Papillenödem, Visusverlust bei Makulaerkrankungen."),
        hinweise_extra=(
            "Die Orientierungsangaben „Lateral“/„Medial“ passen nicht zu den als „Superior/Inferior rectus "
            "muscle“ beschrifteten Muskeln (so im Original); Schreibweise „canal of schlemm“ im Original."),
    ),
    dict(
        num="16.12", datei="1615_Locations_Spinal_Fiber_Tracts.jpg", blob="d14cf9dc191fec5e1c229f2144ee250c1423d19d",
        modul="m46640", fig_id="fig-ch16_04_01",
        titel_en="Locations of Spinal Fiber Tracts and Direction of Transmitted Information", caption_en="",
        fachgebiet="Neuroanatomie; Neurologie",
        koerperregion="Gehirn und Rückenmark (Bahnsysteme)",
        befund_kurz="Rückenmarksbahnen",
        titel="Auf- und absteigende Rückenmarksbahnen",
        diagnose="Normalanatomie: Verlauf der wichtigsten sensiblen und motorischen Bahnen zwischen Rückenmark und Großhirn",
        beschreibung=(
            "Schema mit dem Frontalschnitt einer Großhirnhemisphäre (oben, mit angedeuteten zentralen "
            "Kerngebieten) und dem Querschnitt des Rückenmarks mit gelben Spinalnervenwurzeln (unten). Grüne "
            "Linien mit nach oben gerichteten Pfeilen zeigen aufsteigende sensible Bahnen, violette Linien mit "
            "nach unten gerichteten Pfeilen absteigende motorische Bahnen; die Kreuzung der Bahnen ist "
            "schematisch dargestellt, die zugehörigen Areale im Rückenmarksquerschnitt sind farbig markiert. "
            "Englische Beschriftungen: Lateral corticospinal tract, Anterior corticospinal tract, Dorsal column, "
            "Spinothalamic tracts; Legende „Sensory“ (grün) und „Motor“ (violett)."),
        lernhinweise=(
            "Hinterstrangbahn (Feinberührung, Vibration, Lagesinn) kreuzt erst in der Medulla oblongata, der "
            "Tractus spinothalamicus (Schmerz, Temperatur) segmental im Rückenmark, der Tractus corticospinalis "
            "lateralis überwiegend in der Pyramidenkreuzung. Klinischer Bezug: dissoziierte Sensibilitätsstörung "
            "beim Brown-Séquard-Syndrom."),
        hinweise_extra="Die Originalabbildung hat keine Bildunterschrift.",
    ),
    dict(
        num="17.2", datei="1801_The_Endocrine_System.jpg", blob="38f1fa44dc4444b27ab6b21140e4614f53e07738",
        modul="m46656", fig_id="fig-ch18_01_01", titel_en="Endocrine System",
        caption_en="Endocrine glands and cells are located throughout the body and play an important role in homeostasis.",
        fachgebiet="Anatomie; Endokrinologie",
        koerperregion="Ganzkörper (endokrine Drüsen)",
        befund_kurz="Endokrine Drüsen",
        titel="Endokrines System – Lage der Hormondrüsen",
        diagnose="Normalanatomie: Übersicht der endokrinen Drüsen",
        beschreibung=(
            "Braune Körpersilhouette (Kopf im Profil nach rechts, Rumpf von vorn) mit farbig eingezeichneten "
            "Hormondrüsen. Ausschnittvergrößerungen zeigen oben einen Sagittalschnitt durch das Gehirn mit "
            "Zirbeldrüse, Hypothalamus und Hypophyse sowie rechts die Schilddrüse von vorn mit Schildknorpel, "
            "Trachea und gestrichelt angedeuteten, dorsal gelegenen Nebenschilddrüsen. Im Rumpf sind Thymus, "
            "Nebennieren auf den Nieren, Pankreas, Uterus mit Ovarien und Hoden im Skrotum dargestellt. "
            "Englische Beschriftungen: Pineal gland, Hypothalamus, Pituitary gland, „Thyroid:“ (Thyroid "
            "cartilage of the larynx, Thyroid gland, Parathyroid glands (on posterior side of thyroid), Trachea), "
            "Thymus, Adrenal glands, Pancreas, Uterus, Ovaries (female), Testes (male)."),
        lernhinweise=(
            "Lage und Haupthormone der klassischen endokrinen Drüsen zuordnen (z. B. Hypophyse – Steuerhormone, "
            "Nebenschilddrüsen – Parathormon, Nebennierenrinde – Kortisol/Aldosteron). Klinischer Bezug: "
            "Verletzung der Nebenschilddrüsen bei Schilddrüsenoperationen führt zur Hypokalzämie."),
        hinweise_extra="Weibliche und männliche Gonaden sind schematisch in einer gemeinsamen Figur eingezeichnet.",
    ),
    dict(
        num="18.4", datei="1902_Hemopoiesis.jpg", blob="91a17e5f1589db50d8ce0cf240e8048c50d57d94",
        modul="m46691", fig_id="fig-ch19_02_01", titel_en="Hematopoietic System of Bone Marrow",
        caption_en="Hemopoiesis is the proliferation and differentiation of the formed elements of blood.",
        modalitaet="Medizinische Illustration (Schema/Flussdiagramm, Lehrbuchabbildung)",
        fachgebiet="Hämatologie; Histologie; Physiologie",
        koerperregion="Knochenmark und Blut",
        befund_kurz="Hämatopoese",
        titel="Blutbildung (Hämatopoese) – Stammbaum der Blutzellen",
        diagnose="Physiologische Hämatopoese: Differenzierung der Blutzellreihen aus der hämatopoetischen Stammzelle",
        beschreibung=(
            "Flussdiagramm mit gezeichneten, überwiegend violett gefärbten Zellen auf weißem Grund. Von der "
            "multipotenten hämatopoetischen Stammzelle (Hämozytoblast) führen Pfeile zur myeloischen und zur "
            "lymphatischen Stammzelle, ein Rückpfeil zeigt die Selbsterneuerung. Myeloische Reihe: "
            "Megakaryoblast → Megakaryozyt → Thrombozyten, Proerythroblast → Retikulozyt → Erythrozyt (rot), "
            "Myeloblast → basophiler, neutrophiler und eosinophiler Granulozyt, Monoblast → Monozyt; lymphatische "
            "Reihe: Lymphoblast → NK-Zelle sowie kleiner Lymphozyt → T- und B-Lymphozyt. Englische Beschriftungen "
            "der Zellen, dazu zwei erklärende Sätze im Bild („After division, some cells remain stem cells.“ und "
            "„The remaining cell goes down one of two paths depending on the chemical signals received.“)."),
        lernhinweise=(
            "Aufteilung in myeloische und lymphatische Reihe merken; Thrombozyten sind Zytoplasmafragmente der "
            "Megakaryozyten, Retikulozyten die direkten Vorstufen der Erythrozyten (Maß der Erythropoese). "
            "Klinischer Bezug: Einteilung der Leukämien (myeloisch vs. lymphatisch), Panzytopenie bei "
            "Knochenmarkversagen."),
    ),
    dict(
        num="19.9", datei="2008_Internal_Anatomy_of_the_HeartN.jpg", blob="d0338a3b7bfa14dc7b26e571e251cbf84fa93a69",
        modul="m46676", fig_id="fig-ch20_01_08", titel_en="Internal Structures of the Heart",
        caption_en="This anterior view of the heart shows the four chambers, the major vessels and their early branches, as well as the valves. The presence of the pulmonary trunk and aorta covers the interatrial septum, and the atrioventricular septum is cut away to show the atrioventricular valves.",
        fachgebiet="Anatomie; Kardiologie; Herzchirurgie",
        koerperregion="Herz",
        befund_kurz="Herz-Innenansicht",
        titel="Herz – Kammern, Klappen und große Gefäße (eröffnet, Ansicht von vorn)",
        diagnose="Normalanatomie des Herzens: vier Herzhöhlen, Herzklappen, große Gefäße und Wandschichten",
        beschreibung=(
            "Frontal eröffnetes Herz in Ansicht von vorn („Anterior view“), sodass alle vier Herzhöhlen, die "
            "Herzklappen und die Abgänge der großen Gefäße sichtbar sind. Aorta und Lungenvenen sind rot, "
            "Hohlvenen und Lungenarterien blau, die Klappen cremefarben gezeichnet; in den Ventrikeln sind "
            "Trabekel, Moderatorband, Papillarmuskeln und Sehnenfäden erkennbar, die Wandschichten Epikard, "
            "Myokard und Endokard sind am Anschnitt bezeichnet. Englische Beschriftungen: Aorta, Superior vena "
            "cava, Right/Left pulmonary artery, Pulmonary trunk, Right/Left pulmonary veins, Right atrium, Fossa "
            "ovalis, Tricuspid valve, Right ventricle, Chordae tendineae, Trabeculae carneae, Moderator band, "
            "Inferior vena cava, Left atrium, Mitral (bicuspid) valve, Aortic valve, Pulmonary valve, Left "
            "ventricle, Papillary muscle, Interventricular septum, Epicardium, Myocardium, Endocardium."),
        lernhinweise=(
            "Blutfluss durch die vier Klappen in Reihenfolge (Trikuspidal-, Pulmonal-, Mitral-, Aortenklappe) "
            "nachvollziehen; Farbcode beachten: Lungenarterien führen sauerstoffarmes, Lungenvenen "
            "sauerstoffreiches Blut. Klinischer Bezug: Klappenvitien, Vorhofseptumdefekt (Fossa ovalis als Rest "
            "des Foramen ovale), Linksherzhypertrophie."),
    ),
    dict(
        num="19.15", datei="2014ab_Coronary_Blood_Vessels.jpg", blob="8ba86967fdc4535692e72db2c9ec493aebff2246",
        modul="m46676", fig_id="fig-ch20_01_14", titel_en="Coronary Circulation",
        caption_en="The anterior view of the heart shows the prominent coronary surface vessels. The posterior view of the heart shows the prominent coronary surface vessels.",
        fachgebiet="Anatomie; Kardiologie",
        koerperregion="Herz (Koronargefäße)",
        befund_kurz="Koronargefäße",
        titel="Herzkranzgefäße – Ansicht von vorn und von hinten",
        diagnose="Normalanatomie der Koronararterien und Herzvenen",
        beschreibung=(
            "Zwei Ansichten des lachsfarbenen Herzens: oben links von vorn, unten rechts von hinten, jeweils mit "
            "roten Koronararterien und blauen Herzvenen auf der Herzoberfläche. In der Vorderansicht sind "
            "Aortenbogen, Aorta ascendens und Truncus pulmonalis angeschnitten; rechte und linke Koronararterie "
            "gehen von der Aortenwurzel ab, die linke teilt sich in den R. interventricularis anterior und den R. "
            "circumflexus. In der Hinteransicht münden die Herzvenen in den Sinus coronarius. Englische "
            "Beschriftungen u. a.: Aortic arch, Ascending aorta, Right/Left coronary artery, Pulmonary trunk, "
            "Circumflex artery, Anterior interventricular artery, Great/Small/Middle/Posterior cardiac vein, "
            "Anterior cardiac veins, Atrial arteries, Marginal artery, Coronary sinus, Posterior interventricular "
            "artery."),
        lernhinweise=(
            "Versorgungsgebiete zuordnen: R. interventricularis anterior (LAD) – Vorderwand und vorderes Septum, "
            "R. circumflexus – Seiten- und Hinterwand, rechte Koronararterie – rechter Ventrikel, Hinterwand und "
            "meist Sinus- und AV-Knoten. Klinischer Bezug: Zuordnung von Infarkt-EKG-Befunden und "
            "Herzkatheterbefunden zu den Koronargefäßen."),
    ),
    dict(
        num="19.18", datei="2018_Conduction_System_of_Heart.jpg", blob="90dbe84751117ded7e30585af986c3a3d9af74c9",
        modul="m46664", fig_id="fig-ch20_02_02", titel_en="Conduction System of the Heart",
        caption_en="Specialized conducting components of the heart include the sinoatrial node, the internodal pathways, the atrioventricular node, the atrioventricular bundle, the right and left bundle branches, and the Purkinje fibers.",
        fachgebiet="Kardiologie; Physiologie; Anatomie",
        koerperregion="Herz (Erregungsleitungssystem)",
        befund_kurz="Erregungsleitungssystem",
        titel="Erregungsbildungs- und Erregungsleitungssystem des Herzens",
        diagnose="Normalanatomie des kardialen Erregungsleitungssystems",
        beschreibung=(
            "Frontalschnitt des Herzens in Ansicht von vorn („Anterior view of frontal section“); links oben "
            "zeigt eine kleine Strichzeichnung die Lage der Schnittebene („Frontal plane through heart“). Das "
            "Erregungsleitungssystem ist gelb hervorgehoben: Sinusknoten in der Wand des rechten Vorhofs, "
            "internodale Bahnen und Bachmann-Bündel zum linken Vorhof (weiße Pfeile, gestrichelte Linien), "
            "AV-Knoten, His-Bündel, rechter und linker Tawara-Schenkel im Kammerseptum und Purkinje-Fasern in der "
            "Kammermuskulatur. Englische Beschriftungen: Sinoatrial (SA) node, Anterior/Middle/Posterior "
            "internodal, Atrioventricular (AV) node, Right atrium, Right ventricle, Arch of aorta, Bachman's "
            "bundle, Left atrium, Atrioventricular (AV) bundle (bundle of His), Left ventricle, Right and left "
            "bundle branches, Purkinje fibers."),
        lernhinweise=(
            "Erregungsausbreitung Sinusknoten → Vorhöfe → AV-Knoten (Verzögerung) → His-Bündel → "
            "Tawara-Schenkel → Purkinje-Fasern mit den EKG-Abschnitten (P-Welle, PQ-Zeit, QRS-Komplex) "
            "verknüpfen. Klinischer Bezug: AV-Blockierungen, Schenkelblöcke, Sick-Sinus-Syndrom."),
        hinweise_extra="Schreibweise im Original „Bachman's bundle“ (üblich: Bachmann-Bündel).",
    ),
    dict(
        num="19.23", datei="2022_Electrocardiogram.jpg", blob="066a200bf939cacf7b12882c51ac2b10d7c4f66b",
        modul="m46664", fig_id="fig-ch20_02_07", titel_en="Electrocardiogram",
        caption_en="A normal tracing shows the P wave, QRS complex, and T wave. Also indicated are the PR, QT, QRS, and ST intervals, plus the P-R and S-T segments.",
        modalitaet="Medizinische Illustration (schematische EKG-Kurve, Lehrbuchgrafik)",
        fachgebiet="Kardiologie; Physiologie",
        koerperregion="Herz (EKG)",
        befund_kurz="EKG-Normalkomplex",
        titel="Normales EKG – Wellen, Strecken und Intervalle (Schema)",
        diagnose="Schematische Darstellung eines normalen EKG-Komplexes mit Wellen, Strecken und Intervallen",
        beschreibung=(
            "Oben ein schematischer EKG-Streifen mit vier gleichförmigen Herzzyklen auf blaugrünem "
            "Millimeterraster mit den Maßangaben „5 mm“ und „1 s“. Darunter ein vergrößerter Einzelkomplex als "
            "rote Kurve mit beschrifteter P-Welle, Q-, R- und S-Zacke (QRS complex) und T-Welle sowie Klammern "
            "für PR interval, QT interval, P-R segment und S-T segment; die senkrechte Achse ist mit „Millivolts“ "
            "(0 und +1) beschriftet. Es handelt sich um eine idealisierte Grafik, nicht um eine "
            "Patientenableitung; Beschriftungen englisch."),
        lernhinweise=(
            "Normwerte zuordnen: PQ-(PR-)Zeit 120–200 ms, QRS-Dauer unter 120 ms, frequenzkorrigierte QT-Zeit "
            "bis etwa 440 ms (Männer) bzw. 460 ms (Frauen); P = Vorhoferregung, QRS = Kammererregung, T = "
            "Erregungsrückbildung. Klinischer Bezug: Grundlage für AV-Block, Schenkelblock und "
            "ST-Hebungsinfarkt."),
        hinweise_extra="Idealisierte Schemakurve (keine reale Ableitung, kein Standardpapiervorschub).",
    ),
    dict(
        num="19.30", datei="2030_Stethoscope_Placement.jpg", blob="7a8f6693bed674c5d38276692fd53c1da9189bcf",
        modul="m46661", fig_id="fig-ch20_03_04", titel_en="Stethoscope Placement for Auscultation",
        caption_en="Proper placement of the bell of the stethoscope facilitates auscultation. At each of the four locations on the chest, a different valve can be heard.",
        fachgebiet="Kardiologie; Allgemeinmedizin; Klinische Untersuchung",
        koerperregion="Thorax (Herzauskultation)",
        befund_kurz="Herzauskultation-Punkte",
        titel="Auskultationsorte der Herzklappen",
        diagnose="Auskultationsorte der vier Herzklappen am Thorax",
        beschreibung=(
            "Strichzeichnung eines männlichen Oberkörpers von vorn (Kopfumriss ohne Gesichtszüge) mit grau "
            "eingezeichnetem Brustkorb und kleinem Herzen mit farbig markierten Klappen. Vier farbige Kreise "
            "markieren die Auskultationsorte: Aortenklappe (violett) im 2. Interkostalraum rechts parasternal, "
            "Pulmonalklappe (grün) im 2. Interkostalraum links parasternal, Trikuspidalklappe (türkis) am linken "
            "unteren Sternalrand und Mitralklappe (magenta) über der Herzspitze im 5. Interkostalraum links in der "
            "Medioklavikularlinie. Englische Beschriftungen: Aortic valve, Pulmonary valve, Tricuspid valve, "
            "Mitral valve."),
        lernhinweise=(
            "Auskultationsorte liegen in Richtung des Blutstroms, nicht direkt über den Klappen (Merkspruch "
            "„Anton Pulmonalis trinkt Milch um 22:45“: Aorta 2. ICR rechts, Pulmonalis 2. ICR links, Trikuspidalis "
            "4. ICR rechts parasternal, Mitralis 5. ICR links medioklavikulär). Fallstrick: Die Abbildung zeigt "
            "die Trikuspidalis am linken unteren Sternalrand; zusätzlich Erb-Punkt (3. ICR links parasternal)."),
    ),
    dict(
        num="21.2", datei="2201_Anatomy_of_the_Lymphatic_System.jpg", blob="1b523b1937d421b68d7a4f6856d571e365896a18",
        modul="m46563", fig_id="fig-ch22_01_01", titel_en="Anatomy of the Lymphatic System",
        caption_en="Lymphatic vessels in the arms and legs convey lymph to the larger lymphatic vessels in the torso.",
        fachgebiet="Anatomie; Immunologie; Hämatologie/Onkologie",
        koerperregion="Ganzkörper (Lymphsystem)",
        befund_kurz="Lymphsystem",
        titel="Lymphatisches System – Lymphbahnen, Lymphknoten und lymphatische Organe",
        diagnose="Normalanatomie des Lymphsystems und der lymphatischen Organe",
        beschreibung=(
            "Gezeichnete, unbekleidete weibliche Figur von vorn (fiktive Illustration) mit grünen Lymphgefäßen "
            "und Lymphknoten über den ganzen Körper; eingezeichnet sind außerdem Rachen- und Gaumenmandel, der "
            "rechte Lymphgang an der Einmündung in die Vene, Thymus über dem Herzen, Milz, Darm und ein langer "
            "Röhrenknochen (Beschriftung „Bone marrow“). Rechts Vergrößerungen: der Thymus, ein runder Ausschnitt "
            "mit roten Blutkapillaren, Gewebezellen, interstitieller Flüssigkeit und grünen, blind beginnenden "
            "Lymphkapillaren (Pfeile für die Flussrichtung) sowie ein angeschnittener Lymphknoten mit Ansammlungen "
            "von Lymphozyten und Makrophagen. Englische Beschriftungen: Adenoid, Tonsil, Right lymphatic duct, "
            "entering vein, Lymph nodes, Thymus, Spleen, Bone marrow, Lymph vessel, Lymphatic vessel, Blood "
            "capillary, Tissue cell, Interstitial fluid, Lymphatic capillary, Masses of lymphocytes and "
            "macrophages, Lymph node. Das untere Drittel der Bildfläche ist leer (weiß)."),
        lernhinweise=(
            "Primäre (Knochenmark, Thymus) und sekundäre lymphatische Organe (Lymphknoten, Milz, Tonsillen) "
            "unterscheiden; Lymphe entsteht aus interstitieller Flüssigkeit und gelangt über Lymphknoten zurück "
            "ins Venensystem. Klinischer Bezug: Lymphknotenschwellung bei Infektionen und Metastasen, "
            "Lymphödem."),
        hinweise_extra=("Fiktive gezeichnete Figur mit Gesicht und unbekleidetem Oberkörper (kein reales "
                        "Individuum); untere Bildfläche leer – Zuschnitt wäre eine Bearbeitung."),
    ),
    dict(
        num="22.2", datei="2301_Major_Respiratory_Organs.jpg", blob="9b15231dd1c1c5756268191fc4687b09bf636c63",
        modul="m46548", fig_id="fig-ch23_01_01", titel_en="Major Respiratory Structures",
        caption_en="The major respiratory structures span the nasal cavity to the diaphragm.",
        fachgebiet="Anatomie; Pneumologie; HNO",
        koerperregion="Kopf, Hals und Thorax (Atemwege)",
        befund_kurz="Atemwege-Übersicht",
        titel="Atmungsorgane – Übersicht von der Nase bis zum Zwerchfell",
        diagnose="Normalanatomie der oberen und unteren Atemwege",
        beschreibung=(
            "Hautfarbene Oberkörpersilhouette mit Kopf im Profil nach links und Rumpf von vorn. Kopf und Hals "
            "sind sagittal geschnitten und zeigen Nasenhöhle mit Nasenmuscheln, Nasenloch, Mundhöhle mit Zunge, "
            "Pharynx (rot) und Larynx mit hellblauen Knorpeln; es folgen die Trachea mit blauen Knorpelspangen "
            "und die beiden Hauptbronchien. Die violetten Lungen sind von gelb umrandeter Pleura umgeben, die "
            "rechte Lunge (im Bild links) liegt hinter halbtransparent gezeichneten Rippen, darunter das rote "
            "Zwerchfell. Englische Beschriftungen: Nasal cavity, Nostril, Oral cavity, Pharynx, Larynx, Trachea, "
            "Right main bronchus, Left main bronchus, Right lung, Left lung, Diaphragm."),
        lernhinweise=(
            "Gliederung in obere (Nase, Pharynx, Larynx) und untere Atemwege (Trachea, Bronchien, Lunge) sowie "
            "Kreuzung von Atem- und Speiseweg im Pharynx beachten. Klinischer Bezug: Aspiration, "
            "Atemwegssicherung (Intubation durch den Larynx), Zwerchfell als wichtigster Atemmuskel."),
    ),
    dict(
        num="22.10", datei="2309_The_Respiratory_Zone.jpg", blob="2913617cae234de77f13f64687f009b78f71e315",
        modul="m46548", fig_id="fig-ch23_01_09", titel_en="Respiratory Zone",
        caption_en="Bronchioles lead to alveolar sacs in the respiratory zone, where gas exchange occurs.",
        fachgebiet="Anatomie; Pneumologie; Physiologie",
        koerperregion="Lunge (Bronchiolen und Alveolen)",
        befund_kurz="Alveolen-respiratorische-Zone",
        titel="Respiratorische Zone – Bronchiolen, Alveolen und Kapillarnetz",
        diagnose="Normalanatomie der respiratorischen Zone: Bronchiolen, Alveolargänge und Alveolarsäckchen mit Kapillarnetz",
        beschreibung=(
            "Vergrößerte Darstellung des Endabschnitts des Bronchialbaums: Ein Bronchiolus terminalis mit "
            "spiralig angeordneter glatter Muskulatur geht in einen Bronchiolus respiratorius und einen Ductus "
            "alveolaris über, der in traubenförmige Alveolarsäckchen mündet. Einige Alveolen sind aufgeschnitten "
            "und zeigen Alveolarporen; die Alveolen sind von einem dichten Kapillarnetz umsponnen, dessen "
            "zuführender Teil blau („Deoxygenated blood from pulmonary artery“) und dessen abführender Teil rot "
            "(„Oxygenated blood to pulmonary vein“) gefärbt ist. Englische Beschriftungen: Terminal bronchiole, "
            "Smooth muscle, Alveolar sac, Alveolar pores, Alveolar duct, Respiratory bronchiole, Alveolus, "
            "Capillaries."),
        lernhinweise=(
            "Grenze zwischen konduktiver Zone (bis Bronchiolus terminalis) und respiratorischer Zone (ab "
            "Bronchiolus respiratorius) kennen; der Gasaustausch erfolgt über die dünne Blut-Luft-Schranke. "
            "Klinischer Bezug: Lungenemphysem (Zerstörung der Alveolarwände), Pneumonie, Lungenödem."),
    ),
    dict(
        num="22.13", datei="2312_Gross_Anatomy_of_the_Lungs.jpg", blob="5234f3bed6c0a2794766c30710077df374196865",
        modul="m46551", fig_id="fig-ch23_02_01", titel_en="Gross Anatomy of the Lungs", caption_en="",
        fachgebiet="Anatomie; Pneumologie; Thoraxchirurgie",
        koerperregion="Lunge (beidseits) und Bronchialbaum",
        befund_kurz="Lunge-Lappen-Bronchialbaum",
        titel="Lungen – Lappen und Bronchialbaum (Ansicht von vorn)",
        diagnose="Normalanatomie der Lunge: Lungenlappen und Verzweigung des Bronchialbaums",
        beschreibung=(
            "Beide Lungen in Ansicht von vorn, rosa-violett und halbtransparent gezeichnet, sodass der hellblaue "
            "Bronchialbaum mit Trachea, Haupt-, Lappen- und Segmentbronchien durchscheint. Die rechte Lunge (im "
            "Bild links) besteht aus Ober-, Mittel- und Unterlappen, die linke aus Ober- und Unterlappen mit "
            "Incisura cardiaca. Englische Beschriftungen: Trachea, Superior lobe (beidseits), Middle lobe, "
            "Inferior lobe (beidseits), Main (primary) bronchus, Lobar (secondary) bronchus, Segmental (tertiary) "
            "bronchus, Cardiac notch, Right lung, Left lung."),
        lernhinweise=(
            "Rechts drei, links zwei Lappen; der rechte Hauptbronchus ist kürzer, weiter und steiler – "
            "aspirierte Fremdkörper gelangen daher häufiger nach rechts. Klinischer Bezug: Lappen- und "
            "Segmentzuordnung bei Pneumonie, Atelektase und Bronchialkarzinom."),
        hinweise_extra="Die Originalabbildung hat keine Bildunterschrift.",
    ),
    dict(
        num="23.2", datei="2401_Components_of_the_Digestive_System.jpg", blob="69a6eb113ae47dd65ec2c623dfe9b72c51f775ab",
        modul="m46506", fig_id="fig-ch24_01_01", titel_en="Components of the Digestive System",
        caption_en="All digestive organs play integral roles in the life-sustaining process of digestion.",
        fachgebiet="Anatomie; Gastroenterologie; Viszeralchirurgie",
        koerperregion="Kopf, Hals, Thorax und Abdomen (Verdauungstrakt)",
        befund_kurz="Verdauungssystem-Übersicht",
        titel="Verdauungssystem – Übersicht der Organe",
        diagnose="Normalanatomie des Verdauungstrakts und der Verdauungsdrüsen",
        beschreibung=(
            "Braune Oberkörpersilhouette (Kopf im Profil nach links, Rumpf von vorn) mit farbig eingezeichneten "
            "Verdauungsorganen von der Mundhöhle bis zum Anus. Zu sehen sind Mund und Zunge, die drei großen "
            "Speicheldrüsen (gelb), Pharynx und Ösophagus, die dunkelrote Leber mit grüner Gallenblase, Magen, "
            "Milz (violett), Pankreas (gelb), die Dünndarmschlingen sowie Kolonrahmen, Appendix, Rektum und "
            "Analkanal. Englische Beschriftungen mit fett gesetzten Gruppen „Salivary glands“ (Parotid, "
            "Sublingual, Submandibular gland), „Small intestine“ (Duodenum, Jejunum, Ileum) und „Large "
            "intestine“ (Transverse, Ascending, Descending, Sigmoid colon, Cecum, Appendix, Rectum, Anal canal) "
            "sowie Mouth, Tongue, Pharynx, Esophagus, Liver, Gallbladder, Stomach, Spleen, Pancreas, Anus."),
        lernhinweise=(
            "Reihenfolge der Darmabschnitte und Lage der Verdauungsdrüsen (Speicheldrüsen, Leber/Galle, "
            "Pankreas) einprägen; die mitbeschriftete Milz gehört nicht zum Verdauungssystem. Klinischer Bezug: "
            "Schmerzlokalisation im Abdomen, z. B. Appendizitis im rechten Unterbauch, Cholezystitis im rechten "
            "Oberbauch."),
    ),
    dict(
        num="23.25", datei="2423_Microscopic_Anatomy_of_Liver.jpg", blob="ff90903356880ee3c034976d963afe4d54505d21",
        modul="m46496", fig_id="fig-ch24_06_02", titel_en="Microscopic Anatomy of the Liver",
        caption_en="The liver receives oxygenated blood from the hepatic artery and nutrient-rich deoxygenated blood from the hepatic portal vein.",
        fachgebiet="Anatomie; Histologie; Hepatologie",
        koerperregion="Leber (Leberläppchen)",
        befund_kurz="Leberläppchen",
        titel="Mikroanatomie der Leber – das Leberläppchen",
        diagnose="Normalanatomie des Leberläppchens: Zentralvene, Leberzellbalken, Sinusoide und Periportalfelder",
        beschreibung=(
            "Dreistufige Darstellung: Oben links eine Strichzeichnung der Leber, ein grauer Pfeil führt zu einem "
            "Ausschnitt mit wabenartig angeordneten, sechseckigen Leberläppchen (rosa) mit Zentralvenen und "
            "Bindegewebssepten, ein zweiter Pfeil zu einem dreidimensionalen Block eines einzelnen Läppchens. Im "
            "Block ziehen rotbraune Leberzellbalken und violette Sinusoide radiär zur blauen Zentralvene, die "
            "nach oben in eine größere Vene mündet; an den Ecken liegen Pfortaderäste (blau), Leberarterienäste "
            "(rot) und Gallengänge (gelbgrün). Englische Beschriftungen: Central vein, Connective tissue, Lobules, "
            "Interlobular vein (to hepatic vein), Plates of hepatocytes, Sinusoids, Portal venule, Portal "
            "arteriole, Bile duct, From portal vein."),
        lernhinweise=(
            "Blut fließt von den Periportalfeldern (Pfortader und Leberarterie) durch die Sinusoide zur "
            "Zentralvene, die Galle in Gegenrichtung zu den Gallengängen. Klinischer Bezug: zonale Leberschäden "
            "(zentrolobuläre Nekrose bei Stauungsleber oder Paracetamolvergiftung), Leberzirrhose."),
    ),
    dict(
        num="25.8", datei="2610_The_Kidney.jpg", blob="f74c745e39e6476bdfe8a31e1acd063ebcada2dd",
        modul="m46429", fig_id="fig-ch26_03_02", titel_en="Left Kidney", caption_en="",
        fachgebiet="Anatomie; Nephrologie; Urologie",
        koerperregion="Niere (links) und Retroperitoneum",
        befund_kurz="Niere-Aufbau",
        titel="Aufbau der Niere – Frontalschnitt der linken Niere",
        diagnose="Normalanatomie der Niere: Rinde, Mark, Kelchsystem, Nierenbecken, Hilum und Gefäßversorgung",
        beschreibung=(
            "Links oben ein Übersichtskasten mit beiden Nieren und Nebennieren (gelb) vor angedeuteten Rippen, "
            "dazwischen Aorta (rot), untere Hohlvene (blau) und beige Harnleiter. Hauptbild: Frontalschnitt der "
            "linken Niere mit Kapsel, Rinde, Markpyramiden mit Papillen, Nierensäulen, kleinen und großen Kelchen "
            "und dem Nierenbecken, das in den Harnleiter übergeht; am Hilum treten Nierenarterie (rot), "
            "Nierenvene (blau) und Nierennerven (gelb) ein bzw. aus, Interlobär-, Bogen- und Rindengefäße sind "
            "eingezeichnet. Englische Beschriftungen: Cortical blood vessels, Interlobar blood vessels, Renal "
            "hilum (Renal vein, Renal nerve, Renal artery), Medulla, Ureter, Capsule, Arcuate blood vessels, Minor "
            "calyx, Major calyx, Renal pelvis, Pyramid, Papilla, Renal column, Cortex."),
        lernhinweise=(
            "Gliederung in Rinde (Glomeruli) und Mark (Pyramiden mit Sammelrohren) sowie Harnweg Papille → Kelche "
            "→ Nierenbecken → Harnleiter verstehen. Klinischer Bezug: Nierensteine im Kelchsystem, Harnstau "
            "(Hydronephrose) im Ultraschall."),
        hinweise_extra="Originaltitel „Left Kidney“; die Originalabbildung hat keine Bildunterschrift.",
    ),
    dict(
        num="25.10", datei="2611_Blood_Flow_in_the_Nephron.jpg", blob="35fb63d0fd3400071f9d0303ca32d5ea2c569196",
        modul="m46429", fig_id="fig-ch26_03_04", titel_en="Blood Flow in the Nephron",
        caption_en="The two capillary beds are clearly shown in this figure. The efferent arteriole is the connecting vessel between the glomerulus and the peritubular capillaries and vasa recta.",
        fachgebiet="Anatomie; Physiologie; Nephrologie",
        koerperregion="Niere (Nephron und Gefäße)",
        befund_kurz="Nephron-Blutversorgung",
        titel="Blutversorgung des Nephrons",
        diagnose="Normalanatomie: Nephron mit Glomerulus, peritubulärem Kapillarnetz sowie zu- und abführenden Gefäßen",
        beschreibung=(
            "Schematisches Nephron (Tubulus orange-beige) mit seinen Blutgefäßen: Links eine rote Arteria "
            "corticalis radiata, aus der das Vas afferens zum Gefäßknäuel in der Bowman-Kapsel zieht; das Vas "
            "efferens verlässt den Glomerulus und speist das rote peritubuläre Kapillarnetz um den gewundenen "
            "proximalen Tubulus und die Henle-Schleife. Das Blut fließt über eine Venule in die blaue Vena "
            "corticalis radiata ab; rechts ein Sammelrohr mit Pfeil „Urine flows into renal papilla“. Englische "
            "Beschriftungen: Glomerular capsule, Efferent arteriole, Afferent arteriole, Proximal conboluted "
            "tubule, Cortical radiate artery, Venule, Cortical radiate vein, Loop of the nephron, Peritubular "
            "capillary network."),
        lernhinweise=(
            "Zwei hintereinandergeschaltete Kapillarbetten: Glomerulus (Filtration) zwischen Vas afferens und Vas "
            "efferens, danach peritubuläre Kapillaren bzw. Vasa recta (Rückresorption). Klinischer Bezug: "
            "Regulation der GFR über den Tonus von Vas afferens und efferens (z. B. Wirkung von ACE-Hemmern und "
            "NSAR)."),
        hinweise_extra="Tippfehler im Original: „Proximal conboluted tubule“ (richtig: convoluted).",
    ),
    dict(
        num="27.2", datei="2801_Male_Reproductive_System.jpg", blob="6ecbc35867b03f0a42cbf7197c4442c132bbecdd",
        modul="m46400", fig_id="fig-ch28_01_01", titel_en="Testicular Reproductive System",
        caption_en="The structures of the testicular reproductive system include the testes, the epididymides, the penis, and the ducts and glands that produce and carry semen. Sperm exit the scrotum through the ductus deferens, which is bundled in the spermatic cord. The seminal vesicles and prostate gland add fluids to the sperm to create semen.",
        fachgebiet="Anatomie; Urologie; Andrologie",
        koerperregion="Männliches Becken und äußeres Genitale",
        befund_kurz="Männliche Geschlechtsorgane",
        titel="Männliche Geschlechtsorgane – Übersicht und Medianschnitt",
        diagnose="Normalanatomie der männlichen Geschlechtsorgane",
        beschreibung=(
            "Oben links eine gezeichnete, unbekleidete männliche Figur in Seitenansicht (fiktive Illustration) "
            "mit markiertem Genitalbereich; ein grauer Pfeil führt zu Strichzeichnungen des äußeren Genitales: "
            "(a) „Uncircumcised penis“ mit Prepuce (foreskin) und Scrotum, (b) „Circumcised penis“ mit Penis, "
            "Corona und Glans penis. Darunter (c) „Male Reproductive System: lateral view“, ein farbiger "
            "Medianschnitt des männlichen Beckens mit Harnblase, Prostata, Samenbläschen, Samenleiter mit "
            "Ampulle, Spritzkanälchen, den Harnröhrenabschnitten, Schwellkörpern, Hoden mit Nebenhoden im "
            "Skrotum, Cowper-Drüse und Beckenbodenmuskulatur. Englische Beschriftungen u. a.: Ductus (vas) "
            "deferens, Suspensory ligament of penis, Urinary bladder, Pubic symphysis, Corpus cavernosum, Corpus "
            "spongiosum, External urethral opening, Prostate gland, Ampulla of ductus deferens, Seminal vesicle, "
            "Ejaculatory duct, Prostatic urethra, Deep muscles of perineum, Bulbourethral gland, Muscles of "
            "perineum surrounding anus, Membranous urethra, Spongy urethra, Testis, Epididymis, Scrotum."),
        lernhinweise=(
            "Weg der Spermien: Hoden → Nebenhoden → Ductus deferens → Ductus ejaculatorius (Mündung in die "
            "prostatische Harnröhre) → Urethra. Klinischer Bezug: benigne Prostatahyperplasie mit Einengung der "
            "Harnröhre, Hodentorsion, Phimose."),
        hinweise_extra=(
            "Enthält eine gezeichnete unbekleidete Figur (fiktiv) und Strichzeichnungen des äußeren Genitales "
            "im anatomischen Lehrkontext – Altersfreigabe/Jugendschutz der App beachten. Originaltitel "
            "„Testicular Reproductive System“."),
    ),
    dict(
        num="27.9", datei="Figure_28_02_01.JPG", blob="2411faf4caf64ee0ae7d968677d688be5ff4b9de",
        modul="m46392", fig_id="fig-ch28_02_01", titel_en="Female Reproductive System",
        caption_en="The major organs of the female reproductive system are located inside the pelvic cavity.",
        fachgebiet="Anatomie; Gynäkologie",
        koerperregion="Weibliches Becken",
        befund_kurz="Weibliche Geschlechtsorgane",
        titel="Weibliche Geschlechtsorgane – Seitenansicht und Ansicht von vorn",
        diagnose="Normalanatomie der weiblichen Geschlechtsorgane",
        beschreibung=(
            "Zweiteilige Abbildung: (a) Medianschnitt des weiblichen Beckens in Seitenansicht („Human female "
            "reproductive system: lateral view“) mit Uterus, Ovar, Scheidengewölbe, Zervix und Vagina zwischen "
            "Harnblase (vorn) und Rektum (hinten) sowie Symphyse, Urethra und äußerem Genitale. (b) Ansicht von "
            "vorn („anterior view“), in eine Beckensilhouette eingezeichnet: Uterus mit Eileitern, Fimbrien und "
            "hellblauen Ovarien, Ligamentum ovarii proprium und Ligamentum latum, Zervix und Vagina. Englische "
            "Beschriftungen u. a.: Bladder, Pubic symphysis, Mons pubis, Urethra, Clitoris, Labium minora, Labium "
            "majora, Uterus, Ovary, Fornix of uterus, Cervix, Rectum, Vagina, Anus, Fimbriae, Uterine tube "
            "(oviduct), Ovarian ligament, Broad ligament, Labia minora, Labia majora. Leichte JPEG-Artefakte."),
        lernhinweise=(
            "Lage des Uterus zwischen Harnblase und Rektum (Douglas-Raum als tiefster Punkt der Bauchhöhle) und "
            "Verbindung Ovar – Tube – Uterus beachten. Klinischer Bezug: Extrauteringravidität in der Tube, freie "
            "Flüssigkeit im Douglas-Raum im Ultraschall, Zervixkarzinom-Vorsorge."),
        hinweise_extra=(
            "Schreibweise im Original „Labium minora/majora“ (korrekt: Labium minus/majus bzw. Labia "
            "minora/majora). Darstellung des äußeren Genitales im anatomischen Lehrkontext."),
    ),
]


# --------------------------------------------------------------------------------------------------
def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def aufbereiten(src, ziel_stamm):
    """Gibt (zieldatei, bearbeitung, kurzangabe) zurück. Unverändert → Bytekopie als .jpg."""
    data = src.read_bytes()
    notes, kurz = [], []
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except OSError:
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = False
        notes.append("Originaldatei im Repository am Dateiende um wenige Bytes unvollständig (JPEG-Endmarker "
                     "fehlt); mit Pillow vollständig dekodiert und neu gespeichert")
        kurz.append("neu kodiert")
    w0, h0 = im.size
    if im.mode == "CMYK":
        icc = im.info.get("icc_profile")
        if icc:
            src_prof = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            name = ImageCms.getProfileDescription(src_prof).strip()
            im = ImageCms.profileToProfile(im, src_prof, ImageCms.createProfile("sRGB"), outputMode="RGB")
            notes.append(f"Farbraum CMYK → sRGB konvertiert (eingebettetes ICC-Profil „{name}“, perzeptiv)")
        else:
            im = im.convert("RGB")
            notes.append("Farbraum CMYK → RGB konvertiert (kein ICC-Profil eingebettet, Standardumrechnung)")
        kurz.append("Farbraum in RGB umgewandelt")
    elif im.mode != "RGB":
        notes.append(f"Farbmodus {im.mode} → RGB")
        im = im.convert("RGB")
        kurz.append("Farbmodus angepasst")
    if max(im.size) > 2048:
        im = kt.fit_max(im, 2048)
        notes.append(f"proportional verkleinert von {w0} × {h0} px auf {im.size[0]} × {im.size[1]} px "
                     "(längste Seite 2048 px, Lanczos)")
        kurz.append("verkleinert")
    for ext in (".jpg", ".png"):                       # Reste früherer Läufe entfernen
        alt = ziel_stamm.with_suffix(ext)
        if alt.exists():
            alt.unlink()
    if not notes:
        ziel = ziel_stamm.with_suffix(".jpg")
        shutil.copyfile(src, ziel)
        return ziel, "unverändert", ""
    ziel = ziel_stamm.with_suffix(".png")
    im.save(ziel, format="PNG", optimize=True)
    notes.append("verlustfrei als PNG gespeichert (Original JPEG); Bildinhalt sonst unverändert")
    return ziel, "; ".join(notes), ", ".join(kurz)


def main():
    man = kt.Manifest(KEY)
    if man.path.exists():                               # Manifest dieser Quelle neu aufbauen
        man.path.unlink()
    n = 0
    for b in BILDER:
        num, datei = b["num"], b["datei"]
        url = RAW_BASE + urllib.parse.quote(datei)
        roh = RAW / f"fig{num}_{datei}"
        neu = not roh.exists()
        kt.download(url, roh)
        if neu:
            time.sleep(0.7)
        sha = git_blob_sha1(roh.read_bytes())
        if sha != b["blob"]:
            raise RuntimeError(f"Abb. {num}: Git-Blob {sha} ≠ erwartet {b['blob']} – Datei nicht aus Commit {SHA}")

        kap, nr = num.split(".")
        stamm = STAGING / f"OpenStax_Abb{int(kap):02d}-{int(nr):02d}_{kt.slug(b['befund_kurz'])}"
        ziel, bearbeitung, kurz = aufbereiten(roh, stamm)
        with Image.open(ziel) as im:
            w, h = im.size

        lz = LIZENZ + " (Fassung vom 11.03.2026)" + (f", bearbeitet ({kurz})" if kurz else "")
        namensnennung = (f"OpenStax, Anatomy and Physiology 2e (Betts JG et al.), Abb. {num}: {b['titel_en']}, "
                         f"{lz}. Kostenlos abrufbar unter {BUCH_URL}")
        zitation = (f"{AUTOREN_ZIT}. Anatomy and Physiology 2e. Houston (TX): OpenStax, Rice University; 2022. "
                    f"Figure {num}: {b['titel_en']}. Quelldatei media/{datei}, GitHub {REPO}, Commit {SHA[:7]} "
                    f"vom 11.03.2026 (CC BY 4.0). {BUCH_URL} (abgerufen am {ABRUF}).")
        label = f"Figure {num} {b['titel_en']}" + (f": {b['caption_en']}" if b["caption_en"] else " (ohne Bildunterschrift)")
        hinweise = []
        if b.get("hinweise_extra"):
            hinweise.append(b["hinweise_extra"])
        if max(w, h) < 900:
            hinweise.append(f"Kleines Originalformat ({w} × {h} px) – nicht hochskalieren.")
        hinweise.append(HINWEIS_LIZENZ + HINWEIS_ALLG)

        man.add(
            quelle_key=KEY,
            staging_datei=str(ziel),
            fachgebiet=b["fachgebiet"],
            modalitaet=b.get("modalitaet", MODALITAET),
            modalitaet_kurz="Illustration",
            koerperregion=b["koerperregion"],
            befund_kurz=b["befund_kurz"],
            titel=b["titel"],
            diagnose=b["diagnose"],
            beschreibung=b["beschreibung"],
            lernhinweise=b["lernhinweise"],
            patient=PATIENT,
            label_original=label,
            original_id=f"Figure {num} ({b['fig_id']}), Datei media/{datei}, Modul {b['modul']}, Git-Blob {b['blob'][:12]}",
            original_url=url,
            datensatz_url=BUCH_URL,
            lizenz=LIZENZ,
            lizenz_url=LIZENZ_URL,
            urheber=URHEBER,
            namensnennung=namensnennung,
            zitation=zitation,
            bearbeitung=bearbeitung,
            hinweise=" ".join(hinweise),
            geprueft=GEPRUEFT,
        )
        n += 1
        print(f"Abb. {num:6s} {ziel.name}  {w}×{h}  {bearbeitung[:70]}")
    print(f"{n} Einträge in {man.path}")


if __name__ == "__main__":
    main()
