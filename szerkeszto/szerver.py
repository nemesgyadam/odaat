#!/usr/bin/env python3
"""Odaát: egy lap a világok nézésére, szerkesztésére és futtatására. A promptok kész elemekből és saját szövegből állnak össze. Írta: Claude, 2026-12-29.
  python3 -I szerver.py [port]      -> http://localhost:8899        (csak ezen a gépen: 127.0.0.1)
A világ mappája az egyetlen igazság: ugyanazokat a fájlokat írja, amelyeket a mag (../mag.py) olvas. Nincs adatbázis, nincs másik formátum.
Amit a szerkesztő magának jegyez fel (melyik szövegrész melyik elemtári elemből jött), az a világ `szerkeszto.json` fájljában van; a mag nem olvassa.
A teljes promptot nem ez a fájl rakja össze, hanem a mag saját kódja (Indito.rendszer, Indito.pillanat), a világ egy ideiglenes másolatán.
A nézés a figyelo.py, az indítás, leállítás és energiatöltés a futtato.py dolga. A szerkesztő része naplóhoz, könyveléshez, állapotfájlhoz soha nem nyúl. Más mappák: UJ_VILAGOK=<mappa>, VILAG_MAPPAK=<mappa>:<mappa> (további írható világmappák), ELEMTAR=<mappa>, MAG_MAPPA=<mappa>.
"""
import hashlib, json, os, re, shutil, signal, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ITT = Path(__file__).resolve().parent
MAG_MAPPA = Path(os.environ.get("MAG_MAPPA") or ITT.parent).resolve()
sys.path.insert(0, str(ITT)); sys.path.insert(0, str(MAG_MAPPA))   # python3 -I mellett a saját mappa sem lenne benne
sys.dont_write_bytecode = True   # a mag mappájába ne kerüljön gyorsítótár
import mag  # a mag változatlanul; innen jön a név szabálya (slug) és a prompt összerakása
import figyelo, futtato

ELEMTAR = Path(os.environ.get("ELEMTAR") or ITT / "elemtar").resolve()
UJ_VILAGOK = Path(os.environ.get("UJ_VILAGOK") or ITT / "vilagok").resolve()   # ide kerülnek az új világok
JEGYZET = "szerkeszto.json"
MAX_TEST = 5 * 2**20
ZAR = threading.Lock()

# fajta -> (felirat, mire való). Az elemtár almappái; az ismeretlen almappa is megjelenik a saját nevén.
FAJTAK = {
    "torveny": ("Közös törvény", "A gyökérprompt közös része: mi lehetséges egy világban."),
    "univerzum": ("Univerzum törvénye", "A gyökérprompt világonkénti része: ami csak ebben a világban igaz."),
    "szokas": ("Szokás", "Közös szokások: mire figyeljen egy lakó, mikor szóljon."),
    "keszseg": ("Készség", "Egy teljes közös készség, például hogyan adnak egymásnak munkát."),
    "hely": ("Hely", "Egy hely leírása: mire való, mi történik ott."),
    "lako": ("Lakó", "Egy lakó saját szövegének darabja: ki ő, milyen, hogyan dolgozik."),
    "vilag": ("Világleírás", "A VILAG.md szövege embernek; a modell nem kapja meg."),
}
ALAP_KERET = {"usd_per_kwh": 0.10, "ingyenes_hivas_usd": 0.0001, "szuletes_usd": 0, "ki_fizet": "aki a világot futtatja", "alap_elme": "kicsi",
              "modellek": {"nagy": {"hivo": "claude", "modell": "claude-sonnet-5-6", "foglalas": 0.03}, "kicsi": {"hivo": "claude", "modell": "claude-haiku-5-5", "foglalas": 0.002}}}
ALAP_BEALLITAS = {"szunet_mp": 10, "leghosszabb_szunet_mp": 3600, "ablak": 40, "max_lako": 6}   # a mag saját alapértékei


class Hiba(Exception):
    def __init__(s, kod, mi, **k): super().__init__(mi); s.kod, s.mi, s.k = kod, mi, k

def sha(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()
def olvas(p):
    """A fájl szövege pontosan úgy, ahogy a lemezen van (sorvégek átírása nélkül); None, ha nincs."""
    try:
        with open(p, encoding="utf-8", newline="") as f: return f.read()
    except (FileNotFoundError, NotADirectoryError): return None
def ir(p, s):
    """Atomi írás: ideiglenes fájl ugyanabban a mappában, aztán csere."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, t = tempfile.mkstemp(dir=p.parent, prefix="." + p.name + ".", suffix=".uj")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f: f.write(s); f.flush(); os.fsync(f.fileno())
        os.replace(t, p)
    except BaseException:
        try: os.unlink(t)
        except OSError: pass
        raise

# ---------- mappák és útvonalak

def gyokerek():
    """Ahol világok vannak: {kulcs: (mappa, írható)}. A mag mintái csak olvashatók: másolat készíthető belőlük."""
    g = {"vilagok": (UJ_VILAGOK, True)}
    for u in filter(None, (os.environ.get("VILAG_MAPPAK") or "").split(os.pathsep)):
        p = Path(u).resolve(); k = p.name or "kulso"
        while k in g: k += "_"
        g[k] = (p, True)
    if (MAG_MAPPA / "mintak").is_dir() and not os.environ.get("MINTAK_NELKUL"): g["mintak"] = (MAG_MAPPA / "mintak", False)
    return g

NEV = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")
def vilag_ut(id, letezzen=True):
    """A világ mappája az azonosítóból (<gyökér>/<név>). Ami kilógna a gyökérből, azt elutasítja."""
    if not isinstance(id, str) or id.count("/") != 1: raise Hiba(400, "hibás világazonosító")
    gy, nev = id.split("/"); G = gyokerek()
    if gy not in G and NEV.fullmatch(gy) and NEV.fullmatch(nev) and letezzen:      # korábbi kísérlet: nézhető és másolható, de nem írható
        p = figyelo.kiserlet_ut(gy, nev)
        if p: return p.resolve(), False
    if gy not in G or not NEV.fullmatch(nev) or ".." in nev: raise Hiba(400, "hibás világazonosító")
    alap, irhato = G[gy]; alap = alap.resolve(); p = (alap / nev).resolve()
    if p.parent != alap: raise Hiba(400, "a világ mappája kilógna a helyéről")
    if letezzen and not (p / "jogok.json").is_file(): raise Hiba(404, "nincs ilyen világ (nincs benne jogok.json)")
    return p, irhato

# a szövegek, amelyekhez a szerkesztő hozzányúlhat; minden más útvonal tilos
SZOVEG = re.compile(r"VILAG\.md|promptok/(L0-gyoker|L0-univerzum|L1-szokasok)\.md|(keszsegek|helyek)/[a-z0-9]{1,20}/SKILL\.md|lakok/[a-z0-9]{1,20}/LAKO\.md")
ALLANDO = ["promptok/L0-gyoker.md", "promptok/L0-univerzum.md", "promptok/L1-szokasok.md", "VILAG.md"]
JSONOK = ("jogok.json", "keret.json", "beallitas.json")
FEJ = re.compile(r"(?s)^---.*?---\s*")   # ugyanaz a fejléc, amelyet a mag is levág a SKILL.md elejéről
def fajta(ut):
    if ut == "VILAG.md": return "vilag"
    if ut.startswith("promptok/"): return {"L0-gyoker": "torveny", "L0-univerzum": "univerzum", "L1-szokasok": "szokas"}[Path(ut).stem]
    return {"keszsegek": "keszseg", "helyek": "hely", "lakok": "lako"}[ut.split("/")[0]]

def szoveg_utak(m):
    ki = list(ALLANDO)
    for mappa, fajl in (("keszsegek", "SKILL.md"), ("helyek", "SKILL.md"), ("lakok", "LAKO.md")):
        if (m / mappa).is_dir():
            for p in sorted((m / mappa).iterdir()):
                if p.is_dir() and re.fullmatch(r"[a-z0-9]{1,20}", p.name): ki.append(f"{mappa}/{p.name}/{fajl}")
    return ki

def futott(m):
    """Van-e a világnak története: könyvelés, naplósor vagy állapotfájl."""
    if (m / "allapot.json").is_file() or any(p.stat().st_size for p in m.glob("helyek/*/naplo/*.jsonl")): return True
    return any(re.search(r'"(koltes|foglalas|adas|halal)"', olvas(p) or "") for p in m.glob("konyveles/*.jsonl"))      # a puszta betöltés még nem történet

# ---------- elemtár

def elem_olvas(p):
    t = olvas(p) or ""; fej = {}
    m = re.match(r"(?s)^---\r?\n(.*?)\r?\n---\r?\n", t)
    if m:
        for sor in m[1].splitlines():
            if ":" in sor: k, v = sor.split(":", 1); fej[k.strip()] = v.strip()
        t = t[m.end():]
    return fej, t.rstrip("\n")

def elemtar():
    ki = []
    if ELEMTAR.is_dir():
        for p in sorted(ELEMTAR.glob("*/*.md")):
            fej, t = elem_olvas(p)
            ki.append({"id": f"{p.parent.name}/{p.stem}", "fajta": p.parent.name, "nev": fej.get("nev") or p.stem, "mire": fej.get("mire", ""),
                       "forras": fej.get("forras", ""), "nyelv": fej.get("nyelv", ""), "fej": fej.get("fej", "").replace("\\n", "\n"), "szoveg": t, "sha256": sha(t)})
    return ki

def uj_elem(d):
    f, nev, t = d.get("fajta"), str(d.get("nev") or "").strip(), str(d.get("szoveg") or "").rstrip("\n")
    if not isinstance(f, str) or not re.fullmatch(r"[a-z0-9]{1,20}", f) or not nev or not t.strip(): raise Hiba(400, "az elemnek fajta, név és szöveg kell")
    s = mag.slug(nev)
    if not s: raise Hiba(400, "a névben legyen betű vagy szám")
    p = ELEMTAR / f / f"{s}.md"
    if p.resolve().parent.parent != ELEMTAR: raise Hiba(400, "hibás elemnév")
    if p.exists(): raise Hiba(409, f"már van ilyen nevű elem: {f}/{s}. Adj neki más nevet.")
    egysor = lambda x: " ".join(str(x or "").split())
    ir(p, f"---\nnev: {egysor(nev)}\nmire: {egysor(d.get('mire'))}\nforras: {egysor(d.get('forras')) or 'saját szöveg a szerkesztőből'}\n---\n{t}\n")
    return f"{f}/{s}"

# ---------- egy szöveg elemekre bontva
# Egy fájl = fejléc (csak SKILL.md-ben; a modell nem kapja meg) + az elemek egymás után. Egy elem = szöveg + a sorvége ("veg").
# A fájl tartalma pontosan fej + minden (szoveg + veg) összefűzve: ebből semmi nem vész el és semmi nem kerül hozzá.

def vag(t):
    """szöveg -> (szoveg, veg): a végén álló sortörések a 'veg'-be kerülnek."""
    s = t.rstrip("\r\n"); return s, t[len(s):]
def osszerak(doc): return (doc.get("fej") or "") + "".join(str(e.get("szoveg", "")) + str(e.get("veg", "")) for e in doc.get("elemek", []))

def bont(tart, jegy, tar, fejes=False):
    """A lemezen lévő szöveg elemekre bontva. A jegyzet (ha van) megmondja a határokat és az eredetet.
    Ha a fájl a jegyzet óta megváltozott, a felismerhető elemek megmaradnak, a többi saját szövegként jelenik meg."""
    m = FEJ.match(tart) if fejes else None; fej = m[0] if m else ""
    torzs = tart[len(fej):]
    def elem(t, j=None, kezi=False):
        s, v = vag(t); e = {"szoveg": s, "veg": v}
        if j and j.get("elem"):
            e["elem"] = j["elem"]; e["egyezik"] = tar.get(j["elem"]) == sha(s)       # egyezik-e még az elemtári szöveggel
        if kezi: e["kezi"] = True
        return e
    if jegy is None:
        return {"fej": fej, "allapot": "nincs_jegyzet", "elemek": [elem(torzs)] if torzs else []}
    J = jegy.get("elemek", [])
    if jegy.get("sha256") == sha(tart) and sum(j["hossz"] for j in J) == len(torzs):
        ki, i = [], 0
        for j in J: ki.append(elem(torzs[i:i + j["hossz"]], j)); i += j["hossz"]
        return {"fej": fej, "allapot": "egyezik", "elemek": ki}
    # kézzel módosították: soronként keressük meg a régi elemeket, sorrendben
    sorok = torzs.splitlines(keepends=True); ki, i, lyuk = [], 0, ""
    for j in J:
        n = j.get("sor", 0); hol = next((k for k in range(i, len(sorok) - n + 1) if n and sha("".join(sorok[k:k + n])) == j["sha256"]), None)
        if hol is None: continue
        if hol > i: ki.append(elem("".join(sorok[i:hol]), kezi=True))
        ki.append(elem("".join(sorok[hol:hol + n]), j)); i = hol + n
    if i < len(sorok): ki.append(elem("".join(sorok[i:]), kezi=True))
    return {"fej": fej, "allapot": "kezzel_modositva", "elemek": ki}

def jegyez(doc, tart):
    """Amit a jegyzetbe írunk egy fájlról. None, ha nincs mit megjegyezni (egy darab saját szöveg)."""
    E = doc.get("elemek", [])
    if len(E) <= 1 and not any(e.get("elem") for e in E): return None
    ki = []
    for e in E:
        t = str(e.get("szoveg", "")) + str(e.get("veg", "")); j = {"hossz": len(t), "sor": len(t.splitlines()), "sha256": sha(t)}
        if e.get("elem"): j["elem"] = str(e["elem"])
        ki.append(j)
    return {"sha256": sha(tart), "fej_hossz": len(doc.get("fej") or ""), "elemek": ki}

def jegyzet(m):
    try: j = json.loads(olvas(m / JEGYZET) or "{}")
    except ValueError: j = {}
    return j if isinstance(j, dict) and isinstance(j.get("fajlok"), dict) else {"fajlok": {}}

# ---------- világ: olvasás

def vilag_lista():
    ki = []
    for gy, (alap, irhato) in gyokerek().items():
        if not alap.is_dir(): continue
        for p in sorted(alap.iterdir()):
            if p.is_dir() and NEV.fullmatch(p.name) and (p / "jogok.json").is_file():
                ki.append({"id": f"{gy}/{p.name}", "nev": p.name, "hol": gy, "irhato": irhato, "futott": futott(p),
                           "lako": sum(x.is_dir() for x in (p / "lakok").iterdir()) if (p / "lakok").is_dir() else 0,
                           "hely": sum(x.is_dir() for x in (p / "helyek").iterdir()) if (p / "helyek").is_dir() else 0})
    return ki

def vilag_olvas(id):
    m, irhato = vilag_ut(id); J = jegyzet(m)["fajlok"]; tar = {e["id"]: e["sha256"] for e in elemtar()}
    szovegek = {}
    for ut in szoveg_utak(m):
        t = olvas(m / ut)
        d = bont(t or "", J.get(ut) if t is not None else None, tar, ut.endswith("SKILL.md"))
        d.update(alap=sha(t) if t is not None else None, fajta=fajta(ut), van=t is not None)
        szovegek[ut] = d
    js = {}
    for n in JSONOK:
        t = olvas(m / n); hiba = None
        try: adat = json.loads(t) if t else {}
        except ValueError as h: adat, hiba = {}, str(h)
        if not isinstance(adat, dict): adat, hiba = {}, "nem objektum"
        js[n] = {"alap": sha(t) if t is not None else None, "adat": adat, "van": t is not None, "hiba": hiba}
    naplos = sorted(p.name for p in (m / "helyek").iterdir() if p.is_dir() and any(x.stat().st_size for x in p.glob("naplo/*.jsonl"))) if (m / "helyek").is_dir() else []
    return {"id": id, "nev": m.name, "ut": str(m), "irhato": irhato, "futott": futott(m), "naplos_helyek": naplos, "szovegek": szovegek, "json": js,
            "alap_beallitas": ALAP_BEALLITAS}

# ---------- világ: írás

def ment_terv(m, d, szigoru=True):
    """Mit kellene írni: [(útvonal, új tartalom)], az új jegyzet, és ami ütközik. Semmit nem ír."""
    irni, utkozes = [], []; J = jegyzet(m); F = dict(J["fajlok"])
    torol = [t for t in d.get("torol", []) if isinstance(t, str)]
    for t in torol:
        if not re.fullmatch(r"(keszsegek|helyek|lakok)/[a-z0-9]{1,20}", t): raise Hiba(400, f"ezt nem lehet kivenni: {t}")
        if t.startswith("helyek/") and any(p.stat().st_size for p in (m / t).glob("naplo/*.jsonl")):
            raise Hiba(409, f"a(z) {t.split('/')[1]} helynek naplója van, ezért nem vehető ki. A jogoknál veheted el a hozzáférést.")
    for ut, doc in (d.get("szovegek") or {}).items():
        if not isinstance(ut, str) or not SZOVEG.fullmatch(ut) or not isinstance(doc, dict): raise Hiba(400, f"ehhez a fájlhoz a szerkesztő nem nyúlhat: {ut}")
        if any(ut.startswith(t + "/") for t in torol): continue
        regi = olvas(m / ut); uj = osszerak(doc)
        if regi is None and not uj and ut in ALLANDO: continue                     # üres, és eddig sem volt: nem hozzuk létre
        if uj != (regi or "") or regi is None:
            if szigoru and (sha(regi) if regi is not None else None) != doc.get("alap"): utkozes.append(ut); continue
            irni.append((ut, uj))
        j = jegyez(doc, uj)
        if j: F[ut] = j
        else: F.pop(ut, None)
    for n, x in (d.get("json") or {}).items():
        if n not in JSONOK or not isinstance(x, dict) or not isinstance(x.get("adat"), dict): raise Hiba(400, f"hibás beállítás: {n}")
        regi = olvas(m / n)
        try: most = json.loads(regi) if regi else None
        except ValueError: most = None
        if regi is None and not x["adat"] and n != "jogok.json": continue
        if regi and most is None and not x["adat"]: continue                       # olvashatatlan fájl, és nem írtak bele: marad, ahogy van
        if most != x["adat"] or regi is None:
            if szigoru and (sha(regi) if regi is not None else None) != x.get("alap"): utkozes.append(n); continue
            irni.append((n, json.dumps(x["adat"], ensure_ascii=False, indent=2) + "\n"))
    for ut in list(F):
        if any(ut.startswith(t + "/") for t in torol) or not SZOVEG.fullmatch(ut): F.pop(ut)
    return irni, F, utkozes, torol

def ment_vegrehajt(m, irni, F, torol):
    for t in torol:                                                               # kivenni = átrakni a világ kuka/ mappájába, nem törölni
        if (m / t).is_dir():
            cel = m / "kuka" / time.strftime("%Y%m%d-%H%M%S") / t; cel.parent.mkdir(parents=True, exist_ok=True); os.replace(m / t, cel)
    for ut, uj in irni: ir(m / ut, uj)
    if F != jegyzet(m)["fajlok"]:
        ir(m / JEGYZET, json.dumps({"mi_ez": "A szerkesztő jegyzete: melyik szövegrész melyik elemtári elemből jött. A mag nem olvassa; ha törlöd, a világ ugyanúgy megnyílik.",
                                    "valtozat": 1, "fajlok": F}, ensure_ascii=False, indent=1) + "\n")

def arlap_jo(k):
    """A gépen futó modell (ollama) árát a mag a wattból számolja; nélküle minden hívása hibás lenne."""
    for n, e in (k.get("modellek") or {}).items():
        w = e.get("watt") if isinstance(e, dict) else None
        if isinstance(e, dict) and e.get("hivo") == "ollama" and (isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0):
            raise Hiba(400, f"A(z) {n} elme ezen a gépen fut, ezért az árlapon meg kell adni, hány wattot fogyaszt. Semmit nem mentettem.")

def ment(d):
    m, irhato = vilag_ut(d.get("id"))
    if not irhato: raise Hiba(403, "ez a világ minta, csak olvasható. Készíts belőle másolatot, és azt szerkeszd.")
    with ZAR:
        irni, F, utkozes, torol = ment_terv(m, d)
        if utkozes: raise Hiba(409, "Közben valaki más is módosította ezeket a fájlokat, ezért semmit nem mentettem: " + ", ".join(utkozes) + ". Töltsd újra a világot.", utkozes=utkozes)
        if (irni or torol) and futott(m) and not d.get("tudom"):
            raise Hiba(409, "Ez a világ már futott. A naplója és a könyvelése nem változik, de a szövegek átírása mostantól megváltoztatja a világot.", futott=True)
        for t in (t for n, t in irni if n == "keret.json"): arlap_jo(json.loads(t))
        ment_vegrehajt(m, irni, F, torol)
    return {"irt": [u for u, _ in irni], "kivett": torol}

TORTENET_MAPPA = {"konyveles", "naplo", "olvasat", "kuka", "__pycache__"}
def masol_tortenet_nelkul(honnan, hova):
    def kihagy(mappa, nevek): return [n for n in nevek if n in TORTENET_MAPPA or n in ("allapot.json", "futtato.json", "futtato.log") or n.endswith((".zar", ".uj", ".pyc")) or n == ".DS_Store"]
    shutil.copytree(honnan, hova, ignore=kihagy)

def uj_vilag(d):
    nev = mag.slug(d.get("nev") or "")
    if not nev: raise Hiba(400, "a világ nevében legyen betű vagy szám (ékezet nélkül, legfeljebb 20 jel)")
    hova, _ = vilag_ut(f"vilagok/{nev}", letezzen=False)
    if hova.exists(): raise Hiba(409, f"már van ilyen nevű mappa: {nev}")
    with ZAR:
        hova.parent.mkdir(parents=True, exist_ok=True)
        if d.get("alap"):
            honnan, _ = vilag_ut(d["alap"]); masol_tortenet_nelkul(honnan, hova)
        else:
            minta = olvas(MAG_MAPPA / "mintak/muhely/keret.json")                   # az árlap a mag mintájából, ha megvan
            ir(hova / "jogok.json", "{}\n"); ir(hova / "keret.json", minta or json.dumps(ALAP_KERET, ensure_ascii=False, indent=2) + "\n")
            ir(hova / "beallitas.json", json.dumps(ALAP_BEALLITAS) + "\n"); ir(hova / "VILAG.md", f"# {d.get('nev') or nev}\n")
            for a in ("promptok", "helyek", "lakok", "keszsegek"): (hova / a).mkdir()
    return {"id": f"vilagok/{nev}"}

# ---------- előnézet: a mag saját kódja rakja össze

def elonezet(d):
    """A teljes prompt a mentetlen állapotból: a világ történet nélküli másolatára ráírjuk a szerkesztett szövegeket, és a mag rakja össze."""
    m, _ = vilag_ut(d.get("id")); l = d.get("lako")
    with tempfile.TemporaryDirectory(prefix="odaat-elonezet-") as t:
        v = Path(t) / m.name; masol_tortenet_nelkul(m, v)
        irni, F, _, torol = ment_terv(v, d, szigoru=False); ment_vegrehajt(v, irni, F, torol)
        try:
            w = mag.Vilag(v); ind = mag.Indito(w, 0); lakok = w.lakok() if (v / "lakok").is_dir() else []
            ki = {"lakok": [{"nev": x, "ember": w.ember(x), "ir": w.ir_hol(x), "lat": w.lat_hol(x)} for x in lakok]}
            if l not in lakok: return dict(ki, rendszer=None, pillanat=None)
            ki["rendszer"] = ind.rendszer(l)
            try: K, M = ind.arlap(); ki["pillanat"] = ind.pillanat(l, ind.elme(l, M), M, {})
            except Exception as h: ki["pillanat"] = None; ki["pillanat_hiba"] = f"A pillanat szövege nem rakható össze, mert az árlap hiányos ({type(h).__name__}: {h})."
            return ki
        except SystemExit as h: raise Hiba(400, str(h))

# ---------- kiszolgáló

def agensek():
    """Minden ügynök a saját világokból és a mintákból: miből áll a szövege, és hol él."""
    tar = {e["id"]: e["nev"] for e in elemtar()}; ki = []
    for x in vilag_lista():
        w = vilag_olvas(x["id"]); J = w["json"]["jogok.json"]["adat"]
        for ut, d in w["szovegek"].items():
            l = ut.split("/")[1] if ut.startswith("lakok/") else None
            if l and not (isinstance(J.get(l), dict) and J[l].get("ember")):
                ki.append({"nev": l, "vilag": x["id"], "vilagnev": x["nev"], "irhato": x["irhato"], "elemek": [tar.get(e.get("elem")) or "saját szöveg" for e in d["elemek"]],
                           "szoveg": "".join(e["szoveg"] + e["veg"] for e in d["elemek"]).strip()})
    return ki

def uzem(f):
    """Futtatás csak saját világban; ami miatt nem megy, azt 409-cel mondja meg."""
    def fut(d):
        m, irhato = vilag_ut(d.get("id"))
        if not irhato: raise Hiba(403, "ez a világ csak nézhető. Készíts belőle másolatot, és azt futtasd.")
        try: return f(m, d)
        except futtato.Nem as h: raise Hiba(409, str(h))
    return fut

def allapot(): return {"korlat": futtato.ALAP, "plafon": futtato.PLAFON, "agensek": agensek(), "vilagok": vilag_lista(), "elemtar": elemtar(), "fajtak": FAJTAK, "hivok": list(mag.HIVOK), "uj_vilag_helye": str(UJ_VILAGOK), "elemtar_helye": str(ELEMTAR)}
POST = {"/api/ment": ment, "/api/elonezet": elonezet, "/api/uj": uj_vilag, "/api/indit": uzem(futtato.indit), "/api/leallit": uzem(lambda m, d: futtato.leallit(m)), "/api/tolt": uzem(futtato.tolt), "/api/szol": uzem(futtato.szol),
        "/api/akadaly": uzem(lambda m, d: {"akadaly": futtato.akadaly(m)}), "/api/elem": lambda d: {"id": uj_elem(d)}}

class K(BaseHTTPRequestHandler):
    def helyi(s):
        """Csak erről a gépről, csak a saját lapunkról: idegen Host vagy Origin nem jöhet."""
        gep = lambda x: x.rsplit(":", 1)[0] if x.count(":") == 1 else x
        if gep(s.headers.get("Host", "")) not in ("localhost", "127.0.0.1"): return False
        o = s.headers.get("Origin")
        return o is None or bool(re.fullmatch(r"http://(localhost|127\.0\.0\.1)(:\d+)?", o))
    def kuld(s, kod, b, t="application/json"):
        if not isinstance(b, bytes): b = json.dumps(b, ensure_ascii=False).encode()
        s.send_response(kod)
        for k, v in (("Content-Type", t + "; charset=utf-8"), ("Content-Length", str(len(b))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")): s.send_header(k, v)
        s.end_headers(); s.wfile.write(b)
    def futtat(s, f):
        try: s.kuld(200, f())
        except Hiba as h: s.kuld(h.kod, {"hiba": h.mi, **h.k})
        except Exception as h:
            print("hiba:", repr(h), file=sys.stderr); s.kuld(500, {"hiba": f"Váratlan hiba: {type(h).__name__}: {h}"})
    def do_GET(s):
        if not s.helyi(): return s.kuld(403, {"hiba": "csak erről a gépről érhető el"})
        ut, _, q = s.path.partition("?")
        if ut == "/": return s.kuld(200, (ITT / "index.html").read_bytes(), "text/html")
        if ut == "/favicon.ico": s.send_response(204); s.end_headers(); return
        if ut == "/adat.json": return s.futtat(lambda: figyelo.adat(UJ_VILAGOK))
        if ut == "/api/allapot": return s.futtat(allapot)
        if ut == "/api/vilag":
            from urllib.parse import parse_qs
            return s.futtat(lambda: vilag_olvas((parse_qs(q).get("id") or [""])[0]))
        s.kuld(404, {"hiba": "nincs ilyen oldal"})
    def do_POST(s):
        if not s.helyi(): return s.kuld(403, {"hiba": "csak erről a gépről érhető el"})
        if s.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json": return s.kuld(415, {"hiba": "csak JSON-t fogadok"})
        f = POST.get(s.path)
        if not f: return s.kuld(404, {"hiba": "nincs ilyen művelet"})
        try: n = int(s.headers.get("Content-Length") or 0)
        except ValueError: n = -1
        if not 0 <= n <= MAX_TEST: return s.kuld(413, {"hiba": "túl nagy kérés"})
        try: d = json.loads(s.rfile.read(n).decode("utf-8")); assert isinstance(d, dict)
        except Exception: return s.kuld(400, {"hiba": "a kérés nem JSON-objektum"})
        s.futtat(lambda: f(d))
    def log_message(s, *a): pass

def kiszolgalo(port=8899): return ThreadingHTTPServer(("127.0.0.1", port), K)

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
    signal.signal(signal.SIGINT, signal.default_int_handler)                       # nohup alól indulva is továbbadható legyen a leállítás a futó világoknak
    k = kiszolgalo(port)
    print(f"Odaát: http://localhost:{port}   (új világok helye: {UJ_VILAGOK})", flush=True); k.serve_forever()
