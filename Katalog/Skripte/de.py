"""Deutsche Übersetzungen für feste Label-Vokabulare der Quellen (Originalbegriff bleibt immer erhalten)."""
DE = {
 # NIH ChestX-ray14 / allgemeine Thorax-Befunde
 'Atelectasis': 'Atelektase (nicht belüfteter, kollabierter Lungenabschnitt)', 'Cardiomegaly': 'Kardiomegalie (vergrößertes Herz)',
 'Effusion': 'Pleuraerguss (Flüssigkeit im Pleuraspalt)', 'Infiltration': 'Infiltrat (Verdichtung im Lungengewebe)',
 'Mass': 'Raumforderung (Herd über 3 cm)', 'Nodule': 'Rundherd (Knoten bis 3 cm)', 'Pneumonia': 'Pneumonie (Lungenentzündung)',
 'Pneumothorax': 'Pneumothorax (Luft im Pleuraspalt)', 'Consolidation': 'Konsolidierung (flächige Verdichtung der Lunge)',
 'Edema': 'Lungenödem (Wasser in der Lunge)', 'Emphysema': 'Emphysem (überblähte Lunge mit zerstörten Lungenbläschen)',
 'Fibrosis': 'Fibrose (Lungenvernarbung)', 'Pleural_Thickening': 'Pleuraverdickung (verdicktes Rippenfell)',
 'Hernia': 'Hernie (Zwerchfellbruch, Hiatushernie)', 'No Finding': 'kein Befund (unauffällig)',
 'NORMAL': 'normal (unauffällig)', 'PNEUMONIA': 'Pneumonie (Lungenentzündung)', 'normal': 'normal (unauffällig)',
 'tuberculosis': 'Tuberkulose', 'Tuberculosis': 'Tuberkulose',
 # Kermany OCT
 'CNV': 'CNV (choroidale Neovaskularisation: neue Gefäße unter der Netzhaut, feuchte Makuladegeneration)',
 'DME': 'DME (diabetisches Makulaödem: Schwellung der Netzhautmitte bei Diabetes)', 'DRUSEN': 'Drusen (Ablagerungen unter der Netzhaut, frühe Makuladegeneration)',
 'bacteria': 'bakterielle Pneumonie', 'virus': 'virale Pneumonie',
}
def de(x):
    return DE.get(x)
DE.update({
 # HyperKvasir (Endoskopie)
 'cecum': 'Zäkum (Blinddarm, Beginn des Dickdarms)', 'ileum': 'Ileum (letzter Dünndarmabschnitt)', 'retroflex-rectum': 'Rektum in Inversion (Mastdarm, Endoskop zurückgebogen)',
 'hemorrhoids': 'Hämorrhoiden', 'polyps': 'Polypen (Schleimhautwucherungen)', 'polyp': 'Polyp (Schleimhautwucherung)',
 'ulcerative-colitis-grade-0-1': 'Colitis ulcerosa Grad 0–1 (chronische Dickdarmentzündung)', 'ulcerative-colitis-grade-1': 'Colitis ulcerosa Grad 1',
 'ulcerative-colitis-grade-1-2': 'Colitis ulcerosa Grad 1–2', 'ulcerative-colitis-grade-2': 'Colitis ulcerosa Grad 2', 'ulcerative-colitis-grade-2-3': 'Colitis ulcerosa Grad 2–3',
 'ulcerative-colitis-grade-3': 'Colitis ulcerosa Grad 3', 'bbps-0-1': 'Darmvorbereitung schlecht (Boston Bowel Preparation Scale 0–1)', 'bbps-2-3': 'Darmvorbereitung gut (Boston Bowel Preparation Scale 2–3)',
 'impacted-stool': 'festsitzender Stuhl', 'dyed-lifted-polyps': 'angefärbter, unterspritzter Polyp (vor Abtragung)', 'dyed-resection-margins': 'angefärbter Abtragungsrand (nach Polypenentfernung)',
 'pylorus': 'Pylorus (Magenpförtner)', 'retroflex-stomach': 'Magen in Inversion (Endoskop zurückgebogen)', 'z-line': 'Z-Linie (Übergang Speiseröhre zu Magen)',
 'barretts': 'Barrett-Ösophagus (Umbau der Speiseröhrenschleimhaut durch Reflux)', 'barretts-short-segment': 'Barrett-Ösophagus, kurzes Segment',
 'esophagitis-a': 'Refluxösophagitis LA-Grad A (leichte Speiseröhrenentzündung)', 'esophagitis-b-d': 'Refluxösophagitis LA-Grad B–D (deutliche Speiseröhrenentzündung)',
 'anatomical-landmarks': 'anatomische Orientierungspunkte', 'pathological-findings': 'krankhafte Befunde', 'quality-of-mucosal-views': 'Sichtqualität der Schleimhaut',
 'therapeutic-interventions': 'therapeutische Eingriffe', 'Lower GI': 'unterer Verdauungstrakt (Dickdarm, Enddarm)', 'Upper GI': 'oberer Verdauungstrakt (Speiseröhre, Magen, Zwölffingerdarm)',
 'anastomosis': 'Anastomose (operative Darmverbindung)', 'stent': 'Stent (Röhrchen zum Offenhalten)', 'diverticula': 'Divertikel (Ausstülpungen der Darmwand)',
 'ulcer': 'Ulkus (Geschwür)', 'angiectasia': 'Angiektasie (erweiterte Gefäße in der Schleimhaut)', 'blood': 'Blut', 'erosion': 'Erosion (oberflächlicher Schleimhautdefekt)',
})
# PTB-XL SCP-Codes (EKG-Aussagen) – deutsch
SCP_DE = {'NDT': 'unspezifische T-Wellen-Veränderungen (nicht diagnostisch)', 'NST_': 'unspezifische ST-Veränderungen', 'DIG': 'Digitalis-Wirkung im EKG',
 'LNGQT': 'verlängerte QT-Zeit', 'NORM': 'normales EKG', 'IMI': 'Hinterwandinfarkt (inferiorer Herzinfarkt)', 'ASMI': 'anteroseptaler Herzinfarkt (Vorderwand/Septum)',
 'LVH': 'linksventrikuläre Hypertrophie (verdickte linke Herzkammer)', 'LAFB': 'linksanteriorer Hemiblock', 'ISC_': 'unspezifische Ischämiezeichen (Minderdurchblutung)',
 'IRBBB': 'inkompletter Rechtsschenkelblock', '1AVB': 'AV-Block 1. Grades', 'IVCD': 'unspezifische intraventrikuläre Leitungsstörung',
 'ISCAL': 'Ischämie in anterolateralen Ableitungen', 'CRBBB': 'kompletter Rechtsschenkelblock', 'CLBBB': 'kompletter Linksschenkelblock',
 'ILMI': 'inferolateraler Herzinfarkt', 'LAO/LAE': 'Belastung/Vergrößerung des linken Vorhofs', 'AMI': 'Vorderwandinfarkt', 'ALMI': 'anterolateraler Herzinfarkt',
 'ISCIN': 'Ischämie in inferioren Ableitungen', 'INJAS': 'subendokardiale Schädigung anteroseptal', 'LMI': 'Seitenwandinfarkt (lateral)',
 'ISCIL': 'Ischämie in inferolateralen Ableitungen', 'LPFB': 'linksposteriorer Hemiblock', 'ISCAS': 'Ischämie in anteroseptalen Ableitungen',
 'INJAL': 'subendokardiale Schädigung anterolateral', 'ISCLA': 'Ischämie in lateralen Ableitungen', 'RVH': 'rechtsventrikuläre Hypertrophie (verdickte rechte Herzkammer)',
 'ANEUR': 'ST-T-Veränderungen passend zu Herzwandaneurysma', 'RAO/RAE': 'Belastung/Vergrößerung des rechten Vorhofs', 'EL': 'Elektrolytstörung oder Medikamentenwirkung',
 'WPW': 'Wolff-Parkinson-White-Syndrom (zusätzliche Leitungsbahn)', 'ILBBB': 'inkompletter Linksschenkelblock', 'IPLMI': 'inferoposterolateraler Herzinfarkt',
 'ISCAN': 'Ischämie in anterioren Ableitungen', 'IPMI': 'inferoposteriorer Herzinfarkt', 'SEHYP': 'Septumhypertrophie (verdickte Herzscheidewand)',
 'INJIN': 'subendokardiale Schädigung inferior', 'INJLA': 'subendokardiale Schädigung lateral', 'PMI': 'Hinterwandinfarkt (posterior)', '3AVB': 'AV-Block 3. Grades (totaler AV-Block)',
 'INJIL': 'subendokardiale Schädigung inferolateral', '2AVB': 'AV-Block 2. Grades', 'ABQRS': 'auffälliger QRS-Komplex', 'PVC': 'ventrikuläre Extrasystole (Extraschlag aus der Kammer)',
 'STD_': 'unspezifische ST-Senkung', 'VCLVH': 'Spannungskriterien für linksventrikuläre Hypertrophie', 'QWAVE': 'Q-Zacken vorhanden', 'LOWT': 'flache T-Wellen',
 'NT_': 'unspezifische T-Wellen-Veränderungen', 'PAC': 'supraventrikuläre Extrasystole (Extraschlag aus dem Vorhof)', 'LPR': 'verlängerte PQ-Zeit (PR-Intervall)',
 'INVT': 'negative T-Wellen', 'LVOLT': 'Niedervoltage (kleine QRS-Ausschläge)', 'HVOLT': 'hohe QRS-Spannung', 'TAB_': 'T-Wellen-Auffälligkeit', 'STE_': 'unspezifische ST-Hebung',
 'PRC(S)': 'Extrasystole(n)', 'SR': 'Sinusrhythmus (normaler Grundrhythmus)', 'AFIB': 'Vorhofflimmern', 'STACH': 'Sinustachykardie (zu schneller Sinusrhythmus)',
 'SARRH': 'Sinusarrhythmie', 'SBRAD': 'Sinusbradykardie (zu langsamer Sinusrhythmus)', 'PACE': 'Herzschrittmacher (normal arbeitend)',
 'SVARR': 'supraventrikuläre Arrhythmie', 'BIGU': 'Bigeminus (jeder 2. Schlag ein Extraschlag)', 'AFLT': 'Vorhofflattern', 'SVTAC': 'supraventrikuläre Tachykardie',
 'PSVT': 'paroxysmale supraventrikuläre Tachykardie (anfallsartig)', 'TRIGU': 'Trigeminus (jeder 3. Schlag ein Extraschlag)'}
SUPER_DE = {'NORM': 'normales EKG', 'MI': 'Myokardinfarkt (Herzinfarkt)', 'STTC': 'ST-/T-Veränderungen', 'CD': 'Erregungsleitungsstörung', 'HYP': 'Hypertrophie (Wandverdickung)'}
DE.update({  # Dermatologie (SCIN, ISIC u. a.)
 'Eczema': 'Ekzem', 'Allergic Contact Dermatitis': 'allergisches Kontaktekzem', 'Urticaria': 'Urtikaria (Nesselsucht)', 'Insect Bite': 'Insektenstich',
 'Folliculitis': 'Follikulitis (Haarbalgentzündung)', 'Psoriasis': 'Psoriasis (Schuppenflechte)', 'Tinea': 'Tinea (Hautpilz)', 'Impetigo': 'Impetigo contagiosa (Borkenflechte)',
 'Herpes Zoster': 'Herpes Zoster (Gürtelrose)', 'Pigmented purpuric eruption': 'pigmentierte purpurische Dermatose', 'Acne': 'Akne', 'Drug Rash': 'Arzneimittelexanthem (Ausschlag durch Medikament)',
 'Herpes Simplex': 'Herpes simplex (Bläschen durch Herpesvirus)', 'Acute dermatitis, NOS': 'akute Dermatitis (Hautentzündung), nicht näher bezeichnet', 'Pityriasis rosea': 'Pityriasis rosea (Röschenflechte)',
 'Irritant Contact Dermatitis': 'toxisch-irritatives Kontaktekzem', 'Tinea Versicolor': 'Pityriasis versicolor (Kleienpilzflechte)', 'CD - Contact dermatitis': 'Kontaktdermatitis',
 'Keratosis pilaris': 'Keratosis pilaris (Reibeisenhaut)', 'Lichen Simplex Chronicus': 'Lichen simplex chronicus (verdickte Haut durch Kratzen)', 'Rosacea': 'Rosazea',
 'Viral Exanthem': 'virales Exanthem (Virusausschlag)', 'Lichen planus/lichenoid eruption': 'Lichen ruber planus (Knötchenflechte) / lichenoider Ausschlag',
 'O/E - ecchymoses present': 'Ekchymosen (flächige Hautblutungen)', 'Granuloma annulare': 'Granuloma anulare (ringförmige Knötchen)',
 'Leukocytoclastic Vasculitis': 'leukozytoklastische Vaskulitis (Entzündung kleiner Hautgefäße)', 'Hypersensitivity': 'Überempfindlichkeitsreaktion',
 'Photodermatitis': 'Photodermatitis (lichtbedingte Hautentzündung)', 'Abrasion, scrape, or scab': 'Schürfwunde oder Kruste', 'Prurigo nodularis': 'Prurigo nodularis (stark juckende Knoten)',
 'Purpura': 'Purpura (punktförmige Hautblutungen)', 'Stasis Dermatitis': 'Stauungsdermatitis (bei Venenschwäche)', 'Scabies': 'Skabies (Krätze)', 'Verruca vulgaris': 'Verruca vulgaris (gewöhnliche Warze)',
 'Acute and chronic dermatitis': 'akute und chronische Dermatitis', 'Intertrigo': 'Intertrigo (Entzündung in Hautfalten)', 'Molluscum Contagiosum': 'Molluscum contagiosum (Dellwarzen)',
 'Scar Condition': 'Narbe', 'Chronic dermatitis, NOS': 'chronische Dermatitis, nicht näher bezeichnet', 'Abscess': 'Abszess (Eiteransammlung)', 'Cellulitis': 'Phlegmone/Erysipel (bakterielle Hautinfektion)',
 'Miliaria': 'Miliaria (Hitzepickel)', 'Perioral Dermatitis': 'periorale Dermatitis', 'Seborrheic Dermatitis': 'seborrhoisches Ekzem', 'Actinic Keratosis': 'aktinische Keratose (Lichtschaden, Krebsvorstufe)',
 'Inflicted skin lesions': 'selbst zugefügte Hautveränderungen', 'Cutaneous lupus': 'kutaner Lupus erythematodes', 'Xerosis': 'Xerosis (trockene Haut)', 'Lichen nitidus': 'Lichen nitidus',
 'Hemangioma': 'Hämangiom (Blutschwamm)', 'SCC/SCCIS': 'Plattenepithelkarzinom (auch in situ)', 'Melanoma': 'Melanom (schwarzer Hautkrebs)', 'Basal Cell Carcinoma': 'Basalzellkarzinom (weißer Hautkrebs)',
})
DE.update({  # ISIC
 'Nevus': 'Nävus (Muttermal)', 'Basal cell carcinoma': 'Basalzellkarzinom (weißer Hautkrebs)', 'Seborrheic keratosis': 'seborrhoische Keratose (Alterswarze)',
 'Solar or actinic keratosis': 'aktinische Keratose (Lichtschaden, Krebsvorstufe)', 'Melanoma in situ': 'Melanom in situ (frühes, nicht eingedrungenes Melanom)', 'Melanoma, NOS': 'Melanom (schwarzer Hautkrebs), nicht näher bezeichnet',
 'Melanoma Invasive': 'invasives Melanom', 'Squamous cell carcinoma, NOS': 'Plattenepithelkarzinom der Haut', 'Solar lentigo': 'Lentigo solaris (Altersfleck)',
 'Lichen planus like keratosis': 'Lichen-planus-artige Keratose', 'Dermatofibroma': 'Dermatofibrom (gutartiger Bindegewebsknoten)', 'Fibroepithelial polyp': 'fibroepithelialer Polyp (Stielwarze)',
 'Squamous cell carcinoma in situ': 'Plattenepithelkarzinom in situ (Morbus Bowen)', 'Atypical melanocytic neoplasm': 'atypische melanozytäre Neubildung', 'Lentigo NOS': 'Lentigo (Linsenfleck)',
 'Atypical intraepithelial melanocytic proliferation': 'atypische intraepitheliale melanozytäre Proliferation', 'Verruca': 'Verruca (Warze)', 'Lentigo simplex': 'Lentigo simplex (Linsenfleck)',
 'Angiokeratoma': 'Angiokeratom', 'Squamous cell carcinoma, Invasive': 'invasives Plattenepithelkarzinom', 'Lymphangioma': 'Lymphangiom', 'Melanoma metastasis': 'Melanom-Metastase', 'Scar': 'Narbe',
 'Neurofibroma': 'Neurofibrom', 'Kaposi sarcoma': 'Kaposi-Sarkom', 'Vascular spider': 'Spider-Nävus (Gefäßspinne)', 'Pyogenic granuloma': 'pyogenes Granulom (Gefäßknoten)',
 'Benign': 'gutartig', 'Malignant': 'bösartig', 'Indeterminate': 'unklar (weder sicher gut- noch bösartig)',
})
