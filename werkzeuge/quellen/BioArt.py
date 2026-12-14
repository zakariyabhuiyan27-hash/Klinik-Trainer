"""NIH BioArt Source (NIAID/NIH) – kuratierte medizinische Illustrationen für Klinik Trainer.

Quelle
------
https://bioart.niaid.nih.gov/ – „NIH BioArt Source“ des National Institute of Allergy and Infectious
Diseases (NIAID, National Institutes of Health). Jede Illustration ist ein Eintrag ``/bioart/<id>``
(Kennung ``BIOART-000<id>``) mit Lizenz, Urheber (Creator), Credit, Sammlung und Datumsangaben;
die Dateien eines Eintrags (Farbvarianten, Formate) liefert ``/api/bioarts/<id>/files/<fileId>``
(dieselbe URL, die die Eintragsseite selbst als Bildquelle verwendet).
Die Auswahl wurde mit der Suche der Website getroffen (Next.js-Server-Action „discoverSearch“, also
dieselbe Anfrage, die die Seite im Browser stellt). Dieses Skript ruft nur die Nutzungsbedingungen,
die 19 Eintragsseiten und die Bilddateien ab – sequentiell mit Pause.

Lizenz (am Original verifiziert am 14.12.2026; wird bei jedem Lauf erneut geprüft)
---------------------------------------------------------------------------------
- https://bioart.niaid.nih.gov/terms, Abschnitt 2 „Use of Content“: „The illustrations and content
  provided on the NIH BioArt Source are free for any use, including educational, research,
  informational, and commercial purposes.  Please review the license associated with the specific
  entry for any attribution requirements.“
- ebd. Abschnitt 3 „Attribution“: Zitierformat „<BioArt Collection Name>. (<submission date>).
  <Entry Title>. NIAID NIH BioArt Source. bioart.niaid.nih.gov/bioart/###“ und
  „Credit directly below image on web, presentation, or print: "Illustration from NIAID NIH BioArt
  Source (bioart.niaid.nih.gov/bioart/###)"“.
- https://bioart.niaid.nih.gov/faqs: „If the entry is licensed as "Public Domain" citation is
  appreciated but not required“.
- Jede ausgewählte Eintragsseite: „Licensing: Public Domain“ – das Skript bricht ab, falls ein Eintrag
  etwas anderes angibt. Credit laut Eintrag meist „Courtesy of NIAID“ (bei 659, 676, 978 leer).
  Die PNG-Metadaten der Dateien enthalten dieselben Angaben (license/credit bzw. Copyright-Feld
  „Courtesy of NIAID“).
- Nicht verwendet: Einträge der Sammlung „Human Reference Atlas“ (dort CC BY statt Public Domain).

Aufbereitung
------------
Standard-PNG des Eintrags (erste PNG-Darstellung; 8-bit RGBA mit transparentem Hintergrund). Die
Rohdatei wird per SHA-256 gegen die visuell geprüfte Fassung abgeglichen (sonst Abbruch – dann neue
Sichtprüfung nötig). Längste Seite ≤ 2048 px: Datei byte-genau kopiert („unverändert“); sonst
proportional auf 2048 px verkleinert (kt.save_png, Lanczos, Alphakanal bleibt erhalten).

Aufruf:  python3 -I /home/user/Klinik-Trainer/werkzeuge/quellen/BioArt.py [--cache]
         (--cache: bereits gespeicherte Eintragsseiten aus dem Rohdaten-Ordner wiederverwenden)
"""
import sys; sys.path.insert(0, "/home/user/Klinik-Trainer/werkzeuge"); import kt_common as kt  # noqa: E702

import hashlib
import html
import json
import re
import shutil
import time

from PIL import Image

KEY = "BioArt"
RAW = kt.raw_dir(KEY)
STAGING = kt.staging_dir(KEY)
BASE = "https://bioart.niaid.nih.gov"
ABRUF = "14.12.2026"
PAUSE = 1.0  # Sekunden zwischen Anfragen (Server schonen)

LIZENZ = "Public Domain"
LIZENZ_URL = kt.LIZENZ_URLS[LIZENZ]
PATIENT = "entfällt (Illustration)"
GEPRUEFT = "Ja – Bildinhalt visuell geprüft (KI-Sichtung), ärztliche Freigabe empfohlen"
TERMS_ZITAT = ("free for any use, including educational, research, informational, and commercial purposes")

HINWEIS_ALLG = (
    "Lizenz laut Eintragsseite „Public Domain“ (Werk von NIAID/NIH, US-Bundesbehörde); laut Nutzungsbedingungen "
    "(bioart.niaid.nih.gov/terms, Abschnitt 2) „free for any use, including … commercial purposes“. Namensnennung "
    "rechtlich nicht erforderlich, aber erbeten (FAQ: „citation is appreciated but not required“); die Credit-Zeile "
    "in „namensnennung“ folgt wörtlich der Vorgabe aus Abschnitt 3 der Nutzungsbedingungen. Keine Billigung durch "
    "NIH/NIAID andeuten, keine NIH-/NIAID-Logos verwenden; laut Nutzungsbedingungen (Abschnitte 4 und 6) Integrität "
    "und beabsichtigten Zweck der Illustrationen wahren (keine sinnentstellenden Veränderungen)."
)

# --------------------------------------------------------------------------------------------
# Auswahl: Eintrags-ID, gewählte Datei (fileId, Dateiname, Originalgröße, SHA-256 der visuell
# geprüften Rohdatei) + deutsche Texte. Reihenfolge = Reihenfolge im Manifest.
# --------------------------------------------------------------------------------------------
BILDER = [
    dict(id=465, fid=635011, name="SARSCoV20003.png", groesse=(1613, 1483),
         sha256="f3079038289a6716198479145e841e44ef6f7f6514d8b03bdd34671cc6f7bd4b",
         fachgebiet="Mikrobiologie (Virologie); Infektiologie; Pneumologie",
         koerperregion="Erregerdarstellung (submikroskopisch); Zielorgan: Atemwege",
         befund_kurz="SARS-CoV-2-Virion",
         titel="SARS-CoV-2 im schematischen Querschnitt",
         diagnose="SARS-CoV-2 – Erreger von COVID-19 (Aufbau des Virions)",
         beschreibung="Farbige Vektorillustration eines SARS-CoV-2-Viruspartikels im schematischen Querschnitt auf transparentem Hintergrund. Die ovale, hellblaue Virushülle (Lipidmembran) mit dunkel petrolfarbener Innenschicht trägt rundum einen Kranz aus zwölf goldbraunen, keulenförmigen Spike-Proteinen sowie kleine, paarig angeordnete gelbe Membranproteine. Das Innere füllt das helikale Nukleokapsid: ein spiralig aufgewundener Strang aus blauen Nukleokapsid-Proteinen mit eingelagertem rotem RNA-Faden. Alle Strukturen sind schwarz konturiert; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Behülltes Plusstrang-RNA-Virus (Betacoronavirus): Das Spike-Protein bindet an den ACE2-Rezeptor und ist Zielantigen der COVID-19-Impfstoffe; Mutationen im Spike prägen neue Varianten. Die Lipidhülle macht das Virus empfindlich gegenüber alkoholischen Desinfektionsmitteln.",
         hinweise_extra="Die Quelle bietet dasselbe Motiv in zehn weiteren Farbvarianten an (z. B. blau, grün, grau)."),
    dict(id=858, fid=797522, name="Influenza0001.png", groesse=(1280, 1175),
         sha256="3cd8cc9319d2db96eebd61c91ee97eb907a487f6b4abc2dd9b1b9140e822933e",
         fachgebiet="Mikrobiologie (Virologie); Infektiologie; Pneumologie",
         koerperregion="Erregerdarstellung (submikroskopisch); Zielorgan: Atemwege",
         befund_kurz="Influenzavirus-Virion",
         titel="Influenzavirus im schematischen Querschnitt",
         diagnose="Influenzavirus – Erreger der Influenza (Aufbau des Virions)",
         beschreibung="Farbige Vektorillustration eines Influenzavirus im schematischen Querschnitt auf transparentem Hintergrund. Die rundliche, hellgraublaue Virushülle ist innen von einer Kette kleiner weißer Kreise (Matrixprotein-Schicht) ausgekleidet. Aus der Hülle ragen abwechselnd blaue, länglich-keulenförmige Trimere auf dreiteiligem Stiel (Hämagglutinin) und rote, pilzförmige Proteine auf dünnem Stiel (Neuraminidase). Im graublauen Inneren liegen mehrere parallel angeordnete, weiße, schraubig gewundene Bänder als Darstellung der segmentierten Ribonukleoprotein-Komplexe (RNA-Genom). Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Hämagglutinin (H) vermittelt die Bindung an Sialinsäure-Rezeptoren, Neuraminidase (N) die Freisetzung neuer Viren – Angriffspunkt der Neuraminidasehemmer (z. B. Oseltamivir); daher Subtypbezeichnungen wie H1N1 oder H3N2. Das Genom von Influenza A und B besteht aus 8 RNA-Segmenten (die Zahl der Bänder im Bild ist schematisch); der Austausch ganzer Segmente (Reassortment) erklärt Antigenshift und Pandemien.",
         hinweise_extra="Die Zahl der gezeichneten RNA-Bänder entspricht nicht der realen Segmentzahl (8)."),
    dict(id=659, fid=743730, name="HIV0001.png", groesse=(2084, 2084),
         sha256="5526028b26a18cb8a2106a2ac5c5b6721113ba71ff4d1aadfd32f67210443896",
         fachgebiet="Mikrobiologie (Virologie); Infektiologie; Immunologie",
         koerperregion="Erregerdarstellung (submikroskopisch); Zielzellen: CD4-positive Immunzellen",
         befund_kurz="HIV-Virion",
         titel="HIV (humanes Immundefizienz-Virus) im schematischen Querschnitt",
         diagnose="HIV – Erreger von HIV-Infektion und AIDS (Aufbau des Virions)",
         beschreibung="Farbige Vektorillustration eines HIV-Viruspartikels im schematischen Querschnitt, mittig auf großzügigem transparentem Hintergrund. Die runde Hülle besteht aus einer rosafarbenen Lipidschicht mit grauer Kontur, aus der türkisfarbene, blütenartige Hüllprotein-Komplexe (Env, gp120/gp41) auf kurzen Stielen herausragen. Unter der Hülle liegt eine Schicht hellblauer Matrixproteine, das Innere ist violett gefärbt. Zentral liegt das kegelförmige, türkisfarbene Kapsid mit zwei hellblauen RNA-Strängen. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="HIV ist ein Retrovirus (Lentivirus) mit zwei Kopien einzelsträngiger Plusstrang-RNA; das kegelförmige Kapsid besteht aus p24, das im HIV-Suchtest der 4. Generation zusammen mit Antikörpern nachgewiesen wird. gp120 bindet an CD4 und die Korezeptoren CCR5/CXCR4 – daraus erklären sich die Zielzellen (CD4-T-Zellen, Makrophagen) und das Wirkprinzip der Entry-Inhibitoren.",
         hinweise_extra="Breiter transparenter Rand um das Motiv (für die App ggf. zuschneiden und dann als bearbeitet kennzeichnen)."),
    dict(id=773, fid=792658, name="StaphylococcusAureus0001.png", groesse=(1309, 1309),
         sha256="15ff7fe02ec4ed75198a07d3c49e140fb40e22b0f2a5fb122ef62d4552d8a95c",
         fachgebiet="Mikrobiologie (Bakteriologie); Infektiologie",
         koerperregion="Erregerdarstellung (mikroskopische Ebene)",
         befund_kurz="Staphylococcus-aureus-Zelle",
         titel="Staphylococcus aureus – schematische Bakterienzelle",
         diagnose="Staphylococcus aureus (grampositiver Kokkus) – Aufbau der Bakterienzelle",
         beschreibung="Schematische Vektorillustration einer einzelnen kugelförmigen Bakterienzelle (Kokkus) im Anschnitt auf transparentem Hintergrund. Eine dicke, goldgelbe Zellwand mit dunkler olivbrauner Kontur umschließt das blassgelbe Zytoplasma. Darin liegt locker geknäuelt ein ringförmig geschlossener, graugrüner DNA-Doppelstrang (Bakterienchromosom). Weitere Zellbestandteile wie Ribosomen, Plasmide oder Kapsel sind nicht dargestellt; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Mikroskopisch typisch sind grampositive Kokken in Haufen (traubenförmig) – die Einzelzelle im Bild zeigt das nicht. Die dicke Peptidoglykan-Zellwand ist Angriffspunkt der Betalaktame; bei MRSA vermittelt das veränderte Penicillin-bindende Protein PBP2a die Resistenz. Klinisch u. a. Haut- und Weichteilinfektionen, Endokarditis, Osteomyelitis und toxinvermittelte Erkrankungen.",
         hinweise_extra=""),
    dict(id=527, fid=636708, name="Tuberculosis0001-grey.png", groesse=(2049, 1287),
         sha256="5d4ae99110ced40020b6fd9d3bfd4282447b0bce13e9a7f4e0f9e450bd13a32c",
         fachgebiet="Pneumologie; Infektiologie; Mikrobiologie",
         koerperregion="Thorax – Atemwege und Lunge (beidseits)",
         befund_kurz="Lungentuberkulose-Mykobakterien",
         titel="Lungentuberkulose: Lunge mit Herden und Lupenausschnitt der Mykobakterien",
         diagnose="Lungentuberkulose (Mycobacterium tuberculosis)",
         beschreibung="Graustufen-Vektorillustration auf transparentem Hintergrund, bestehend aus zwei Teilen. Rechts sind Kehlkopf, Luftröhre und beide Lungenflügel in der Ansicht von vorn dargestellt; der Bronchialbaum ist weiß hervorgehoben. Als weiße, runde Herde (tuberkulöse Läsionen/Kavernen) erscheinen ein kleiner Herd im Oberfeld und ein größerer im Mittelfeld der rechten Lunge (links im Bild) sowie ein großer Herd im Unterfeld der linken Lunge. Links zeigt ein kreisrunder Lupenausschnitt, über gepunktete Linien mit dem kleinen Oberfeldherd verbunden, zahlreiche graue, stäbchenförmige, teils gekrümmte und sich überkreuzende Bakterien (Mykobakterien). Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Die postprimäre Tuberkulose bevorzugt die gut belüfteten Oberlappen (Spitzenherde, Kavernen); Leitsymptome sind Husten über 2–3 Wochen, Fieber, Nachtschweiß und Gewichtsverlust. Mykobakterien sind säurefeste Stäbchen (Ziehl-Neelsen-Färbung) und wachsen sehr langsam – Diagnostik mit Sputum-Mikroskopie, PCR und Kultur.",
         hinweise_extra="Graustufenfassung („Tuberculosis - Grey“) – die einzige PNG-Darstellung dieses Eintrags."),
    dict(id=725, fid=790974, name="PlasmodiumFalciparumInfectedRBC0001.png", groesse=(1188, 1188),
         sha256="19252f66c522db9011274e458d81c7472b8d1ea7cdf08a4818b97e0aaaf43ef4",
         fachgebiet="Infektiologie/Tropenmedizin; Parasitologie; Hämatologie",
         koerperregion="Blut – Erythrozyt (zelluläre Ebene)",
         befund_kurz="Plasmodium-falciparum-Erythrozyt",
         titel="Mit Plasmodium falciparum infizierter Erythrozyt (Schnittbild)",
         diagnose="Malaria tropica – Plasmodium falciparum im Erythrozyten",
         beschreibung="Schematische Vektorillustration eines mit Plasmodium falciparum infizierten roten Blutkörperchens im Anschnitt auf transparentem Hintergrund. Der Erythrozyt ist als rosaroter Kreis mit dunklerem Schattenrand dargestellt; in seinem Zytoplasma liegen mehrere schmale, leicht gebogene hellgrüne Membranspalten (Maurer-Spalten). Zentral liegt der große, blass graublaue Parasit, umgeben von einem breiten hellgrünen Saum (parasitophore Vakuole) mit schlauchförmigen Ausläufern nach oben und rechts unten. Im Parasiten erkennt man einen violettblauen Zellkern mit umgebenden weißen, unterbrochenen Membranbögen (angedeutetes endoplasmatisches Retikulum), ein beigefarbenes rundes Bläschen und eine bräunliche ovale Nahrungsvakuole mit dunklen Stäbchen (Hämozoin-Kristalle); am unteren Rand zeigen zwei kleine runde Einstülpungen der Parasitenmembran die Aufnahme von Erythrozytenzytoplasma (Zytostome). Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="P. falciparum verursacht die Malaria tropica, die gefährlichste Malariaform: Infizierte Erythrozyten haften über parasitäre Oberflächenproteine (PfEMP1) am Endothel (Zytoadhärenz) – Grundlage von zerebraler Malaria und Organversagen. Bei Fieber nach Tropenaufenthalt immer an Malaria denken; Diagnostik mit dickem Tropfen, dünnem Blutausstrich und Schnelltest.",
         hinweise_extra=""),
    dict(id=270, fid=631408, name="IxodesScapularisTickFemale0004.png", groesse=(1472, 877),
         sha256="2e2aa1c329e04106645efe1f4c39c86b11ce7d23ddd5d746936a4d15def09663",
         fachgebiet="Infektiologie; Parasitologie (medizinische Entomologie)",
         koerperregion="Haut (Zeckenstich) – Darstellung des Vektors",
         befund_kurz="Ixodes-Zecke-Weibchen",
         titel="Weibliche Schildzecke (Ixodes scapularis) in Saughaltung",
         diagnose="Schildzecke (Ixodes) – Vektor der Lyme-Borreliose u. a.",
         beschreibung="Vektorillustration einer weiblichen Schildzecke (Ixodes scapularis) auf transparentem Hintergrund, schräg von vorn gesehen. Der Körper ist steil aufgerichtet, das Mundwerkzeug zeigt in der Bildmitte nach unten – die typische Saughaltung; die Haut des Wirts ist nicht gezeichnet. Der große, glänzende, rosabraune Hinterleib wird im vorderen Teil von einem grauen Rückenschild (Scutum) bedeckt; beim Weibchen bedeckt das Scutum nur den vorderen Teil des Rückens. Die acht graubraunen, gegliederten Beine mit hellen Gelenkringen sind seitlich ausgebreitet. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Ixodes scapularis ist der nordamerikanische Überträger der Lyme-Borreliose; in Mitteleuropa überträgt der eng verwandte Gemeine Holzbock (Ixodes ricinus) Borrelien und FSME-Viren. Zecken möglichst früh mit Pinzette oder Zeckenkarte entfernen (das Borrelien-Übertragungsrisiko steigt mit der Saugdauer) und die Stichstelle wochenlang auf ein Erythema migrans beobachten.",
         hinweise_extra="Nordamerikanische Art (I. scapularis); für europäische Fälle im Text auf I. ricinus verweisen (sehr ähnliche Gestalt)."),
    dict(id=978, fid=2474084, name="BullseyeRash_Foot.png", groesse=(4167, 4167),
         sha256="ccad0fa0dbf92d47e1772d3afcb988bac5653b3ea50026f1d51bef16d2ee2b9e",
         fachgebiet="Dermatologie; Infektiologie",
         koerperregion="Untere Extremität – Fuß und Sprunggelenk (Fußrücken)",
         befund_kurz="Erythema-migrans-Fuss",
         titel="Erythema migrans (Schießscheiben-Erythem) am Fuß",
         diagnose="Lyme-Borreliose, Frühstadium: Erythema migrans",
         beschreibung="Farbige Illustration eines Fußes mit Knöchelregion in Seitenansicht (Zehen nach links) auf transparentem Hintergrund; helle Haut mit dunkelroter Kontur, der Unterschenkel läuft nach oben weich aus. Auf dem Fußrücken vor dem Knöchel liegt eine schießscheibenartige Hautrötung: ein winziger roter Punkt in der Mitte (Stichstelle), umgeben von einer hellen Zone, einem unscharf begrenzten roten Innenring, einem hautfarbenen Zwischenring und einem roten Außenring mit ausgefranstem Rand. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Das Erythema migrans ist eine klinische Diagnose: eine Tage bis Wochen nach dem Zeckenstich auftretende, sich zentrifugal ausbreitende Rötung (≥ 5 cm), oft mit zentraler Abblassung. Die Serologie ist im Frühstadium häufig noch negativ – nicht abwarten, sondern antibiotisch behandeln (z. B. Doxycyclin). Nicht jedes Erythema migrans zeigt das klassische Schießscheibenmuster.",
         hinweise_extra="Hauttyp laut Eintrag hell (Fitzpatrick-Typ I); eine Schwarz-Weiß-Variante ist an der Quelle verfügbar."),
    dict(id=16, fid=626769, name="Anopheles0001.png", groesse=(1906, 1163),
         sha256="d7829dd3b4b4474a7edac3d34049dcf5449807102342a0684bacd817336beeb8",
         fachgebiet="Tropenmedizin; Parasitologie (medizinische Entomologie)",
         koerperregion="entfällt (Vektor/Insekt)",
         befund_kurz="Anopheles-Muecke",
         titel="Anopheles-Mücke (Malariaüberträger), Seitenansicht",
         diagnose="Anopheles-Stechmücke – Vektor der Malaria",
         beschreibung="Vektorillustration einer Stechmücke der Gattung Anopheles in Seitenansicht (Kopf rechts) auf transparentem Hintergrund. Die bräunlichen Flügel liegen zusammengelegt über dem hellbeigen Hinterleib, der dunkelgraue Segmentflecken trägt; der Brustabschnitt ist braun-beige mit hellen Flecken. Am Kopf sind ein großes dunkles Facettenauge, eine schräg nach oben gerichtete Antenne sowie nach vorn gestreckte, etwa gleich lange Taster und Stechrüssel zu erkennen. Die sechs sehr langen, dünnen Beine sind hell-dunkel gebändert. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Nur weibliche Anopheles-Mücken übertragen Plasmodien, vor allem in der Dämmerung und nachts – daher Expositionsprophylaxe mit imprägniertem Moskitonetz und Repellents. Bestimmungsmerkmale: Taster beim Weibchen etwa so lang wie der Rüssel, Ruhehaltung mit schräg vom Untergrund abstehendem Hinterleib (im Bild nicht dargestellt).",
         hinweise_extra="Graustufen- und Schwarz-Weiß-Varianten sind an der Quelle verfügbar."),
    dict(id=902, fid=799977, name="Mosquito_Inset0001.png", groesse=(1780, 1651),
         sha256="2af205602775c5d5dfae08f18cd17c53618b2fc1fd11e85cfec8fc61b81b1c84",
         fachgebiet="Tropenmedizin; Infektiologie; Parasitologie (medizinische Entomologie)",
         koerperregion="Haut (Mückenstich)",
         befund_kurz="Aedes-Muecke-Stich",
         titel="Stechmücke (Aedes aegypti) beim Blutsaugen – Lupenausschnitt",
         diagnose="Stich von Aedes aegypti – Vektor von Dengue, Zika, Chikungunya und Gelbfieber",
         beschreibung="Kreisrunder Lupenausschnitt (Inset) als Vektorillustration mit weichem Schatten um den Kreis auf transparentem Hintergrund. Im oberen Teil ist hellblauer Himmel zu sehen, unten ein beiger Hautquerschnitt. Auf der Haut sitzt eine dunkelbraune Stechmücke mit weißen Zeichnungen und schwarz-weiß gebänderten Beinen (Aedes aegypti), die ihren Rüssel in die Haut sticht. Unter der Hautoberfläche ist an der Stichstelle ein verschwommener roter Blutfleck angedeutet. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Aedes aegypti (Gelbfiebermücke) sticht überwiegend tagsüber – anders als die dämmerungs- und nachtaktive Anopheles – und überträgt Dengue-, Zika-, Chikungunya- und Gelbfieberviren. Bei Fieber nach Tropenreise neben Malaria auch an Dengue denken (Thrombozytopenie, Exanthem, Warnzeichen eines schweren Verlaufs).",
         hinweise_extra="Halbtransparenter Schlagschatten um den Kreis."),
    dict(id=508, fid=636258, name="TCell0001.png", groesse=(862, 834),
         sha256="6446bf68a1aa6cf409391b008bb448dd3a466f42a74cca93b202657c2a139cc0",
         fachgebiet="Immunologie; Hämatologie",
         koerperregion="Blut und lymphatische Organe (zelluläre Ebene)",
         befund_kurz="T-Lymphozyt",
         titel="T-Lymphozyt (T-Zelle), schematisch",
         diagnose="T-Lymphozyt – Zelle der adaptiven Immunabwehr",
         beschreibung="Schematische Vektorillustration einer einzelnen T-Zelle auf transparentem Hintergrund. Eine große, runde, stahlblaue Fläche (am ehesten der für Lymphozyten typische große Zellkern) füllt den größten Teil der Zelle aus; der schmale Zytoplasmasaum verläuft farblich von Hellblau (oben) nach Blassgelbgrün (unten). Der Zellrand ist rundum mit zahlreichen kurzen, fingerförmigen Fortsätzen (Mikrovilli) besetzt und dunkel petrolfarben konturiert; einzelne Fortsätze sind auch auf der Zelloberfläche angedeutet. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Im Blutausstrich sind T- und B-Lymphozyten morphologisch nicht zu unterscheiden (kleine Zelle, großer runder Kern, schmaler Zytoplasmasaum) – die Zuordnung gelingt erst mit Durchflusszytometrie (z. B. CD3, CD4, CD8). CD4-T-Helferzellen sind die Hauptzielzellen von HIV; ihr Abfall bestimmt das Risiko opportunistischer Infektionen.",
         hinweise_extra=""),
    dict(id=50, fid=627908, name="BCell0001.png", groesse=(1364, 1372),
         sha256="d5f3b5d31c12d88e71444c3214593d1143e82a52956bc747c7469202e0733543",
         fachgebiet="Immunologie; Hämatologie",
         koerperregion="Blut und lymphatische Organe (zelluläre Ebene)",
         befund_kurz="B-Lymphozyt",
         titel="B-Lymphozyt (B-Zelle), schematisch",
         diagnose="B-Lymphozyt – Zelle der humoralen adaptiven Immunabwehr",
         beschreibung="Schematische Vektorillustration einer einzelnen B-Zelle auf transparentem Hintergrund. Eine große, runde, karamellbraune Fläche (am ehesten der für Lymphozyten typische große Zellkern) nimmt den größten Teil der Zelle ein; der schmale Zytoplasmasaum verläuft farblich von Hellorange (oben) nach Blassrosa (unten). Rundum trägt die Zelle zahlreiche lange, fingerförmige Mikrovilli, sodass der Rand stark gekräuselt wirkt; einzelne Fortsätze sind auch auf der Zelloberfläche angedeutet. Die Kontur ist dunkelbraun; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="B-Zellen erkennen Antigene über den B-Zell-Rezeptor (membranständiges Immunglobulin) und differenzieren nach Aktivierung zu antikörperbildenden Plasmazellen. Klinischer Bezug: chronische lymphatische Leukämie, B-Zell-Lymphome und Anti-CD20-Therapie (z. B. Rituximab).",
         hinweise_extra=""),
    dict(id=877, fid=798477, name="Macrophage0008.png", groesse=(1342, 1334),
         sha256="e3d80ebb3e4ad5508fb79d3a8d7ff42d8f30d6e20e0d009be647d6d1ee83f3d4",
         fachgebiet="Immunologie",
         koerperregion="Gewebe und Organe (zelluläre Ebene)",
         befund_kurz="Makrophage",
         titel="Makrophage (Fresszelle), schematisch",
         diagnose="Makrophage – Phagozyt der angeborenen Immunabwehr",
         beschreibung="Flache, schematische Vektorillustration einer Makrophage auf transparentem Hintergrund. Die blassgrüne Zelle mit kräftiger dunkelgrüner Kontur hat einen unregelmäßigen Umriss mit mehreren fingerförmigen Fortsätzen (Pseudopodien), vor allem links, oben und unten. In der unteren rechten Zellhälfte liegt ein großer, bohnen- bis nierenförmiger olivgrüner Zellkern. Weitere Organellen sind nicht dargestellt; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Makrophagen gehen aus Blutmonozyten hervor, phagozytieren Erreger und Zelltrümmer und präsentieren Antigene über MHC-II-Moleküle. Gewebsständige Formen tragen eigene Namen: Kupffer-Zellen (Leber), Alveolarmakrophagen (Lunge), Mikroglia (ZNS), Osteoklasten (Knochen); bei der Tuberkulose bilden sie Epitheloidzellgranulome.",
         hinweise_extra=""),
    dict(id=17, fid=626829, name="Antibody0001.png", groesse=(1309, 1282),
         sha256="6e59c8169a1549d8e7e6839a5466ef7f4358f0fa149782d0e61e735cbef07fbf",
         fachgebiet="Immunologie",
         koerperregion="entfällt (Molekül; Blutplasma und Gewebeflüssigkeit)",
         befund_kurz="IgG-Antikoerper",
         titel="Antikörper (Immunglobulin G), Y-förmiges Schema",
         diagnose="Immunglobulin G (IgG) – Grundstruktur eines Antikörpers",
         beschreibung="Flache Vektorillustration eines Y-förmigen Antikörpermoleküls in Hellblau mit schwarzer Kontur, schräg gedreht auf transparentem Hintergrund. Jeder der beiden Arme besteht aus zwei parallel liegenden Ketten: außen eine kürzere (leichte Kette), innen eine längere (schwere Kette), getrennt durch eine schwarze Linie. Der Stamm besteht aus zwei parallelen Balken (Fc-Anteil der beiden schweren Ketten). In der Gelenkregion zwischen Armen und Stamm ist ein kleines Rechteck als Verbindung angedeutet. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Die Fab-Arme binden mit ihren variablen Enden das Antigen, der Fc-Teil vermittelt Effektorfunktionen (Komplementaktivierung, Opsonierung, Bindung an Fc-Rezeptoren). IgG ist der häufigste Serum-Antikörper, plazentagängig und Marker einer abgelaufenen Infektion bzw. bestehenden Immunität – im Gegensatz zum früh gebildeten IgM.",
         hinweise_extra=""),
    dict(id=383, fid=633051, name="Neutrophil0007.png", groesse=(1207, 1218),
         sha256="575ccee8b59ef65e4ec9488bb28e8b32056b5485c4f5e7392e834d632200b41a",
         fachgebiet="Hämatologie; Immunologie",
         koerperregion="Blut (zelluläre Ebene)",
         befund_kurz="Neutrophiler-Granulozyt",
         titel="Neutrophiler Granulozyt, schematisch",
         diagnose="Neutrophiler Granulozyt – Zelle der angeborenen Immunabwehr",
         beschreibung="Schematische Vektorillustration eines neutrophilen Granulozyten auf transparentem Hintergrund. Die hellblaue Zelle mit dunkel graublauer Kontur hat einen unregelmäßigen Umriss mit kleinen Ausstülpungen. Zentral liegt ein dreigelappter, lavendelvioletter Zellkern, dessen Segmente durch dünne Brücken verbunden sind. Am Zellrand sind kleine dunkle, geschwungene Striche angedeutet (Membranfalten bzw. Granula). Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Segmentkernige neutrophile Granulozyten (meist 3–5 Segmente) sind die häufigsten Leukozyten und die ersten Abwehrzellen am Ort einer bakteriellen Entzündung; eine Neutrophilie mit Linksverschiebung spricht für eine bakterielle Infektion. Bei Neutropenie (< 500/µl) besteht ein hohes Infektionsrisiko – Fieber in der Neutropenie ist ein Notfall.",
         hinweise_extra=""),
    dict(id=228, fid=630872, name="HumanHeart0001.png", groesse=(1207, 1694),
         sha256="4a36e65d74c1e21b861ef2dc85f2a2544e94c71c11b683ffa616fd4e99fe13aa",
         fachgebiet="Anatomie; Kardiologie",
         koerperregion="Herz und große Gefäße (Mediastinum)",
         befund_kurz="Herz-Ansicht-ventral",
         titel="Herz mit großen Gefäßen in der Ansicht von vorn",
         diagnose="Anatomie des Herzens (Normalbefund)",
         beschreibung="Farbige Vektorillustration des Herzens mit den herznahen großen Gefäßen in der Ansicht von vorn auf transparentem Hintergrund. Blau gefärbt sind die obere Hohlvene (links im Bild) mit der von rechts oben einmündenden linken V. brachiocephalica, die untere Hohlvene unten links sowie der aus dem Herzen nach oben ziehende Truncus pulmonalis; rot sind die Aorta ascendens mit Aortenbogen und Gefäßstümpfe am rechten Bildrand. Das große, pfirsichfarbene rechte Herzohr liegt links im Bild, das kleinere linke Herzohr rechts oben. Auf der rötlich-orangen Herzoberfläche verzweigen sich feine rote Koronararterien und blaue Herzvenen, u. a. entlang der vorderen Interventrikularfurche. Keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Farbkonvention: Blau steht für sauerstoffarmes, Rot für sauerstoffreiches Blut – deshalb ist der Truncus pulmonalis blau. In der Vorderansicht bildet überwiegend der rechte Ventrikel die Vorderwand, der linke Ventrikel die Herzspitze; gut zur Orientierung bei Fällen zu KHK, Herzinsuffizienz oder Perikarderguss.",
         hinweise_extra="Die englische Eintragsbeschreibung lautet „Human heart grey scale“, die Standarddatei ist jedoch farbig (Graustufenvariante an der Quelle separat verfügbar)."),
    dict(id=231, fid=630892, name="HumanLungs0001.png", groesse=(1238, 1645),
         sha256="764e56aad92f3e7af76585ec95c6820a0f0a78a5c1fd57bf32f56eb5c1999be5",
         fachgebiet="Anatomie; Pneumologie",
         koerperregion="Thorax – Atemwege und Lunge",
         befund_kurz="Lunge-Atemwege-ventral",
         titel="Atemwege und Lunge in der Ansicht von vorn",
         diagnose="Anatomie der unteren Atemwege und der Lunge (Normalbefund)",
         beschreibung="Vektorillustration der unteren Atemwege in zarten Rosatönen mit rotbrauner Kontur, Ansicht von vorn, auf transparentem Hintergrund. Oben ist der Kehlkopf angedeutet, darunter die Luftröhre mit quer verlaufenden Knorpelspangen. An der dunkler graurosa hinterlegten Luftröhrengabelung (Bifurkation) gehen die beiden Hauptbronchien ab. In beiden Lungenflügeln verzweigt sich der Bronchialbaum als hellere, baumartige Struktur bis in die Peripherie. Lungenlappen, Fissuren und die Herzaussparung der linken Lunge sind nicht eingezeichnet; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Schema ohne Lappengliederung: Die rechte Lunge hat drei, die linke zwei Lappen – bei Fällen zu Pneumonie oder Bronchialkarzinom ggf. ergänzen. Der rechte Hauptbronchus ist kürzer, weiter und verläuft steiler – aspirierte Fremdkörper und zu tief eingeführte Tuben gelangen daher meist nach rechts.",
         hinweise_extra=""),
    dict(id=506, fid=636203, name="Syringe0002.png", groesse=(1054, 1630),
         sha256="a3a8f1ed26e17d22ae48fac71cab013d7357e6b02351c4dcd86d6dfa906764e7",
         fachgebiet="Praktische Fertigkeiten; Pharmakologie",
         koerperregion="entfällt (Medizinprodukt)",
         befund_kurz="Spritze-mit-Kanuele",
         titel="Einmalspritze mit aufgesetzter Kanüle",
         diagnose="Medizinisches Instrument: Einmalspritze mit Kanüle",
         beschreibung="Vektorillustration einer Einmalspritze, diagonal von links oben nach rechts unten auf transparentem Hintergrund. Oben liegt der weißgraue Kolben mit Daumenplatte, darunter die Fingerauflage und der transparente Spritzenzylinder mit Glanzlichtern. Ein dunkelgrauer Gummistopfen mit zwei Dichtringen begrenzt die gelbe Flüssigkeit, die den unteren Teil des Zylinders füllt. Am Konus sitzt eine Kanüle mit angeschliffener Spitze. Keine Skalierung, keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Neutrales Bild für Fälle zu Injektionen (s. c., i. m., i. v.), Impfungen, Blutentnahme oder Lokalanästhesie; Wirkstoff, Dosis und Applikationsweg im Falltext angeben. Die Quelle bietet dasselbe Motiv auch mit blauer und rosafarbener Flüssigkeit an.",
         hinweise_extra="Die englische Eintragsbeschreibung nennt „blue liquid“, die Standarddatei zeigt jedoch gelbe Flüssigkeit (Varianten blau, rosa, gelb an der Quelle)."),
    dict(id=676, fid=768484, name="BloodSmearWright-GiemsaStain0001.png", groesse=(2084, 2084),
         sha256="56c96fff9bed284160f8bfdf2b23073131b145ca2b1ce388140e6e65254616c9",
         fachgebiet="Labormedizin; Hämatologie",
         koerperregion="entfällt (Laborpräparat aus peripherem Blut)",
         befund_kurz="Blutausstrich-Objekttraeger",
         titel="Gefärbter Blutausstrich auf einem Objektträger",
         diagnose="Peripherer Blutausstrich (Labormethode, Wright-Giemsa-Färbung)",
         beschreibung="Vektorillustration eines gläsernen Objektträgers in perspektivischer Schrägaufsicht mit sichtbarer Glaskante, mittig auf großem transparentem Hintergrund. Das linke Drittel ist als mattierter, hellgrauer Beschriftungsbereich dargestellt (unbeschriftet). Auf dem klaren Glas daneben liegt ein rosa-violett gefärbter Blutausstrich in Zungenform: am Ausstrichbeginn links etwas kräftiger rötlich, nach rechts gleichmäßig zur abgerundeten Fahne auslaufend, mit hellblauem Randsaum. Einzelne Zellen sind nicht dargestellt; keine Beschriftungen, kein Text im Bild.",
         lernhinweise="Beurteilt wird der dünn ausgezogene Bereich vor der Fahne, in dem die Zellen einschichtig nebeneinanderliegen – dort Differenzialblutbild, Erythrozytenmorphologie und Malariaparasiten im dünnen Ausstrich. Wright-, Giemsa- und Pappenheim-Färbung gehören zu den Romanowsky-Färbungen (Eosin plus Methylenblau-Derivate).",
         hinweise_extra="Breiter transparenter Rand um das Motiv (für die App ggf. zuschneiden und dann als bearbeitet kennzeichnen)."),
]


# --------------------------------------------------------------------------------------------
# Eintragsseite lesen (serverseitig gerendertes HTML; Dateiliste im eingebetteten RSC-Datenstrom)
# --------------------------------------------------------------------------------------------
LABELS = {"Licensing:", "Category:", "Description", "Representation", "Keywords", "Collection", "Creator",
          "Credit", "Image Type", "Illustration Software/Version", "Category", "Submission Date:",
          "Creation Date:", "Modify Date:"}


def page_text(t: str) -> list[str]:
    x = re.sub(r"<script.*?</script>", " ", t, flags=re.S)
    x = re.sub(r"<style.*?</style>", " ", x, flags=re.S)
    x = html.unescape(re.sub(r"<[^>]+>", "\n", x))
    return [z.strip() for z in x.splitlines() if z.strip()]


def after(lines: list[str], key: str, start: int = 0) -> str:
    """Wert hinter einer Feldbezeichnung; leer, wenn das Feld fehlt oder direkt ein anderes Feld folgt."""
    for i in range(start, len(lines) - 1):
        if lines[i] == key:
            v = lines[i + 1]
            return "" if v in LABELS else v
    return ""


def rsc(t: str) -> str:
    chunks = re.findall(r'self\.__next_f\.push\(\[1,(".*?")\]\)</script>', t, flags=re.S)
    return "".join(json.loads(c) for c in chunks)


def parse_eintrag(eid: int, t: str) -> dict:
    lines = page_text(t)
    code = f"BIOART-{eid:06d}"
    if code not in lines:
        raise RuntimeError(f"Eintrag {eid}: Kennung {code} nicht auf der Seite gefunden")
    i = lines.index(code)
    k = lines.index("Keywords") if "Keywords" in lines else 0
    meta = dict(code=code, titel=lines[i + 1], lizenz=after(lines, "Licensing:"),
                eingereicht=after(lines, "Submission Date:"), erstellt=after(lines, "Creation Date:"),
                kategorie=after(lines, "Category:"), schlagwoerter=after(lines, "Keywords"),
                sammlung=after(lines, "Collection", k), urheber=after(lines, "Creator", k),
                credit=after(lines, "Credit", k), bildtyp=after(lines, "Image Type", k))
    try:
        d0 = lines.index("Description")
        d1 = lines.index("Representation", d0)
        meta["beschreibung_en"] = " ".join(lines[d0 + 1:d1])
    except ValueError:
        meta["beschreibung_en"] = ""
    dateien = {}
    for m in re.finditer(r'\{"fileId":(\d+),"s3Location":"[^"]+","uploadDate":"[^"]*","name":"([^"]+)",'
                         r'.*?"caption":"([^"]*)","srcImg":"([^"]+)"\}', rsc(t)):
        dateien[int(m.group(1))] = dict(name=m.group(2), caption=m.group(3), src=m.group(4))
    meta["dateien"] = dateien
    return meta


def holen(s, url: str) -> str:
    r = s.get(url, timeout=60)
    r.raise_for_status()
    time.sleep(PAUSE)
    return r.text


def sha256(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def kuerzen(s: str, n: int = 300) -> str:
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " …"


def main():
    s = kt._sess()
    seiten = RAW / "seiten"
    seiten.mkdir(parents=True, exist_ok=True)
    cache = "--cache" in sys.argv   # gespeicherte Seiten wiederverwenden (z. B. bei erneutem Lauf am selben Tag)

    def seite(url: str, datei: str) -> str:
        p = seiten / datei
        if cache and p.exists():
            return p.read_text(encoding="utf-8")
        t = holen(s, url)
        p.write_text(t, encoding="utf-8")
        return t

    # 1) Nutzungsbedingungen einmal prüfen
    terms = seite(f"{BASE}/terms", "terms.html")
    if TERMS_ZITAT not in re.sub(r"\s+", " ", " ".join(page_text(terms))):
        raise RuntimeError("Nutzungsbedingungen geändert – Lizenz erneut manuell prüfen!")

    man = kt.Manifest(KEY)
    if man.path.exists():                       # Manifest dieser Quelle neu aufbauen
        man.path.unlink()
    for alt in STAGING.glob("BioArt_*.png"):    # alte Staging-Dateien dieser Quelle entfernen
        alt.unlink()

    for b in BILDER:
        eid, fid = b["id"], b["fid"]
        # 2) Eintragsseite: Lizenz, Urheber, Credit, Datei prüfen
        t = seite(f"{BASE}/bioart/{eid}", f"bioart_{eid}.html")
        meta = parse_eintrag(eid, t)
        if meta["lizenz"] != "Public Domain":
            raise RuntimeError(f"Eintrag {eid}: Lizenz ist „{meta['lizenz']}“, nicht „Public Domain“ – nicht verwenden!")
        datei = meta["dateien"].get(fid)
        if not datei or datei["src"] != f"/api/bioarts/{eid}/files/{fid}":
            raise RuntimeError(f"Eintrag {eid}: Datei {fid} nicht (mehr) auf der Eintragsseite gelistet")
        if datei["name"] != b["name"]:
            print(f"  Hinweis: Dateiname geändert ({b['name']} -> {datei['name']})")

        # 3) Bilddatei laden (vorhandene Rohdatei wird wiederverwendet) und gegen geprüfte Fassung abgleichen
        url = BASE + datei["src"]
        raw = RAW / f"{eid}_{fid}_{b['name']}"
        if not raw.exists():
            kt.download(url, raw)
            time.sleep(PAUSE)
        if sha256(raw) != b["sha256"]:
            raise RuntimeError(f"Eintrag {eid}: Datei weicht von der visuell geprüften Fassung ab – neu sichten!")

        # 4) Aufbereiten
        dest = STAGING / f"BioArt_{eid}_{kt.slug(b['befund_kurz'])}.png"
        with Image.open(raw) as im:
            im.load()
            size, mode = im.size, im.mode
            if size != b["groesse"] or mode != "RGBA":
                raise RuntimeError(f"Eintrag {eid}: unerwartetes Format {size} {mode}")
            # transparenter Hintergrund: mindestens 15 % der Pixel vollständig transparent
            # (Eckpixel taugen nicht immer: bei 506 reicht die Kanülenspitze, bei 978 der Unterschenkel bis zum Rand)
            hintergrund_transparent = im.getchannel("A").histogram()[0] >= 0.15 * size[0] * size[1]
            if max(size) > 2048:
                kt.save_png(im, dest)          # proportional auf 2048 px (Lanczos), Alphakanal bleibt
                with Image.open(dest) as im2:
                    neu = im2.size
                bearbeitung = (f"proportional verkleinert von {size[0]} × {size[1]} px auf {neu[0]} × {neu[1]} px "
                               "(längste Seite 2048 px, Lanczos) und als PNG neu gespeichert; Transparenz erhalten, "
                               "eingebettete PNG-Textmetadaten nicht übernommen; sonst unverändert")
                zusatz = ", bearbeitet (verkleinert)"
            else:
                shutil.copyfile(raw, dest)     # Originaldatei byte-genau
                bearbeitung = "unverändert"
                zusatz = ""

        # 5) Manifest
        hinweise = ["Keine Beschriftungen/kein Text im Bild."]
        hinweise.append(f"Credit laut Eintrag: „{meta['credit']}“." if meta["credit"] else
                        "Credit-Feld des Eintrags leer; Urheber laut Eintrag: " + meta["urheber"] + ".")
        if hintergrund_transparent:
            hinweise.append("PNG mit transparentem Hintergrund (Alphakanal); auf farbigem/dunklem Grund ggf. weißen "
                            "Hintergrund hinterlegen und dann als bearbeitet kennzeichnen.")
        if max(size) < 900:
            hinweise.append(f"Kleines Originalformat ({size[0]} × {size[1]} px) – nicht vergrößern.")
        if b["hinweise_extra"]:
            hinweise.append(b["hinweise_extra"])
        hinweise.append(HINWEIS_ALLG)

        if not hintergrund_transparent:
            raise RuntimeError(f"Eintrag {eid}: Hintergrund nicht transparent – Texte (modalitaet) anpassen")
        bildtyp = "Vektorgrafik" if meta["bildtyp"] == "Vector" else "digitale Illustration"
        label = f"{meta['titel']} – „{kuerzen(meta['beschreibung_en'])}“ (Darstellung: „{datei['caption']}“"
        if meta["kategorie"]:
            label += f"; Kategorie: {meta['kategorie']}"
        if meta["schlagwoerter"]:
            label += f"; Schlagwörter: {meta['schlagwoerter']}"
        label += ")"

        man.add(
            quelle_key=KEY,
            staging_datei=str(dest),
            fachgebiet=b["fachgebiet"],
            modalitaet=f"Medizinische Illustration ({bildtyp}, als PNG mit transparentem Hintergrund)",
            modalitaet_kurz="Illustration",
            koerperregion=b["koerperregion"],
            befund_kurz=b["befund_kurz"],
            titel=b["titel"],
            diagnose=b["diagnose"],
            beschreibung=b["beschreibung"],
            lernhinweise=b["lernhinweise"],
            patient=PATIENT,
            label_original=label,
            original_id=f"{meta['code']}, Datei {datei['name']} (fileId {fid})",
            original_url=url,
            datensatz_url=f"{BASE}/bioart/{eid}",
            lizenz=LIZENZ,
            lizenz_url=LIZENZ_URL,
            urheber=f"{meta['urheber']} ({meta['sammlung']}, National Institute of Allergy and Infectious Diseases, NIH)",
            namensnennung=f"Illustration from NIAID NIH BioArt Source (bioart.niaid.nih.gov/bioart/{eid}), Public Domain{zusatz}",
            zitation=(f"{meta['sammlung']}. ({meta['eingereicht']}). {meta['titel']}. NIAID NIH BioArt Source. "
                      f"bioart.niaid.nih.gov/bioart/{eid} – Datei „{datei['name']}“ (abgerufen am {ABRUF}). "
                      "Lizenz: Public Domain."),
            bearbeitung=bearbeitung,
            hinweise=" ".join(hinweise),
            geprueft=GEPRUEFT,
        )
        print(f"ok {dest.name:55} {size} -> {'unverändert' if not zusatz else 'verkleinert'} | "
              f"{meta['lizenz']} | {meta['credit'] or '(kein Credit)'} | {meta['urheber']}")
    print(len(man.entries()), "Einträge in", man.path)


if __name__ == "__main__":
    main()
