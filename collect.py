#!/usr/bin/env python3
"""
Collecte hebdomadaire des offres de stage pour les L2 IMSAT (université de Bordeaux).

Critères : Bac+1 à Bac+3, durée compatible avec 8 semaines à 4 mois,
stage faisable entre début mai et fin août, domaine aéronautique / spatial / défense.

Sources : Thales, Airbus et Daher (API Workday), Safran, Dassault Aviation, Sabena technics,
Liebherr-Aerospace, Latécoère et CEA (sites carrières), ArianeGroup (page JobTeaser).

Résultat : site/offres.json, lu par site/index.html.
Les corrections manuelles (offres à ajouter ou à exclure) se font dans manual.json.
"""
import json
import re
import sys
import time
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, quote

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site" / "offres.json"
MANUAL = ROOT / "manual.json"

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Upgrade-Insecure-Requests": "1",
})
PAUSE = 1.5      # secondes entre deux requêtes, pour ménager les sites
RETRIES = 4      # nouvelles tentatives en cas de refus temporaire (429, 503…)
ERRORS = []


# --------------------------------------------------------------------------- outils texte

def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).lower().strip()


def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def html_text(html):
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    main = soup.find("main") or soup.body or soup
    return clean(main.get_text(" "))


def _request(method, url, **kw):
    """Requête polie : pause entre les appels, et nouvel essai plus tard si le site dit « trop de requêtes »."""
    wait = 15
    for attempt in range(RETRIES + 1):
        time.sleep(PAUSE)
        r = S.request(method, url, timeout=40, **kw)
        if r.status_code in (429, 503, 502) and attempt < RETRIES:
            ra = r.headers.get("Retry-After", "")
            time.sleep(min(int(ra), 120) if ra.isdigit() else wait)
            wait *= 2
            continue
        r.raise_for_status()
        return r


def get(url, **kw):
    return _request("GET", url, **kw)


def post(url, payload, headers=None):
    h = {"Accept": "application/json", "Content-Type": "application/json"}
    h.update(headers or {})
    return _request("POST", url, json=payload, headers=h).json()


def warm_up(url):
    """Visite la page d'accueil du site comme un navigateur (récupère les cookies)."""
    try:
        get(url)
    except Exception as e:
        ERRORS.append(f"accueil {url}: {e}")


# --------------------------------------------------------------------------- critères

MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
        "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
WEEKS_PER_MONTH = 4.33
MIN_W, MAX_W = 8, 17.5  # 8 semaines à 4 mois


def durations(text):
    """Renvoie une liste de (min_semaines, max_semaines) trouvées dans le texte."""
    t = norm(text)
    out = []
    num = r"(\d+(?:[.,]5)?|un|une|deux|trois|quatre|cinq|six)"
    words = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6}

    def n(x):
        return float(words.get(x, str(x).replace(",", ".")))

    for m in re.finditer(num + r"\s*(?:a|-|ou|/)\s*" + num + r"\s*(mois|semaines?)", t):
        a, b, u = n(m.group(1)), n(m.group(2)), m.group(3)
        k = WEEKS_PER_MONTH if u == "mois" else 1
        out.append((a * k, b * k))
    t2 = re.sub(num + r"\s*(?:a|-|ou|/)\s*" + num + r"\s*(mois|semaines?)", " ", t)
    for m in re.finditer(r"(?:minimum|minimale|au moins)\s*(?:de\s*)?" + num + r"\s*(mois|semaines?)|" + num + r"\s*(mois|semaines?)\s*(?:minimum|au minimum)", t2):
        a = n(m.group(1) or m.group(3))
        u = m.group(2) or m.group(4)
        k = WEEKS_PER_MONTH if u == "mois" else 1
        out.append((a * k, 99))
    t3 = re.sub(r"(?:minimum|minimale|au moins)\s*(?:de\s*)?" + num + r"\s*(mois|semaines?)", " ", t2)
    for m in re.finditer(r"(?:duree|stage|mission|periode)[^.]{0,40}?\b" + num + r"\s*(mois|semaines?)", t3):
        a = n(m.group(1))
        k = WEEKS_PER_MONTH if m.group(2) == "mois" else 1
        out.append((a * k, a * k))
    return out


def duration_ok(ranges):
    """Vrai si une des durées permet un stage de 8 semaines à 4 mois."""
    return any(lo <= MAX_W and hi >= MIN_W for lo, hi in ranges)


def duration_label(ranges):
    lo, hi = ranges[0]
    if hi >= 99:
        return f"{round(lo)} semaines minimum"

    def f(w):
        m = w / WEEKS_PER_MONTH
        return f"{round(m)} mois" if abs(m - round(m)) < 0.15 and m >= 1.8 else f"{round(w)} semaines"
    return f(lo) if abs(lo - hi) < 0.5 else f"{f(lo).split()[0]} à {f(hi)}"


BAD_LEVEL = r"bac\.? ?\+ ?5|bac\.? ?\+ ?4|master ?2|\bm2\b|fin d.?etudes|derniere annee d.?ecole d.?ingenieur|5e(?:me)? annee|ingenieur 3|stage de fin d.?etude|pfe"
GOOD_LEVEL = r"bac\.? ?\+ ?[123]\b|bac\.? ?\+ ?2 ?/ ?\+ ?3|\bbts\d?\b|\bbut\b|\bdut\d?\b|licence|iut|1(?:ere|re|er) annee (?:de |d.)?(?:cycle )?(?:d.)?(?:ecole )?(?:d.)?ingenieur|stage ouvrier|bts2/dut2"


def level_ok(text, field=""):
    f, t = norm(field), norm(text)
    if f:
        if re.search(r"bac ?\+ ?5|master|magister", f) and not re.search(GOOD_LEVEL, t):
            return False
        if re.search(r"bac ?\+ ?[123]|bac ou equivalent|bachelor", f) and not re.search(BAD_LEVEL, t):
            return True
    good, bad = re.search(GOOD_LEVEL, t), re.search(BAD_LEVEL, t)
    if good:
        return True
    return False if bad else None  # None = niveau non précisé


def level_label(text, field=""):
    t = norm(text)
    found = []
    for pat, lab in [(r"bac\.? ?\+ ?2|bts|dut|but\b", "Bac+2"), (r"bac\.? ?\+ ?3|/ ?\+ ?3|licence|1(?:ere|re) annee", "Bac+3"), (r"bac\.? ?\+ ?1", "Bac+1")]:
        if re.search(pat, t) and lab not in found:
            found.append(lab)
    if not found and field:
        return clean(field)
    return " / ".join(sorted(found)) or "Non précisé"


def start_info(text):
    """Renvoie (libellé, statut) pour la date de début. statut : ok | verifier | ko."""
    t = norm(text)
    m = re.search(r"(debutera|debut(?: du stage)?|demarrage|date de debut|periode de demarrage souhaitee|a partir d[eu'])[^.]{0,60}?\b(" + "|".join(MOIS) + r")\b(?:\s*(20\d\d))?", t)
    if not m:
        if re.search(r"date de debut\s*:?\s*des que possible|asap", t) and not re.search(r"flexib|ajust", t):
            return "Dès que possible", "verifier"
        return "Non précisé", "ok"
    mois = MOIS[m.group(2)]
    lab = m.group(2).capitalize() + (" " + m.group(3) if m.group(3) else "")
    apartir = "a partir" in m.group(0)
    flexible = bool(re.search(r"flexib|ajust|indicati|sujette", t)) or apartir
    if 5 <= mois <= 6:
        return lab, "ok"
    if apartir and mois <= 6:
        return "À partir de " + lab.lower(), "ok"
    if flexible and mois <= 4:
        return lab + " (ajustable)", "verifier"
    if mois in (7, 8):
        return lab, "ok"
    return lab, "ko"


EXCLUDE_DOMAIN = r"communication|ressources humaines|\brh\b|recrut|juriste|droit|fiscal|compta|financ|achat|acheteu|marketing|commercial|controle de gestion|paie|paye|graphi|community|developpeu\w* web|fullstack|full stack|ux|ui designer|evenement|sharepoint|credit|tresor|audit interne|assistant\(?e?\)? administrati|juridique|logistique|supply chain|pricing|business analyst"
EXCLUDE_CONTRACT = r"alternance|apprenti|\bcdi\b|\bcdd\b|interim|vie\b"


def domain_ok(title):
    t = norm(title)
    return not re.search(EXCLUDE_DOMAIN, t) and not re.search(EXCLUDE_CONTRACT, t)


SPEC_RULES = [
    ("Avionique", r"avioni|electroni|radio|\brf\b|hyperfreq|cablage|calculateur|banc[s]? de test|essais? sol|capteur|batterie|electri"),
    ("Systèmes embarqués", r"embarqu|logiciel embarque|fpga|microcontr|arduino|informatique industrielle|geii|systemes? embarq|automatis"),
    ("Structure composite", r"composite|resine|stratifi|drap|ceramique"),
    ("Structure", r"structure|mecani|usinage|catia|cao|projeteur|outillage|chaudronn|ajust|assemblage|jauge|bureau d.?etudes|metrologie|controle non destructif|\bcnd\b|materiau"),
]


def specs_for(text):
    t = norm(text)
    s = [name for name, pat in SPEC_RULES if re.search(pat, t)]
    return s or ["Transverse"]


# --------------------------------------------------------------------------- géographie

REGIONS = {
    "Auvergne-Rhône-Alpes": "01 03 07 15 26 38 42 43 63 69 73 74",
    "Bourgogne-Franche-Comté": "21 25 39 58 70 71 89 90",
    "Bretagne": "22 29 35 56",
    "Centre-Val de Loire": "18 28 36 37 41 45",
    "Corse": "2A 2B",
    "Grand Est": "08 10 51 52 54 55 57 67 68 88",
    "Hauts-de-France": "02 59 60 62 80",
    "Île-de-France": "75 77 78 91 92 93 94 95",
    "Normandie": "14 27 50 61 76",
    "Nouvelle-Aquitaine": "16 17 19 23 24 33 40 47 64 79 86 87",
    "Occitanie": "09 11 12 30 31 32 34 46 48 65 66 81 82",
    "Pays de la Loire": "44 49 53 72 85",
    "Provence-Alpes-Côte d'Azur": "04 05 06 13 83 84",
}
DEPT2REG = {d: r for r, ds in REGIONS.items() for d in ds.split()}
REG_ALIASES = {norm(r): r for r in REGIONS} | {
    "nouvelle aquitaine": "Nouvelle-Aquitaine", "aquitaine": "Nouvelle-Aquitaine",
    "ile de france": "Île-de-France", "paca": "Provence-Alpes-Côte d'Azur",
    "provence alpes cote d'azur": "Provence-Alpes-Côte d'Azur", "centre val de loire": "Centre-Val de Loire",
    "auvergne rhone alpes": "Auvergne-Rhône-Alpes", "hauts de france": "Hauts-de-France",
    "pays de la loire": "Pays de la Loire", "grand est": "Grand Est", "bourgogne franche comte": "Bourgogne-Franche-Comté",
}
# Sites connus (ville -> département) pour les lieux donnés sans région (Workday)
CITY_DEPT = {
    "le bourget du lac": "73", "bourget-du-lac": "73", "cugnaux": "31", "aucamville": "31", "montauban": "82",
    "campsas": "82", "dinard": "35", "orly": "94", "nimes": "30", "perpignan": "66", "toussus": "78", "evreux": "27",
    "le barp": "33", "cesta": "33", "gramat": "46", "chusclan": "30", "marcoule": "30", "bagnols": "30", "grenoble": "38",
    "saclay": "91", "gif-sur-yvette": "91", "bruyeres": "91", "arpajon": "91", "fontenay-aux-roses": "92",
    "cadarache": "13", "saint-paul-lez-durance": "13", "monts": "37", "le ripault": "37", "is-sur-tille": "21",
    "valduc": "21", "figeac": "46", "gimont": "32", "liposthey": "40", "montredon": "31", "autreche": "37",
    "saint aignan de grandlieu": "44", "saint-aignan": "44",
    "toulouse": "31", "blagnac": "31", "colomiers": "31", "saint-martin": "31", "marseille": "13", "marignane": "13",
    "istres": "13", "aix-en-provence": "13", "nantes": "44", "saint nazaire": "44", "saint-nazaire": "44",
    "montoir": "44", "rochefort": "17", "meaulte": "80", "maulte": "80", "paris": "75", "elancourt": "78",
    "velizy": "78", "bordeaux": "33", "merignac": "33", "le haillan": "33", "haillan": "33", "saint-medard": "33",
    "issac": "33", "pessac": "33", "cholet": "49", "vendome": "41", "chatellerault": "86", "poitiers": "86",
    "saint-benoit": "86", "la ferte-saint-aubin": "45", "la fert": "45", "valence": "26", "sophia": "06",
    "valbonne": "06", "cannes": "06", "rouen": "76", "moirans": "38", "saint-etienne": "42", "saint-tienne": "42",
    "limours": "91", "brest": "29", "toulon": "83", "massy": "91", "cergy": "95", "osny": "95", "tarbes": "65",
    "bordes": "64", "tarnos": "40", "oloron": "64", "bidos": "64", "niort": "79", "chauray": "79", "sassenage": "38",
    "seclin": "59", "argonay": "74", "saint-cloud": "92", "les mureaux": "78", "vernon": "27", "le bourget": "93",
    "getafe": None, "donauworth": None, "hamburg": None,
}
BM = ["bordeaux", "merignac", "haillan", "saint-medard", "saint medard", "issac", "pessac", "talence", "begles",
      "bruges", "eysines", "blanquefort", "villenave", "le bouscat", "lormont", "cenon", "floirac", "gradignan",
      "artigues", "bouliac", "ambares", "saint-aubin-de-medoc", "martignas", "parempuyre", "carbon-blanc", "bassens"]


def place(city_text, region_text="", dept=""):
    city = clean(re.sub(r"\barea\b", "", city_text, flags=re.I))
    reg = REG_ALIASES.get(norm(region_text).replace("-", " ")) if region_text else None
    nc = norm(city)
    if not dept:
        m = (re.search(r"\b(\d{2})\d{3}\b", city_text) or re.search(r"\b(\d{2}) - ", city_text)
             or re.search(r"\((\d{2})\)", city_text))
        if m:
            dept = m.group(1)
    if not dept:
        for k, d in CITY_DEPT.items():
            if k in nc or k.replace("-", " ") in nc:
                if d is None:
                    return None
                dept = d
                break
    if dept and not reg:
        reg = DEPT2REG.get(dept)
    city = re.sub(r"\b\d{5}\b|^\d{2} - |\(\d{2}\)", "", city).strip(" ,-()")
    label = city + (f" ({dept})" if dept and f"({dept})" not in city else "")
    return {"ville": label or "France", "region": reg or "Autre / à préciser",
            "bm": any(b in nc for b in BM)}


# --------------------------------------------------------------------------- construction d'une offre

def build(source, entreprise, titre, url, lieu, text, publie="", level_field=""):
    """Applique les critères ; renvoie (offre, raison_du_rejet)."""
    if not domain_ok(titre):
        return None, "domaine/contrat"
    if not re.search(r"stag", norm(titre + " " + text[:600])):
        return None, "pas un stage"
    if re.search(EXCLUDE_CONTRACT, norm(text[:400])) and not re.search(r"stage", norm(titre)):
        return None, "contrat"
    lv = level_ok(text, level_field)
    if lv is False:
        return None, "niveau"
    rng = durations(text)
    if not rng:
        return None, "durée inconnue"
    good = [r for r in rng if r[0] <= MAX_W and r[1] >= MIN_W]
    if not good:
        return None, "durée"
    deb, st = start_info(text)
    if st == "ko":
        return None, "période"
    if lieu is None:
        return None, "hors France"
    notes = []
    if good[0][0] < MIN_W:
        notes.append("Demandez une durée d'au moins 8 semaines.")
    if good[0][1] > MAX_W and good[0][1] < 99:
        notes.append("Demandez une durée de 4 mois au plus.")
    if st == "verifier":
        notes.append("Début prévu avant mai : vérifiez si mai–août est possible.")
    if lv is None:
        notes.append("Niveau non précisé dans l'annonce.")
    offre = {
        "id": source + "-" + re.sub(r"[^a-z0-9]+", "-", norm(url))[-60:].strip("-"),
        "titre": clean(re.sub(r"\s*[-–]?\s*\(?[FH]/[FH]\)?\s*$", "", titre)),
        "entreprise": entreprise, **lieu,
        "duree": duration_label(good), "debut": deb,
        "niveau": level_label(text, level_field),
        "specs": specs_for(titre) if specs_for(titre) != ["Transverse"] else specs_for(text[:3000]),
        "resume": "", "url": url, "publie": publie, "source": source,
        "statut": "verifier" if (st == "verifier" or lv is None) else "ok",
        "note": " ".join(notes),
    }
    return offre, None


# --------------------------------------------------------------------------- sources

def workday(source, entreprise, host, tenant, site, queries, public_prefix, facets=None):
    api = f"https://{host}/wday/cxs/{tenant}/{site}"
    warm_up(public_prefix)
    wh = {"Origin": f"https://{host}", "Referer": public_prefix}
    seen, out, rej = set(), [], {}
    for q in queries:
        for off in range(0, 200, 20):
            try:
                js = post(api + "/jobs", {"appliedFacets": facets or {}, "limit": 20, "offset": off, "searchText": q}, headers=wh)
            except Exception as e:
                ERRORS.append(f"{source} liste '{q}': {e}")
                break
            posts = js.get("jobPostings") or []
            for p in posts:
                path = p.get("externalPath")
                title = p.get("title", "")
                if not path or path in seen or not re.search(r"stag|snr", title, re.I):
                    continue
                seen.add(path)
                # On n'ouvre pas les annonces dont le titre vise clairement un Bac+5 ou un métier écarté
                if re.search(r"ing[ée]nieu|engineer|\bpfe\b|fin d.?[ée]tudes|master", title, re.I) or not domain_ok(title):
                    rej["titre écarté"] = rej.get("titre écarté", 0) + 1
                    continue
                try:
                    info = get(api + path, headers={"Accept": "application/json", **wh}).json()["jobPostingInfo"]
                except Exception as e:
                    ERRORS.append(f"{source} détail {path}: {e}")
                    continue
                if info.get("country", {}).get("descriptor", "France") not in ("France", "FR"):
                    continue
                text = html_text(info.get("jobDescription", ""))
                lieu = place(info.get("location", "") or p.get("locationsText", ""))
                ent = entreprise
                m = re.search(r"(Airbus Atlantic|Airbus Helicopters|Airbus Operations|Airbus Defence and Space|ATR)", text)
                if m and entreprise == "Airbus":
                    ent = m.group(1)
                o, why = build(source, ent, info.get("title", ""), public_prefix + path, lieu, text,
                               publie=fr_date(info.get("startDate", "")))
                if o:
                    out.append(o)
                else:
                    rej[why] = rej.get(why, 0) + 1
            if len(posts) < 20:
                break
    return out, rej, len(seen)


def fr_date(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else ""


def safran():
    base = "https://www.safran-group.com"
    warm_up(base + "/fr")
    queries = ["stage bac+2", "stage technicien", "stage BUT", "stage BTS", "stage 2 mois", "stage 3 mois",
               "stage ouvrier", "stage bac+3", "stage IUT", "stage licence"]
    urls = []
    for q in queries:
        for page in range(1, 6):
            try:
                html = get(f"{base}/fr/offres?search={quote(q)}&page={page}").text
            except Exception as e:
                ERRORS.append(f"safran liste '{q}' p{page}: {e}")
                break
            soup = BeautifulSoup(html, "html.parser")
            links = [urljoin(base, a["href"]) for a in soup.select('a[href*="/fr/offres/france/"]')]
            links = [u for u in links if re.search(r"-\d{5,}$", u)]
            if not links:
                break
            urls += [u for u in links if u not in urls]
    out, rej = [], {}
    for u in urls:
        try:
            html = get(u).text
        except Exception as e:
            ERRORS.append(f"safran détail {u}: {e}")
            continue
        soup = BeautifulSoup(html, "html.parser")
        title = clean((soup.find("h1") or soup.title).get_text())
        text = html_text(html)
        if not re.search(r"Type de contrat\s*:\s*Stage", text):
            continue
        dip = (re.search(r"Diplôme requis\s*:\s*(.+?)\s*Expérience", text) or [None, ""])[1]
        soc = (re.search(r"Société\s*:\s*(.+?)\s*Domaine", text) or [None, "Safran"])[1]
        loc = re.search(r"Emplacement\s*:\s*(.+?)\s*,\s*(.+?)\s*,\s*France", text)
        lieu = place(loc.group(1), loc.group(2)) if loc else place("France")
        pub = (re.search(r"Publié\s*(\d{2})\.(\d{2})\.(\d{4})", text))
        o, why = build("safran", clean(soc) or "Safran", title, u, lieu, text,
                       publie=f"{pub.group(1)}/{pub.group(2)}/{pub.group(3)}" if pub else "", level_field=dip)
        if o:
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, len(urls)


def dassault():
    base = "https://dassault-aviation-cand.talent-soft.com"
    urls = []
    for page in range(1, 5):
        try:
            html = get(f"{base}/offre-de-emploi/liste-offres.aspx?lcid=1036&facet_JobDescription_Contract=4161&page={page}").text
        except Exception as e:
            ERRORS.append(f"dassault liste p{page}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        links = [urljoin(base, a["href"]) for a in soup.select('a[href*="/offre-de-emploi/emploi-"]')]
        new = [u for u in links if u not in urls]
        if not new:
            break
        urls += new
    out, rej = [], {}
    for u in urls:
        try:
            html = get(u).text
        except Exception as e:
            ERRORS.append(f"dassault détail {u}: {e}")
            continue
        soup = BeautifulSoup(html, "html.parser")
        title = clean((soup.find("h1") or soup.title).get_text()).replace("Dassault Aviation - ", "")
        raw = soup.get_text("\n")
        raw = re.sub(r"[ \t\xa0]+", " ", raw)
        # La barre de recherche reprend les mêmes libellés (« Type de contrat », « Localisation ») :
        # on ne lit que le corps de l'offre.
        k = raw.find("Informations générales")
        raw = raw[k:] if k >= 0 else raw

        def field(name):
            m = re.search(name + r"\s*\n+\s*(.+)", raw)
            return clean(m.group(1)) if m else ""
        if "stage" not in norm(field("Type de contrat")):
            continue
        lvl = field("Niveau du stage")
        if re.search(r"m2|inge3|cap|bac\s*$", norm(lvl)) and not re.search(r"bts|dut|licence|inge1", norm(lvl)):
            rej["niveau"] = rej.get("niveau", 0) + 1
            continue
        text = clean(raw)
        loc = field("Localisation")  # ex. "France, Nouvelle Aquitaine, 33 - Mérignac"
        parts = [clean(p) for p in loc.split(",")]
        lieu = place(parts[-1] if parts else loc, parts[1] if len(parts) > 2 else "")
        dur = field("Durée du stage")
        o, why = build("dassault", "Dassault Aviation", title, u, lieu,
                       f"Durée du stage : {dur}. Niveau : {lvl}. " + text, level_field="BAC+2" if "bts" in norm(lvl) else lvl)
        if o:
            o["niveau"] = f"Stage {lvl}" if lvl else o["niveau"]
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, len(urls)


def arianegroup():
    base = "https://www.jobteaser.com"
    warm_up(base + "/fr")
    urls = []
    for page in range(1, 10):
        try:
            html = get(f"{base}/fr/companies/ariane-group/job-offers?page={page}").text
        except Exception as e:
            ERRORS.append(f"arianegroup liste p{page}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        links = [urljoin(base, a["href"]) for a in soup.select('a[href*="/job-offers/"]') if "arianegroup-stage" in a["href"]]
        new = [u for u in dict.fromkeys(links) if u not in urls]
        if not new:
            break
        urls += new
    out, rej = [], {}
    for u in urls:
        try:
            html = get(u).text
        except Exception as e:
            ERRORS.append(f"arianegroup détail {u}: {e}")
            continue
        soup = BeautifulSoup(html, "html.parser")
        title = clean((soup.find("h1") or soup.title).get_text())
        text = html_text(html)
        # La mention « Stage 6 mois » en tête de page est générique : on ne garde que la durée souhaitée.
        dur = re.search(r"Durée (?:du |de )?stage souhaitée\s*:?\s*([^.]{1,40}?mois|[^.]{1,40}?semaines)", text)
        if not dur:
            rej["durée inconnue"] = rej.get("durée inconnue", 0) + 1
            continue
        per = re.search(r"Période de démarrage souhaitée\s*:?\s*([^.]{1,40}?)(?:Quelques|Poste|$)", text)
        loc = re.search(r"Lieu\s*(.+?)\s*\(France\)", text)
        lieu = place(loc.group(1) if loc else "France")
        pub = re.search(r"Publiée le (\d{1,2}) (\w+) (\d{4})", text)
        pubs = ""
        if pub and norm(pub.group(2)) in MOIS:
            pubs = f"{int(pub.group(1)):02d}/{MOIS[norm(pub.group(2))]:02d}/{pub.group(3)}"
        body = f"Durée du stage : {dur.group(1)}. " + (f"Période de démarrage souhaitée : {per.group(1)}. " if per else "") + text
        body = re.sub(r"Contrat\s*Stage \d+ mois", "", body)
        o, why = build("arianegroup", "ArianeGroup", title, u, lieu, body, publie=pubs)
        if o:
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, len(urls)


MOIS_NUM = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def sabena():
    """Sabena technics : la liste complète des offres est incluse dans la page /fr/jobs (données Next.js)."""
    base = "https://www.sabenatechnics.com"
    html = get(base + "/fr/jobs").text
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    data = "".join(json.loads('"' + c + '"') for c in chunks)
    out, rej, seen = [], {}, set()
    for m in re.finditer(r'"activite":"STAGE', data):
        start = data.rfind('{"id"', 0, m.start())
        seg = data[start:m.start() + 600]

        def g(name):
            mm = re.search(r'"' + name + r'":"((?:[^"\\]|\\.)*)"', seg)
            return html_text(json.loads('"' + mm.group(1) + '"')) if mm else ""
        jid = g("id")
        if not jid or jid in seen:
            continue
        seen.add(jid)
        title = g("nomposte")
        if re.search(r"ing[ée]nieu|engineer", title, re.I):
            rej["titre écarté"] = rej.get("titre écarté", 0) + 1
            continue
        text = "Stage. " + g("memo2") + " " + g("memo3")
        text = re.sub(r"P[ée]riode\s*:\s*", "Début : ", text)
        lieu = place(g("liste1"), g("region"))
        o, why = build("sabena", "Sabena technics", title, f"{base}/fr/jobs/{jid}", lieu, text)
        if o:
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, len(seen)


def liebherr():
    """Liebherr-Aerospace (Toulouse, Montauban, Cugnaux…) : liste France du site Liebherr, pages HTML."""
    base = "https://www.liebherr.com"
    listing = base + "/fr-fr/carri%C3%A8re/offres-demploi-3367358"
    items = {}
    for page in range(1, 30):
        try:
            html = get(f"{listing}?p={page}").text
        except Exception as e:
            ERRORS.append(f"liebherr liste p{page}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        lis = soup.select('li[data-testid="jlp-item"]')
        new = 0
        for li in lis:
            a = li.find("a")
            if not a:
                continue
            u = urljoin(base, a["href"])
            if u not in items:
                ps = li.find_all("p")
                items[u] = (clean(a.get_text()), clean(ps[1].get_text()) if len(ps) > 1 else "")
                new += 1
        if not new:
            break
    out, rej, vus = [], {}, 0
    for u, (title, meta) in items.items():
        if "aerospace" not in norm(meta) or not re.search(r"stag", title, re.I):
            continue
        vus += 1
        if re.search(r"ing[ée]nieu|engineer|fin d.?[ée]tudes", title, re.I) or not domain_ok(title):
            rej["titre écarté"] = rej.get("titre écarté", 0) + 1
            continue
        try:
            text = html_text(get(u).text)
        except Exception as e:
            ERRORS.append(f"liebherr détail {u}: {e}")
            continue
        ville = meta.split(",")[0]
        soc = (re.search(r"(Liebherr-Aerospace [A-Za-zé]+(?: SAS)?)", meta) or [None, "Liebherr-Aerospace"])[1]
        o, why = build("liebherr", clean(soc.replace(" SAS", "")), title, u, place(ville), text)
        if o:
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, vus


def latecoere():
    """Latécoère : site carrières SuccessFactors (careers.latecoere.aero)."""
    base = "https://careers.latecoere.aero"
    rows = {}
    for start in range(0, 250, 25):
        try:
            html = get(f"{base}/search/?q=&locale=fr_FR&startrow={start}").text
        except Exception as e:
            ERRORS.append(f"latecoere liste {start}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        trs = soup.select("tr.data-row")
        new = 0
        for tr in trs:
            a = tr.select_one("a.jobTitle-link")
            if not a:
                continue
            u = urljoin(base, a["href"])
            if u not in rows:
                loc = tr.select_one("span.jobLocation")
                rows[u] = (clean(a.get_text()), clean(loc.get_text()) if loc else "", clean(tr.get_text(" ")))
                new += 1
        if not new or len(trs) < 25:
            break
    out, rej, vus = [], {}, 0
    for u, (title, loc, rowtext) in rows.items():
        if not re.search(r"stag", norm(title + " " + rowtext)):
            continue
        vus += 1
        if not loc.endswith("France"):
            continue
        try:
            text = html_text(get(u).text)
        except Exception as e:
            ERRORS.append(f"latecoere détail {u}: {e}")
            continue
        ville = re.sub(r"Head Office|, France$", "", loc).strip(" ,-")
        o, why = build("latecoere", "Latécoère", title, u, place(ville), text)
        if o:
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, vus


def cea():
    """CEA : site carrières talent-soft. Beaucoup de stages Bac+5 : on n'ouvre que les annonces au titre compatible."""
    base = "https://www.emploi.cea.fr"
    urls = {}
    for page in range(1, 60):
        try:
            html = get(f"{base}/offre-de-emploi/liste-offres.aspx?facet_Contract=579&lcid=1036&page={page}").text
        except Exception as e:
            ERRORS.append(f"cea liste p{page}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        new = 0
        for a in soup.select('a[href*="/offre-de-emploi/emploi-"]'):
            u = urljoin(base, a["href"])
            if u not in urls:
                urls[u] = clean(a.get_text())
                new += 1
        if not new:
            break
    bad_title = r"bac\s*\+\s*[45]|\bm[12]\b|fin d.?[ée]tudes|master|ing[ée]nieu|internship|\b[56] mois|5-6 mois|phd|th[èe]se|post-?doc"
    out, rej = [], {}
    for u, title in urls.items():
        if re.search(bad_title, title, re.I) or not domain_ok(title):
            rej["titre écarté"] = rej.get("titre écarté", 0) + 1
            continue
        try:
            html = get(u).text
        except Exception as e:
            ERRORS.append(f"cea détail {u}: {e}")
            continue
        soup = BeautifulSoup(html, "html.parser")
        raw = re.sub(r"[ \t\xa0]+", " ", soup.get_text("\n"))
        k = raw.find("Informations générales")
        raw = raw[k:] if k >= 0 else raw

        def field(name):
            m = re.search(r"\n\s*" + re.escape(name) + r"\s*\n+\s*(.+)", raw)
            return clean(re.sub(r"Demandeur\s*$", "", m.group(1))) if m else ""
        if "stage" not in norm(field("Contrat")):
            continue
        dip = field("Diplôme préparé")
        if dip and not re.search(r"bac ?\+ ?[123]\b|bts|dut|but\b|licence", norm(dip)):
            rej["niveau"] = rej.get("niveau", 0) + 1
            continue
        dur = field("Durée du contrat (en mois)")
        dispo = field("Disponibilité du poste")
        ville = clean(re.sub(r"cedex", "", re.sub(r".*\b\d{2} ?\d{3}\b", "", field("Ville")), flags=re.I))
        if ville.isupper():
            ville = ville.title()
        locp = re.findall(r"\n\s*Localisation du poste\s*\n+\s*(France,[^\n]+)", raw)
        loc = locp[0] if locp else ""
        parts = [clean(x) for x in loc.split(",")]
        dept = (re.search(r"\((\d{2}|2[AB])\)", loc) or [None, ""])[1]
        lieu = place(ville or (parts[-1] if parts else "France"), parts[1] if len(parts) > 2 else "", dept)
        debut = ""
        m = re.match(r"(\d{2})/(\d{2})/(\d{4})", dispo)
        if m:
            debut = f"Début : {MOIS_NUM[int(m.group(2))]} {m.group(3)} (ajustable). "
        dtxt = f"Durée du stage : {dur}{'' if 'mois' in dur else ' mois'}. " if re.match(r"\d", dur) else ""
        text = dtxt + debut + f"Diplôme préparé : {dip}. " + clean(raw)
        o, why = build("cea", "CEA", field("Intitulé de l'offre") or title, u, lieu, text, level_field=dip)
        if o:
            if dip:
                o["niveau"] = re.sub(r"\s*-\s*", " – ", dip, count=1)
            out.append(o)
        else:
            rej[why] = rej.get(why, 0) + 1
    return out, rej, len(urls)


# --------------------------------------------------------------------------- assemblage

def main():
    results, stats = [], {}
    sources = {
        "thales": lambda: workday("thales", "Thales", "thales.wd3.myworkdayjobs.com", "thales", "Careers",
                                  ["stage technicien", "stage ouvrier", "stage BTS BUT"],
                                  "https://thales.wd3.myworkdayjobs.com/Careers"),
        "airbus": lambda: workday("airbus", "Airbus", "ag.wd3.myworkdayjobs.com", "ag", "Airbus",
                                  ["SNR", "stage technicien", "stage BTS BUT DUT"],
                                  "https://ag.wd3.myworkdayjobs.com/fr-FR/Airbus"),
        "daher": lambda: workday("daher", "Daher", "wd3.myworkdaysite.com", "daher", "Daher", [""],
                                 "https://wd3.myworkdaysite.com/fr-FR/recruiting/daher/Daher",
                                 facets={"jobPostingEmployeeContractType": ["e90caf01e20a01d9a18614770201b106"]}),
        "safran": safran,
        "dassault": dassault,
        "arianegroup": arianegroup,
        "sabena": sabena,
        "liebherr": liebherr,
        "latecoere": latecoere,
        "cea": cea,
    }
    only = sys.argv[1:]
    manual = json.loads(MANUAL.read_text(encoding="utf-8")) if MANUAL.exists() else {}
    # Sources bloquées pour les serveurs GitHub : gérées une fois par mois par Claude via manual.json
    handled_by_hand = set(manual.get("sources_manuelles", []))
    for name, fn in sources.items():
        if (only and name not in only) or name in handled_by_hand:
            continue
        print(f"→ {name}…", flush=True)
        try:
            offres, rej, vus = fn()
        except Exception as e:  # une source cassée ne bloque pas les autres
            ERRORS.append(f"{name}: {e}")
            offres, rej, vus = [], {}, 0
        stats[name] = {"annonces_lues": vus, "retenues": len(offres), "rejets": rej}
        print(f"   {vus} annonces lues, {len(offres)} retenues, rejets {rej}", flush=True)
        results += offres

    # Corrections manuelles
    exclude = set(manual.get("exclure", []))
    results = [o for o in results if o["url"] not in exclude]
    for patch in manual.get("corriger", []):
        for o in results:
            if o["url"] == patch.get("url"):
                o.update({k: v for k, v in patch.items() if k != "url"})
    urls = {o["url"] for o in results}
    for extra in manual.get("ajouter", []):
        if extra.get("url") not in urls and extra.get("url") not in exclude:
            base = {"id": "manuel-" + re.sub(r"[^a-z0-9]+", "-", norm(extra.get("url", "")))[-60:], "titre": "", "entreprise": "",
                    "ville": "", "region": "Autre / à préciser", "bm": False, "duree": "Non précisée", "debut": "Non précisé",
                    "niveau": "Non précisé", "specs": ["Transverse"], "url": "", "publie": "", "statut": "ok", "note": "",
                    "resume": "", "source": "manuel"}
            results.append({**base, **extra})

    # Dédoublonnage (même entreprise + même titre + même ville)
    seen, uniq = set(), []
    for o in results:
        k = (norm(o["entreprise"]), norm(o["titre"]), norm(o["ville"]))
        if k not in seen:
            seen.add(k)
            uniq.append(o)

    # Si une source a planté, on garde ses offres de la semaine précédente
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        failed = [n for n, s in stats.items() if s["retenues"] == 0]
        kept = [o for o in old.get("offres", []) if o.get("source") in failed and o.get("source") not in handled_by_hand]
        if kept:
            print(f"   {len(kept)} offres de la semaine précédente conservées pour les sources sans résultat : {failed}")
        uniq += [o for o in kept if o["url"] not in {u["url"] for u in uniq}]

    mois_fr = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
    d = date.today()
    data = {"maj": f"{d.day} {mois_fr[d.month - 1]} {d.year}", "offres": uniq, "stats": stats, "erreurs": ERRORS[:50]}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(uniq)} offres écrites dans {OUT.relative_to(ROOT)}. {len(ERRORS)} erreur(s).")
    for e in ERRORS[:20]:
        print("  !", e)


if __name__ == "__main__":
    main()
