#!/usr/bin/env python3
"""Az Odaát magja, első darab (spec 0.7): egy világ mappája, a jogok, az energia könyve és az indító. Írta: Claude, 2026-12-29.
Csak a Python alapkönyvtára kell hozzá. A mag nem tud a világ témájáról; ami arról szól, a világ mappájában él.

  python3 mag.py uj <mappa> [--minta muhely]                      új világ egy mintából
  python3 mag.py tolt <mappa> <lako> <kWh>                        energia kívülről
  python3 mag.py szol <mappa> <ember> <hely> "szöveg" [--oka id]  egy ember sora
  python3 mag.py indit <mappa> --max-usd 0.3 [--max-hivas 40] [--max-perc 10]
  python3 mag.py olvas <mappa>  |  python3 mag.py all <mappa>     a közös olvasat | ki mennyi energiával él
"""
import argparse, contextlib, fcntl, heapq, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path

ITT = Path(__file__).resolve().parent
E = 10**9                                   # a könyv egész számokkal számol: 1 dollár = 10**9 egység
def egys(usd): return int(round(float(usd) * E))
def most(): return datetime.now().astimezone().isoformat(timespec="milliseconds")
def slug(s): return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s).lower()).encode("ascii", "ignore").decode())[:20]
def szoveg(p): return p.read_text(encoding="utf-8") if p.is_file() else ""

@contextlib.contextmanager
def zar(ut):
    """Folyamatok és szálak között is zár; ha a folyamat meghal, magától elenged."""
    with open(ut, "a") as z:
        fcntl.flock(z, fcntl.LOCK_EX); yield

class Fajl:
    """Csak hozzáfűzhető jsonl. Mindig csak az új véget olvassa be; a félbeszakadt sort átlépi."""
    def __init__(s, ut): s.ut, s.hol, s.sorok, s.z = Path(ut), 0, [], threading.Lock()
    def friss(s):
        with s.z:
            if s.ut.is_file():
                with open(s.ut, "rb") as f: f.seek(s.hol); b = f.read()
                b = b[:b.rfind(b"\n") + 1]; s.hol += len(b)
                for x in b.split(b"\n"):
                    with contextlib.suppress(ValueError):
                        d = json.loads(x)
                        if isinstance(d, dict): s.sorok.append(d)
            return list(s.sorok)
    def ir(s, d):                           # a hívó tartja a fájl zárját
        with open(s.ut, "ab+", buffering=0) as f:
            veg = f.seek(0, 2)
            if veg and (f.seek(veg - 1), f.read(1))[1] != b"\n": f.write(b"\n")
            f.write(json.dumps(d, ensure_ascii=False).encode() + b"\n"); os.fsync(f.fileno())

class Tar(dict):
    def __init__(s): s.z = threading.Lock()
    def fajl(s, ut):
        with s.z:
            if str(ut) not in s: s[str(ut)] = Fajl(ut)
            return s[str(ut)]


class Konyv:
    """Az energia könyve: lakónként egy fájl, dollárban. Egyenleg nincs eltárolva, mindig a sorokból jön ki.
    Egy lakó adása és foglalása egy sorban megy, ezért ugyanazt kétszer nem költheti el; a lakók egymásra nem várnak.
    Az adás a küldő fájljában érvényes. A fogadónál lévő `kapas` sor csak tükör, a számolás nem használja."""
    def __init__(s, mappa): s.m, s.t = Path(mappa), Tar()
    def sorok(s, l): return s.t.fajl(s.m / f"{l}.jsonl").friss()
    def lakok(s): return [p.stem for p in sorted(s.m.glob("*.jsonl"))]
    def zar(s, l): s.m.mkdir(parents=True, exist_ok=True); return zar(s.m / f".{l}.zar")   # a mappa az első könyveléskor jön létre
    def ir(s, l, d): s.t.fajl(s.m / f"{l}.jsonl").ir({"mikor": most(), **d})
    def kapott(s, l): return sum(egys(x["adas"]) for m in s.lakok() if m != l for x in s.sorok(m) if "adas" in x and x["kinek"] == l)
    @staticmethod
    def kiment(sorok):
        """elköltve + elajándékozva + még lefoglalva"""
        kesz = {x["oka"] for x in sorok if "koltes" in x and "oka" in x}
        return sum(egys(x.get("adas", x.get("koltes", 0))) + (egys(x["foglalas"]) if "foglalas" in x and x["id"] not in kesz else 0) for x in sorok)
    def egyenleg(s, l):
        x = s.sorok(l); return sum(egys(d["betoltes"]) for d in x if "betoltes" in d) + s.kapott(l) - s.kiment(x)
    def halott(s, l): return any("halal" in x for x in s.sorok(l))
    def _kiad(s, l, mezo, usd, id, **k):
        if egys(usd) < 0: return False
        with s.zar(l):
            regi = next((x for x in s.sorok(l) if x.get("id") == id), None)
            if regi: return mezo in regi                                    # ugyanaz kétszer nem könyvelődik; más fajta tétel ugyanazzal az azonosítóval nem fedezet
            if s.halott(l) or s.egyenleg(l) < egys(usd): return False
            s.ir(l, {mezo: egys(usd) / E, "id": id, **k}); return True
    def betolt(s, l, usd, ki):
        with s.zar(l):
            if egys(usd) <= 0 or s.halott(l): return False
            s.ir(l, {"betoltes": egys(usd) / E, "ki": ki}); return True
    def ad(s, l, kinek, usd, id):
        if l == kinek or egys(usd) <= 0 or not s._kiad(l, "adas", usd, id, kinek=kinek): return False
        s.tukor(kinek); return True
    def tukor(s, l):
        with s.zar(l):
            megvan = {x["oka"] for x in s.sorok(l) if "kapas" in x}
            for m in s.lakok():
                for x in s.sorok(m):
                    if x.get("kinek") == l and x["id"] not in megvan: s.ir(l, {"kapas": x["adas"], "kitol": m, "oka": x["id"]})
    def foglal(s, l, usd, id, **k): return s._kiad(l, "foglalas", usd, id, **k)
    def fizet(s, l, usd, id, **k): return s._kiad(l, "koltes", usd, id, **k)
    def lezar(s, l, id, usd, **k):
        with s.zar(l):
            if not any("koltes" in x and x.get("oka") == id for x in s.sorok(l)): s.ir(l, {"koltes": egys(usd) / E, "oka": id, **k})
    def meghal(s, l, miert):
        with s.zar(l):
            if not s.halott(l): s.ir(l, {"halal": miert})


class Vilag:
    """Egy világ mappája. Akinek naplója van egy helyen, az ott írhat; a naplófájl a jogtáblából készül."""
    def __init__(s, mappa):
        s.m = Path(mappa).resolve()
        if not (s.m / "jogok.json").is_file(): raise SystemExit(f"ez nem világ, nincs benne jogok.json: {s.m}")
        s.t, s.konyv = Tar(), Konyv(s.m / "konyveles")
    def js(s, nev): return json.loads(szoveg(s.m / nev) or "{}")
    def szulo(s, l): return next((x["szulo"] for x in s.konyv.sorok(l) if "szulo" in x), None)
    def jog(s, l):
        """Akit ember kattintott be, annak a saját sora él. A világban született lakóé az `_ujszulott` sor, amíg ember mást nem ad neki."""
        J = s.js("jogok.json")
        if l.startswith("_"): return {}
        if l in J: return J[l]
        return J.get("_ujszulott", {}) if s.szulo(l) else {}
    def lakok(s): return sorted(p.name for p in (s.m / "lakok").iterdir() if p.is_dir())
    def ember(s, l): return bool(s.jog(l).get("ember"))
    def el(s, l): return l in s.lakok() and not s.konyv.halott(l)
    def ir_hol(s, l): return [h for h in s.jog(l).get("ir", []) if (s.m / "helyek" / h).is_dir()]
    def lat_hol(s, l): return list(dict.fromkeys(s.ir_hol(l) + [h for h in s.jog(l).get("nez", []) if (s.m / "helyek" / h).is_dir()]))
    def ut(s, l, h): return s.m / "helyek" / h / "naplo" / f"{l}.jsonl"
    def elokeszit(s):
        for l in s.lakok():
            for h in s.ir_hol(l):
                s.ut(l, h).parent.mkdir(exist_ok=True); s.ut(l, h).touch()
    def sor(s, l, h, szov, **k):
        """Egy új sor a lakó saját naplójába. A jogot írás előtt nézi meg újra."""
        if h not in s.ir_hol(l): return None
        u = s.ut(l, h); u.parent.mkdir(exist_ok=True)
        with zar(u.parent / f".{l}.zar"):
            f = s.t.fajl(u); d = {"id": f"{l}/{h}/{len(f.friss()) + 1:06d}", "mikor": most(), "hol": h, **{a: b for a, b in k.items() if b}, "szoveg": szov}
            f.ir(d); return d
    def naplok(s, helyek):
        return {f"{h}/{p.stem}": s.t.fajl(p).friss() for h in helyek for p in sorted((s.m / "helyek" / h / "naplo").glob("*.jsonl"))}
    def olvasat(s, helyek=None):
        helyek = helyek if helyek is not None else [p.name for p in (s.m / "helyek").iterdir() if p.is_dir()]
        return ok_sorrend(s.naplok(helyek))

def ok_sorrend(naplok):
    """A közös olvasat: minden sor, ok és okozat rendjében. Sor nem kerülhet az oka, a szerzője előző sora vagy a szerző születése elé.
    Az egyidejűek között az óra, aztán az id dönt; így ugyanazokból a naplókból mindig ugyanaz jön ki."""
    S = {x["id"]: x for f in naplok.values() for x in f}
    szul = {x["uj_lako"]["nev"]: i for i, x in S.items() if isinstance(x.get("uj_lako"), dict)}
    elo = {i: {o for o in (x.get("oka"), szul.get(i.split("/")[0])) if o in S and o != i} for i, x in S.items()}
    for f in naplok.values():
        for a, b in zip(f, f[1:]): elo[b["id"]].add(a["id"])
    uto = {i: [] for i in S}
    for i, o in elo.items():
        for x in o: uto[x].append(i)
    db = {i: len(o) for i, o in elo.items()}; kulcs = lambda i: (S[i].get("mikor", ""), i)
    k, ki, kesz = [kulcs(i) for i in S if not db[i]], [], set(); heapq.heapify(k)
    while len(ki) < len(S):
        if not k: heapq.heappush(k, min(kulcs(i) for i in S if i not in kesz))     # körbe mutató okok: az óra dönt
        i = heapq.heappop(k)[1]
        if i in kesz: continue
        kesz.add(i); ki.append(S[i])
        for x in uto[i]:
            db[x] -= 1
            if not db[x]: heapq.heappush(k, kulcs(x))
    return ki


URES = tempfile.gettempdir()
class HivasHiba(Exception):
    def __init__(s, mi, ar=0.0): super().__init__(mi); s.ar = ar

def claude_hivo(m, rendszer, uzenet):
    """A gépen bejelentkezett claude parancs, eszközök nélkül. Az ár a parancs listaáras becslése."""
    korny = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    r = subprocess.run(["claude", "-p", "--model", m["modell"], "--system-prompt", rendszer, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
                        "--no-session-persistence", "--output-format", "json"], input=uzenet, capture_output=True, text=True, cwd=URES, env=korny, timeout=240)
    try: j = json.loads(r.stdout)
    except ValueError: raise HivasHiba(f"olvashatatlan válasz: {(r.stdout + r.stderr)[:300]}")
    if j.get("is_error"): raise HivasHiba(str(j.get("result"))[:300], float(j.get("total_cost_usd") or 0))
    return (j.get("result") or "").strip(), float(j.get("total_cost_usd") or 0)

def openrouter_hivo(m, rendszer, uzenet):
    """Egy közös kulcs, a környezetből (OPENROUTER_API_KEY). A lakó soha nem látja.
    Ingyenes modellnél a kérés 0 dolláros felső árat küld, hogy egy elírt név se költhessen. Túlterhelésnél vár, és legfeljebb négyszer próbálja."""
    t = {"model": m["modell"], "max_tokens": m.get("max_token", 800), "usage": {"include": True},
         "messages": [{"role": "system", "content": rendszer}, {"role": "user", "content": uzenet}]}
    if m.get("ingyenes"): t["provider"] = {"max_price": {"prompt": 0, "completion": 0}}
    if "reasoning" in m: t["reasoning"] = m["reasoning"]
    k = urllib.request.Request(m.get("cim", "https://openrouter.ai/api/v1") + "/chat/completions", json.dumps(t).encode(),
                               {"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"], "Content-Type": "application/json"})
    for n in range(4):
        var = 0
        try:
            with urllib.request.urlopen(k, timeout=240) as v: j = json.load(v)
            kod = (j.get("error") or {}).get("code") if "choices" not in j else 200
        except urllib.error.HTTPError as h: j, kod, var = {"error": h.read().decode(errors="replace")[:300]}, h.code, szam_e(h.headers.get("Retry-After"))
        if kod not in (429, 502, 503) or n == 3: break
        time.sleep(min(60, max(var, m.get("ujra_mp", 5) * 2 ** n)))
    if "choices" not in j: raise HivasHiba(f"{kod}: {str(j.get('error'))[:300]}")
    ar = (j.get("usage") or {}).get("cost")
    if ar is None: ar = m["foglalas"]                       # ha nem mondja meg az árát, a lefoglalt ár számít
    v = j["choices"][0]; tartalom = (v["message"].get("content") or "").strip()
    if m.get("ingyenes") and ar > 0: raise HivasHiba("az ingyenesnek jelölt modell pénzbe került", float(ar))
    if not tartalom: raise HivasHiba(f"üres válasz ({v.get('finish_reason')})", float(ar))      # nem hallgatás: a modell nem jutott el a válaszig
    return tartalom, float(ar)
def szam_e(x):
    try: return float(x)
    except (TypeError, ValueError): return 0

def ollama_hivo(m, rendszer, uzenet):
    """Modell ezen a gépen. Az ára az áram: a gép teljesítménye (`watt`, a keret.json-ból) szorozva a számolás idejével."""
    ctx, ki = m.get("num_ctx", 8192), m.get("max_token", 400)
    if len(rendszer + uzenet) / 2 > ctx - ki: raise HivasHiba("a szöveg nem biztos, hogy belefér a helyi modell ablakába")   # az Ollama különben csendben levágná az elejét
    t = json.dumps({"model": m["modell"], "stream": False, "think": False, "options": {"num_ctx": ctx, "num_predict": ki},
                    "messages": [{"role": "system", "content": rendszer}, {"role": "user", "content": uzenet}]}).encode()
    k = urllib.request.Request(m.get("cim", "http://127.0.0.1:11434") + "/api/chat", t, {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(k, timeout=600) as v: j = json.load(v)
    mp = (j.get("prompt_eval_duration", 0) + j.get("eval_duration", 0)) / 1e9
    return j["message"]["content"].strip(), m["watt"] * mp / 3.6e6 * m["usd_per_kwh"]
HIVOK = {"claude": claude_hivo, "openrouter": openrouter_hivo, "ollama": ollama_hivo}

FORMA = """Mit teszel vagy mondasz most, mint {l}? Soronként egy JSON-objektum, és semmi más: {{"szoveg": "..."}}
Amit még hozzátehetsz egy sorhoz, ha akarod:
"oka": "<a sor id-ja, amelyre felel>"
"hol": "<a hely, ha többen is írhatsz>"
"energia": {{"kinek": "...", "kwh": 0.1}}
"elme": {elmek}
"uj_lako": {{"nev": "...", "ki_o": "<ki az új lakó, és mihez ért>", "kwh": 0.5}}   (a kezdő energiáját te adod a sajátodból)
Ha most nem teszel semmit, ennyit írj: semmi"""
def semmi(s): return s.strip().strip('".').lower() in ("", "semmi")
def szam(x): return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 1e6 else 0.0


class Indito:
    """Futtatja a lakókat születésüktől halálukig. A modell csak szöveget ad vissza; minden fájlt az indító ír, a lakó jogai szerint."""
    def __init__(s, vilag, max_usd, max_hivas=40, max_perc=10, hivok=None, allapot=None):
        s.v, s.k, s.hivok = vilag, vilag.konyv, hivok or HIVOK
        s.max_e, s.max_hivas, s.max_mp = egys(max_usd), max_hivas, max_perc * 60
        s.allapot_ut = Path(allapot) if allapot else vilag.m / "allapot.json"
        s.z, s.vege, s.szalak, s.hibak = threading.RLock(), threading.Event(), {}, []
        s.hivas, s.koltve, s.lekotve, s.miert, s.gond = 0, 0, 0, None, {}
        s.B = {"szunet_mp": 10, "leghosszabb_szunet_mp": 3600, "ablak": 40, "max_lako": 6, **vilag.js("beallitas.json")}
    def leall(s, miert):
        with s.z: s.miert = s.miert or miert
        s.vege.set()
    def arlap(s):
        K = s.v.js("keret.json")
        M = {n: dict(m, foglalas=K["ingyenes_hivas_usd"] if m.get("ingyenes") else m["foglalas"]) for n, m in K["modellek"].items()}
        return K, M
    def kwh(s, e): return e / E / s.arlap()[0]["usd_per_kwh"]

    def lat(s, l): return {k: len(x) for k, x in s.v.naplok(s.v.lat_hol(l)).items()}
    def uj_dolog(s, l, latta):
        """Van-e más lakótól új sor. Aki szó szerint ismétli a saját korábbi sorát, azzal nem ébreszt fel senkit; különben két ismétlő örökké ébren tartja egymást."""
        for k, f in s.v.naplok(s.v.lat_hol(l)).items():
            if k.split("/")[1] == l: continue
            for i in range(latta.get(k, 0), len(f)):
                if "energia" in f[i] or "uj_lako" in f[i] or f[i]["szoveg"] not in {x["szoveg"] for x in f[:i]}: return True
        return False
    def latta(s, l): return next((x["latta"] for x in reversed(s.k.sorok(l)) if "latta" in x), {})
    def elme(s, l, M):
        """A lakó utoljára választott elméje, vagy a világ alapértelmezése."""
        return next((x["elme"] for x in reversed(s.k.sorok(l)) if x.get("elme") in M), s.v.js("keret.json").get("alap_elme") or next(iter(M)))

    def pillanat(s, l, elme, M, latta):
        v, helyek = s.v, s.v.lat_hol(l); K = s.arlap()[0]
        uj = {x["id"] for k, f in v.naplok(helyek).items() if not k.endswith("/" + l) for x in f[latta.get(k, 0):]}
        def egy(x):
            d = {k: x[k] for k in ("id", "oka", "szoveg") if k in x}
            if "energia" in x: d["energia"] = {"kinek": x["energia"]["kinek"], "kwh": x["energia"]["kwh"]}
            if "uj_lako" in x: d["uj_lako"] = x["uj_lako"]["nev"]
            return ("ÚJ  " if x["id"] in uj else "    ") + json.dumps(d, ensure_ascii=False)
        ossz = v.olvasat(helyek); ab = ossz[-s.B["ablak"]:]
        lent = [x for x in ossz[:-s.B["ablak"]] if x["id"] in uj]                 # ami új, de kiesne az ablakból, az is látszik
        hely = "\n".join(f"- {h}: {'írhatsz' if h in v.ir_hol(l) else 'csak nézed'}. {re.sub(r'(?s)^---.*?---', '', szoveg(v.m / 'helyek' / h / 'SKILL.md')).strip()}" for h in helyek)
        tarsak = ", ".join(x + (" (ember)" if v.ember(x) else "") for x in v.lakok() if x != l and v.el(x) and set(v.lat_hol(x)) & set(helyek)) or "senki"
        elmek = " vagy ".join(f'"{n}"' for n in M)
        return "\n".join([f"A neved: {l}. Te {l} vagy, senki más. A „{l}/” kezdetű sorok a tieid, a többit mások írták.", "Hol vagy:", hely, f"Rajtad kívül itt van: {tarsak}.",
            f"Energiád: {s.kwh(s.k.egyenleg(l)):.2f} kWh. Elméd: {elme}. Egy gondolat legfeljebb ennyibe kerül: " + ", ".join(f"{n} {m['foglalas'] / K['usd_per_kwh']:.3g} kWh" for n, m in M.items()) + ".",
            *s.gond.pop(l, []), "Ami eddig történt:", "\n".join(map(egy, lent + ab)) or "(semmi)", "", FORMA.format(l=l, elmek=elmek)])
    def rendszer(s, l):
        p = lambda n: szoveg(s.v.m / "promptok" / n)
        L0 = "\n".join(filter(None, [p("L0-gyoker.md"), p("L0-univerzum.md")]))
        return "\n\n".join(filter(None, [L0, L0 and "Ha két leírás ellentmond, a fenti, a világ törvénye az erősebb.", p("L1-szokasok.md"),
                                         *(re.sub(r"(?s)^---.*?---\s*", "", szoveg(f)) for f in sorted((s.v.m / "keszsegek").glob("*/SKILL.md"))), szoveg(s.v.m / "lakok" / l / "LAKO.md")]))

    def gondolat(s, l):
        """Egy gondolat: foglalás, hívás, elszámolás, tettek. Vissza: volt-e a lakó előtt új dolog; None: meghalt vagy leállt a világ."""
        K, M = s.arlap(); elme = s.elme(l, M); latta = s.latta(l); volt_uj = s.uj_dolog(l, latta) or not latta
        with s.z:
            if s.hivas >= s.max_hivas: s.leall("elérte a hívások korlátját"); return None
            lat = s.lat(l); uz = s.pillanat(l, elme, M, latta); n = sum("foglalas" in x for x in s.k.sorok(l)) + 1; id = f"{l}/gondolat/{n:06d}"
            # ha a választott elmére nem futja, a legolcsóbbal gondolkodik tovább; ha arra sem, vége az életének
            for e in dict.fromkeys([elme, min(M, key=lambda x: M[x]["foglalas"])]):
                f = egys(M[e]["foglalas"])
                if s.k.egyenleg(l) < f: continue
                if s.koltve + s.lekotve + f > s.max_e: s.leall("elérte a költés korlátját"); return None
                if s.k.foglal(l, f / E, id, elme=e, latta=lat): break
            else: s.k.meghal(l, "elfogyott az energiája"); return None
            s.hivas += 1; s.lekotve += f; m = dict(M[e], usd_per_kwh=K["usd_per_kwh"])
        hiba, valasz = None, ""
        try: valasz, ar = s.hivok[m["hivo"]](m, s.rendszer(l), uz)
        except Exception as h: hiba, ar = f"{l}: {type(h).__name__}: {h}", getattr(h, "ar", 0.0)
        if m.get("ingyenes") and not hiba: ar = K["ingyenes_hivas_usd"]
        k = {"hiba": hiba} if hiba else {}
        if egys(ar) > f: k["tullepes"] = (egys(ar) - f) / E                        # a hívás drágább volt a lefoglaltnál: látszódjon
        with s.z: s.k.lezar(l, id, ar, **k); s.lekotve -= f; s.koltve += egys(ar)
        if hiba: raise HivasHiba(hiba)
        s.tettek(l, id, valasz, K, M)                                             # leállás közben is: ez a gondolat már ki van fizetve
        return volt_uj

    def szol_neki(s, l, mi): s.gond.setdefault(l, []).append("Megjegyzés: " + mi)
    def tettek(s, l, gid, valasz, K, M):
        v, usd = s.v, K["usd_per_kwh"]
        for i, t in enumerate(x.strip() for x in valasz.splitlines()):
            if semmi(t) or t.startswith("```"): continue
            try: d = json.loads(t); assert isinstance(d, dict)
            except Exception: s.szol_neki(l, "az egyik sorod nem volt JSON, ezért nem történt meg."); continue
            k, id = {}, f"{gid}/{i}"; szov = d.get("szoveg") if isinstance(d.get("szoveg"), str) else ""
            if d.get("elme") in M:
                k["elme"] = d["elme"]
                if d["elme"] != s.elme(l, M):
                    with s.k.zar(l): s.k.ir(l, {"elme": d["elme"]})
            h = d.get("hol") if isinstance(d.get("hol"), str) else None
            irhat = v.ir_hol(l); h = h or (irhat[0] if irhat else None)
            if h not in irhat: s.szol_neki(l, f"ide nem írhatsz: {h}."); continue
            en, u = d.get("energia"), d.get("uj_lako")
            if isinstance(en, dict):
                kinek, kw = en.get("kinek"), szam(en.get("kwh"))
                if isinstance(kinek, str) and kinek in v.lakok() and v.el(kinek) and s.k.ad(l, kinek, kw * usd, id + "/adas"): k["energia"] = {"kinek": kinek, "kwh": kw, "mennyi": egys(kw * usd) / E}
                else: s.szol_neki(l, "az energiaadásod nem sikerült.")
            if isinstance(u, dict):
                uj, miert = s.szuletik(l, u, id, K, M)
                if uj: k["uj_lako"] = uj
                else: s.szol_neki(l, f"az új lakó nem született meg: {miert}.")
            if isinstance(d.get("oka"), str) and any(x["id"] == d["oka"] for x in v.olvasat(v.lat_hol(l))): k["oka"] = d["oka"]
            if semmi(szov) and not (k.keys() & {"energia", "uj_lako"}): continue
            v.sor(l, h, szov, **k)
            if "uj_lako" in k: s.elindit(k["uj_lako"]["nev"])
    def szuletik(s, l, u, id, K, M):
        nev, ki_o = slug(u.get("nev", "")), str(u.get("ki_o") or "")[:2000]; e = egys(szam(u.get("kwh")) * K["usd_per_kwh"]); ar = egys(K.get("szuletes_usd", 0))
        with s.z:                                                                  # egyszerre egy születés, hogy a név és a létszám biztos legyen
            if not nev or nev in s.v.lakok(): return None, "ez a név nem használható"
            if not s.v.js("jogok.json").get("_ujszulott"): return None, "ebben a világban ezt ember nem engedte meg"
            if sum(s.v.el(x) and not s.v.ember(x) for x in s.v.lakok()) >= s.B["max_lako"]: return None, "nincs több hely a világban"
            if e < min(egys(m["foglalas"]) for m in M.values()): return None, "ennyi energiából egyetlen gondolatra sem futná neki"
            if s.k.egyenleg(l) < e + ar: return None, "nincs rá elég energiád"
            if ar and not s.k.fizet(l, ar / E, id + "/szuletes", mi="születés"): return None, "nincs rá elég energiád"
            (s.v.m / "lakok" / nev).mkdir(); (s.v.m / "lakok" / nev / "LAKO.md").write_text(f"A neved: {nev}. {ki_o}\n", encoding="utf-8")
            with s.k.zar(nev): s.k.ir(nev, {"szulo": l})
            if not s.k.ad(l, nev, e / E, id + "/kezdo"): s.k.meghal(nev, "nem kapott kezdő energiát"); return None, "nincs rá elég energiád"
            s.v.elokeszit()
            return {"nev": nev, "ki_o": ki_o, "energia": e / E}, None

    def el(s, l):
        csend = hibas = 0
        try:
            while not s.vege.is_set():
                if s.k.halott(l): return
                if not s.v.lat_hol(l): s.vege.wait(1); continue                    # kikattintották: áll, amíg vissza nem kapja a jogát
                try: volt_uj = s.gondolat(l); hibas = 0
                except HivasHiba as h:
                    hibas += 1; s.hibak.append(str(h)); volt_uj = True
                    if hibas >= 3: s.leall("háromszor egymás után hibás hívás"); return
                if volt_uj is None: return
                csend = 0 if volt_uj else csend + 1; t = time.time(); latta = s.latta(l)
                while not s.vege.is_set():
                    # alapból egyre ritkábban; más új sorára visszaáll az alap szünetre
                    sz = s.B["szunet_mp"] if s.uj_dolog(l, latta) else min(s.B["szunet_mp"] * 2 ** min(csend, 30), s.B["leghosszabb_szunet_mp"])
                    if time.time() - t >= sz: break
                    s.vege.wait(min(0.5, max(0.01, sz / 10)))
        except Exception as h: s.hibak.append(f"{l}: {type(h).__name__}: {h}"); s.leall("hiba az indítóban")
    def elindit(s, l):
        with s.z:
            if l not in s.szalak: s.szalak[l] = threading.Thread(target=s.el, args=(l,), daemon=True); s.szalak[l].start()
    def allapot(s, mi):
        t = s.allapot_ut.with_suffix(".uj"); t.write_text(json.dumps(dict(allapot=mi, mikor=most(), hivas=s.hivas, koltes_usd=s.koltve / E, miert=s.miert, hibak=s.hibak), ensure_ascii=False), encoding="utf-8")
        os.replace(t, s.allapot_ut)
    def fut(s):
        with open(s.v.m / ".indito.zar", "a") as z:
            try: fcntl.flock(z, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError: raise SystemExit("ezt a világot már futtatja egy másik indító")
            s.v.elokeszit(); s.allapot("fut"); t0 = ut = time.time()
            for l in s.v.konyv.lakok(): s.k.tukor(l)
            for l in s.v.lakok():
                if not s.v.ember(l) and not s.k.halott(l): s.elindit(l)
            try:
                while any(x.is_alive() for x in list(s.szalak.values())):
                    if time.time() - t0 > s.max_mp: s.leall("letelt az idő")
                    if time.time() - ut > 5: s.allapot("fut"); ut = time.time()
                    time.sleep(0.05)
            except KeyboardInterrupt: s.leall("kézzel leállítva")
            for x in list(s.szalak.values()): x.join(250)
            s.miert = s.miert or "minden lakó élete véget ért"
            s.allapot("leallt" if s.hibak and s.miert.startswith(("három", "hiba")) else "kesz"); return s


def parancs():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a = p.add_subparsers(dest="mit", required=True)
    def al(nev, *mezok):
        x = a.add_parser(nev); x.add_argument("mappa")
        for m in mezok: x.add_argument(m)
        return x
    al("uj").add_argument("--minta", default="muhely"); al("tolt", "lako", "kwh"); al("szol", "ember", "hely", "szoveg").add_argument("--oka"); al("olvas"); al("all")
    x = al("indit"); x.add_argument("--max-usd", type=float, required=True); x.add_argument("--max-hivas", type=int, default=40); x.add_argument("--max-perc", type=float, default=10); x.add_argument("--allapot")
    a = p.parse_args()
    if a.mit == "uj":
        if Path(a.mappa).exists(): raise SystemExit("ez a mappa már létezik, nem írom felül")
        shutil.copytree(ITT / "mintak" / a.minta, a.mappa); Vilag(a.mappa).elokeszit(); print(a.mappa); return
    v = Vilag(a.mappa); arany = v.js("keret.json")["usd_per_kwh"]
    if a.mit == "tolt":
        if a.lako not in v.lakok() or not v.konyv.betolt(a.lako, float(a.kwh) * arany, "kívülről"): raise SystemExit("nem sikerült: nincs ilyen élő lakó, vagy rossz a szám")
    elif a.mit == "szol":
        if not v.ember(a.ember): raise SystemExit("így csak ember szólhat, akit a jogok.json embernek jelöl")
        d = v.sor(a.ember, a.hely, a.szoveg, oka=a.oka)
        if not d: raise SystemExit("ide nincs írási joga")
        print(d["id"])
    elif a.mit == "olvas":
        for x in v.olvasat(): print(x["id"], x["mikor"][11:19], x["szoveg"], {k: x[k] for k in ("oka", "energia", "uj_lako", "elme") if k in x} or "")
    elif a.mit == "indit":
        s = Indito(v, a.max_usd, a.max_hivas, a.max_perc, allapot=a.allapot).fut(); print(json.dumps(dict(miert=s.miert, hivas=s.hivas, koltes_usd=s.koltve / E, hibak=s.hibak), ensure_ascii=False))
    if a.mit in ("all", "tolt", "indit"):
        for l in v.lakok():
            if not v.ember(l): print(f"{l:12} {'él' if v.el(l) else 'meghalt':8} {v.konyv.egyenleg(l) / E / arany:8.3f} kWh")

if __name__ == "__main__": parancs()
