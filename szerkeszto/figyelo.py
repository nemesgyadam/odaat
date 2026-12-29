"""A világok áttekintése: a világmappákból kiolvassa, mi történt bennük. Csak olvas. Írta: Claude, 2026-12-29.
Kétféle hely van: saját világok (szerkeszto/vilagok/<világ>), és korábbi kísérletek (<eredmeny>/<futás>/<világ>).
Ismeretlen vagy hiányzó mező nem hiba: ami nincs a fájlban, azt a lap "nem tudni" jelzéssel mutatja."""
import fcntl, json, os, re, time
from datetime import datetime
from pathlib import Path
import mag

ITT = Path(__file__).resolve().parent
FORRASOK = [Path(p).resolve() for p in (os.environ.get("KISERLETEK") or "").split(os.pathsep) if p] or sorted((ITT.parent / "kiserletek").glob("*/eredmeny"))
SPEC = Path(os.environ.get("SPEC") or ITT.parent / "specifikacio.md")   # nem kötelező; ha nincs, a lap nem mutat nyitott kérdéseket
ELAVULT = 300  # ennyi mp csend után egy "fut" kísérlet megszakadtnak számít (egy hívás legfeljebb 240 mp)
CSOPORT = {
    "vilag-ad": ("Szaporodó lakók, a világ ad energiát", "A lakók folyamatosan futnak, és újakat hozhatnak létre. Az újszülött a világtól kap kezdő energiát."),
    "fix": ("Műhely: meghívó, egyenletes tempó", "Valódi feladat: a lakók meghívót írnak Annának. Két gondolat között mindig ugyanannyi szünet van."),
    "lassulo": ("Műhely: meghívó, lassuló tempó", "Valódi feladat: a lakók meghívót írnak Annának. Ha nincs új dolog, egyre ritkábban gondolkodnak."),
    "szulo-ad": ("Szaporodó lakók, a szülő ad energiát", "A lakók folyamatosan futnak, és újakat hozhatnak létre. Az újszülött csak a szülőjétől kaphat energiát."),
    "muhely": ("Műhely a magon", "Az első világ, amely a magon fut: Anna meghívót kér, két lakó megírja és ellenőrzi."),
}


def nyitva(sorok):
    """Amit egy éppen futó gondolatra lefoglaltak, de még nem költöttek el: ez még a lakó energiája."""
    kesz = {t.get("oka") for t in sorok if "koltes" in t}
    return sum(szam(t["foglalas"]) or 0 for t in sorok if "foglalas" in t and t.get("id") not in kesz)

def fut_e(m):
    """Fut-e most ez a világ: a mag futás közben zárva tartja az .indito.zar fájlt."""
    try:
        with open(m / ".indito.zar") as z:
            try: fcntl.flock(z, fcntl.LOCK_SH | fcntl.LOCK_NB); return False
            except OSError: return True
    except OSError: return False

def szoveg(p):
    try: return p.read_text(encoding="utf-8")
    except OSError: return ""

def js(p, alap):
    try: return json.loads(szoveg(p))
    except ValueError: return alap  # éppen írják, vagy nincs

def jsonl(p):
    ki = []
    for l in szoveg(p).splitlines():
        try: d = json.loads(l)
        except ValueError: continue  # félkész utolsó sor
        if isinstance(d, dict): ki.append(d)
    return ki

def szam(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def ido(s):
    m = re.search(r"(\d{8})-(\d{6})", s)
    return time.mktime(time.strptime("".join(m.groups()), "%Y%m%d%H%M%S")) if m else 0

def mp(s):
    try: return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError: return 0

def ok_sorrend(sorok):
    """Egy sor soha nem kerül az oka vagy a szerzője születése elé; ezen belül mikor, majd fájlsorrend."""
    szulo = {(s.get("uj_lako") or {}).get("nev"): s["id"] for s in sorok if isinstance(s.get("uj_lako"), dict)}
    ids, kesz, ki = {s["id"] for s in sorok}, set(), []
    elozo = {}
    for s in sorok:
        s["_elo"] = {x for x in (s.get("oka"), szulo.get(s["_ki"]), elozo.get(s["_ki"])) if isinstance(x, str) and x in ids and x != s["id"]}
        elozo[s["_ki"]] = s["id"]
    marad = sorted(sorok, key=lambda s: (str(s.get("mikor") or ""), s["_i"]))
    while marad:
        s = next((x for x in marad if x["_elo"] <= kesz), marad[0])
        marad.remove(s); kesz.add(s["id"]); ki.append(s)
    return ki

def sor_esemeny(s):
    e = dict(mi="sor", ki=s["_ki"], hol=s.get("hol") or s["_hol"], id=s["id"], szoveg=str(s.get("szoveg") or ""))
    if isinstance(s.get("oka"), str): e["oka"] = s["oka"]
    if s.get("mikor"): e["mikor"] = s["mikor"]
    if s.get("elme"): e["elme"] = str(s["elme"])
    en = s.get("energia")
    if isinstance(en, dict) and szam(en.get("mennyi")): e["adas"] = {"kinek": str(en.get("kinek")), "mennyi": en["mennyi"]}
    u = s.get("uj_lako")
    if isinstance(u, dict) and u.get("nev"): e["szul"] = {"nev": str(u["nev"]), "ki_o": str(u.get("ki_o") or ""), "energia": szam(u.get("energia"))}
    if e["szoveg"].strip(" .!").lower() == "semmi" and "adas" not in e and "szul" not in e: e["mi"] = "csend"  # sorba írta, hogy semmi: ez is hallgatás
    for k in ("meghivo", "ellenoriztem"):
        if isinstance(s.get(k), str) and s[k]: e[k] = s[k]
    return e

def valasz_sorok(v):
    ki = []
    for l in str(v or "").splitlines():
        try: d = json.loads(l.strip())
        except ValueError: continue
        if isinstance(d, dict) and isinstance(d.get("szoveg"), str): ki.append(d)
    return ki


def vilag(futas, mappa, kor, beall, allapot, sajat=False):
    m = re.fullmatch(r"(.+?)-(\d+)", mappa.name)
    csop, ism = (m[1], int(m[2])) if m else (mappa.name, 1)
    if sajat: csop, ism = mappa.name, None
    nev, leiras = (mappa.name, "Saját világ: innen szerkeszthető és indítható.") if sajat else CSOPORT.get(csop, (csop.replace("-", " ").capitalize(), "Ehhez a csoporthoz még nincs leírás."))
    fajlok = [p for p in mappa.rglob("*") if p.is_file()]
    friss = max((p.stat().st_mtime for p in fajlok), default=0)
    naplok, i = {}, 0
    for p in sorted(mappa.glob("helyek/*/naplo/*.jsonl")):
        for s in jsonl(p):
            i += 1
            s.update(_ki=p.stem, _hol=p.parts[-3], _i=i, id=str(s.get("id") or f"{p.stem}/{p.parts[-3]}/{i:06d}"))
            naplok.setdefault(p.stem, []).append(s)
    konyv = {p.stem: jsonl(p) for p in mappa.glob("konyveles/*.jsonl")}
    lakok = sorted({p.name for p in mappa.glob("lakok/*") if p.is_dir()} | set(naplok) | set(konyv))
    es, e, kapott = [], {}, {}
    van_e = False

    def mozog(l, x):
        e[l] = e.get(l, 0) + x
        if x > 0: kapott[l] = kapott.get(l, 0) + x
    def tesz(ev):
        if van_e: ev["e"] = {l: round(x, 5) for l, x in e.items()}; ev["kapott"] = {l: round(x, 5) for l, x in kapott.items()}
        es.append(ev)

    letrehozott = {(s.get("uj_lako") or {}).get("nev") for x in naplok.values() for s in x if isinstance(s.get("uj_lako"), dict)}
    ember = [l for l in lakok if konyv and l not in konyv and l not in letrehozott]  # naplója van, energiája nincs: nem modell
    jogok = js(mappa / "jogok.json", None)
    if isinstance(jogok, dict): ember = [l for l in lakok if isinstance(jogok.get(l), dict) and jogok[l].get("ember")]
    lepesek = (kor or {}).get("lepesek")
    if lepesek and not konyv:  # lezárt világ: a gondolatok sorrendje és ára is megvan
        van_e = True
        elet = "esemenyek" in kor
        sorban = {l: iter(ok_sorrend(list(s))) for l, s in naplok.items()}
        if elet: mozog("alpha", szam(beall.get("alpha_energia")) or 0)
        halalok = sorted((h for h in kor.get("esemenyek") or [] if h.get("mi") == "halál"), key=lambda h: szam(h.get("t")) or 0)
        for lp in lepesek:
            while halalok and (szam(halalok[0].get("t")) or 0) < (szam(lp.get("t")) or 0): tesz(dict(mi="halál", ki=halalok.pop(0).get("ki")))
            l = lp.get("ki", "alpha")
            if not elet and l not in e and szam(lp.get("egyenleg")) is not None: mozog(l, lp["egyenleg"])
            if lp.get("vege"): tesz(dict(mi="halál", ki=l)); continue
            ar = szam(lp.get("ar")) or 0; mozog(l, -ar)
            nyers = valasz_sorok(lp.get("valasz")); db = lp["uj_sor"] if "uj_sor" in lp else len(nyers)
            for k in range(db):
                s = next(sorban.get(l, iter(())), None)
                if s is None: break
                ev = sor_esemeny(s)
                if k == 0: ev["ar"] = ar
                if "adas" in ev: mozog(l, -ev["adas"]["mennyi"]); mozog(ev["adas"]["kinek"], ev["adas"]["mennyi"])
                if "szul" in ev:
                    u = nyers[k].get("uj_lako") if k < len(nyers) else None
                    aj = ev["szul"]["energia"] if ev["szul"]["energia"] is not None else szam((u or {}).get("energia") if isinstance(u, dict) else None)
                    aj = max(aj or 0, 0); ev["szul"]["energia"] = aj; n = ev["szul"]["nev"]
                    mozog(l, -aj - (szam(beall.get("szuletes_ara")) or 0)); mozog(n, aj)
                    if csop == "vilag-ad": mozog(n, szam(beall.get("ujszulott_energia")) or 0)
                tesz(ev)
            if not db: tesz(dict(mi="csend", ki=l, ar=ar))
        for h in halalok: tesz(dict(mi="halál", ki=h.get("ki")))
        veg = kor.get("vegso_egyenleg") or {l: x.get("energia") for l, x in (kor.get("lakok") or {}).items()} if isinstance(kor.get("lakok", {}), dict) else {}
        if any(szam(x) is not None and abs(e.get(l, 0) - x) > 2e-4 for l, x in (veg or {}).items()):
            for ev in es: ev.pop("e", None); ev.pop("kapott", None)  # nem jön ki a számla: inkább ne mutassunk rosszat
            es and es[-1].update(e={l: x for l, x in veg.items() if szam(x) is not None})
    else:  # futó vagy félbemaradt világ: a naplóból és a könyvelésből
        rang = {str(x.get("id")): n for n, x in enumerate((kor or {}).get("naplo") or []) if isinstance(x, dict)}
        for l, x in naplok.items():
            for n, s in enumerate(x):  # azonos másodpercnél: a lezárt futás összefésült naplója dönt, addig az ember nyitó kérése az első
                s["_i"] = rang.get(s["id"], -1 if n == 0 and l in ember else s["_i"])
        sorok = ok_sorrend([s for x in naplok.values() for s in x])
        van_e = bool(konyv)
        tetel = [(str(t.get("mikor") or ""), 0, dict(t, _ki=l)) for l, x in konyv.items() for t in x]
        if van_e and all(s.get("mikor") for s in sorok) and all(t[0] for t in tetel):
            # az idő csak a könyvelést illeszti a sorokhoz; a sorok ok-okozati rendje marad
            tetel.sort(key=lambda t: t[0]); utolso = {}
            def konyvel(t):
                l = t["_ki"]
                for k, jel in (("betoltes", 1), ("kapas", 1), ("koltes", -1), ("adas", -1)):
                    v = t.get(k); v = v.get("mennyi") if isinstance(v, dict) else v
                    if szam(v) is None: v = t.get("mennyi") if k == t.get("mi") else None
                    if szam(v) is not None:
                        mozog(l, jel * v)
                        if k == "koltes": return v
            def lezar(l):
                if l in utolso: ar, _, mk = utolso.pop(l); tesz(dict(mi="csend", ki=l, ar=ar, mikor=mk))
            for n, s in enumerate(sorok):
                while tetel and tetel[0][0] <= s["mikor"]:
                    t = tetel.pop(0)[2]
                    if "koltes" in t: lezar(t["_ki"])
                    ar = konyvel(t)
                    if ar is not None: utolso[t["_ki"]] = (ar, mp(t["mikor"]), t["mikor"])
                for l, (_, mi, _) in list(utolso.items()):  # fizetett, de 2 mp-en belül nem írt sort: hallgatott
                    if mi + 2 < mp(s["mikor"]) and not any(x["_ki"] == l and mi - 1 <= mp(x["mikor"]) <= mi + 2 for x in sorok[n:]): lezar(l)
                ev = sor_esemeny(s)
                if s["_ki"] in utolso: ev["ar"] = utolso.pop(s["_ki"])[0]
                tesz(ev)
            for t in tetel:
                if "koltes" in t[2]: lezar(t[2]["_ki"])
                ar = konyvel(t[2])
                if ar is not None: utolso[t[2]["_ki"]] = (ar, 0, t[2]["mikor"])
            for l in list(utolso): lezar(l)
        else:
            van_e = False
            for s in sorok: tesz(sor_esemeny(s))

    if konyv:  # a halált csak a lezárás írja ki: a lakó utolsó eseménye után áll
        for h in (kor or {}).get("esemenyek") or []:
            if h.get("mi") == "halál":
                n = max((k for k, ev in enumerate(es) if ev["ki"] == h.get("ki")), default=len(es) - 1)
                es.insert(n + 1, dict(mi="halál", ki=h.get("ki"), **{k: es[n][k] for k in ("e", "kapott", "mikor") if n >= 0 and k in es[n]}))
    for l, x in konyv.items():  # a mag a halált a lakó könyvébe írja
        h = next((t for t in x if "halal" in t), None)
        if h and not any(ev["mi"] == "halál" and ev["ki"] == l for ev in es):
            n = max((k for k, ev in enumerate(es) if ev["ki"] == l), default=len(es) - 1)
            es.insert(n + 1, dict(mi="halál", ki=l, mikor=h.get("mikor"), **{k: es[n][k] for k in ("e", "kapott") if n >= 0 and k in es[n]}))
    if lepesek and not konyv and all(szam(lp.get("t")) is not None for lp in lepesek):
        irt = [lp["t"] for lp in lepesek if valasz_sorok(lp.get("valasz"))]
        if irt:
            sorban = iter([lp["t"] for lp in lepesek for _ in range(max(1, len(valasz_sorok(lp.get("valasz")))))])
            for ev in es:
                t = next(sorban, None) if ev["mi"] != "halál" else None
                if t is not None and not ev.get("mikor"): ev.update(mikor=datetime.fromtimestamp(friss - irt[-1] + t).astimezone().isoformat(timespec="seconds"), kb=1)
    szulo = {ev["szul"]["nev"]: ev["ki"] for ev in es if "szul" in ev}
    all_ = (allapot or {}).get("allapot"); mikor = max(friss, mp((allapot or {}).get("mikor"))) if all_ == "fut" else friss
    futott = any(t.keys() & {"foglalas", "koltes"} for x in konyv.values() for t in x)
    if fut_e(mappa): el = "fut"
    elif sajat: el = "uj" if not futott and not all_ else {"kesz": "kesz", "leallt": "leallt"}.get(all_, "megszakadt")
    elif kor: el = "hiba" if kor.get("hibak") else "kesz"
    elif all_ == "leallt": el = "leallt"
    elif all_ == "kesz": el = "kesz"
    else: el = "fut" if time.time() - mikor < ELAVULT else "megszakadt"
    meghalt = {ev["ki"] for ev in es if ev["mi"] == "halál"}
    vege = None
    if el == "kesz":
        # csend: a lakók legutóbbi gondolata mind hallgatás volt
        ut = {}
        for ev in es:
            if ev["mi"] in ("sor", "csend"): ut[ev["ki"]] = ev["mi"]
        elok = [x for l, x in ut.items() if l not in meghalt and l not in ember]
        vege = "halal" if set(lakok) - set(ember) and set(lakok) - set(ember) <= meghalt else "csend" if elok and all(x == "csend" for x in elok) else "korlat"
        if vege != "halal" and any(szam((kor or {}).get(a)) and szam(beall.get(b)) and kor[a] >= beall[b] for a, b in (("hivas", "max_hivas"), ("mp", "max_mp"))): vege = "korlat"
    miert = str((allapot or {}).get("miert") or "")
    if vege and miert.startswith("kézzel"): vege = "kezzel"
    elif vege and miert.startswith(("elérte", "letelt")): vege = "korlat"
    extra = {}
    if isinstance(jogok, dict):  # a mag formátuma: az egyenleget a mag saját könyve mondja meg
        extra["mag"] = True
        try:
            K = mag.Konyv(mappa / "konyveles"); ker = js(mappa / "keret.json", {})
            extra["arany"] = szam(ker.get("usd_per_kwh")) or None
            if konyv: extra["konyv"] = dict(e={l: K.egyenleg(l) / mag.E + nyitva(konyv.get(l, [])) for l in lakok if l not in ember}, kolt=sum(szam(t.get("koltes")) or 0 for x in konyv.values() for t in x))
            extra["elmek"] = {n: dict(hivo=x.get("hivo"), modell=x.get("modell"), foglalas=ker.get("ingyenes_hivas_usd") if x.get("ingyenes") else x.get("foglalas")) for n, x in (ker.get("modellek") or {}).items()}
        except (KeyError, TypeError, ValueError, AttributeError): pass
        extra["emberir"] = {l: [h for h in jogok[l].get("ir") or [] if (mappa / "helyek" / h).is_dir()] for l in ember}
        extra["halottak"] = [l for l, x in konyv.items() if any("halal" in t for t in x)]
    if sajat: extra.update(sajat=True, korlat=js(mappa / "futtato.json", None))
    if futas.name.startswith('mag-') and ido(futas.name): extra['jel'] = time.strftime('%H:%M', time.localtime(ido(futas.name)))   # a magon futott próbák neve azonos, az idejük nem
    return dict(extra, miert=miert,id=f"{futas.name}/{mappa.name}", futas=futas.name, kezd=ido(futas.name), csoport=csop, nev=nev, leiras=leiras, ism=ism, allapot=el, vege=vege,
                hiba=[str(h)[:300] for h in (kor or allapot or {}).get("hibak") or []], friss=friss, es=es, szulo=szulo, ember=ember, feladat=(kor or {}).get("elfogadva"),
                helyek=sorted({p.name for p in mappa.glob("helyek/*") if p.is_dir()}),
                lakok={l: szoveg(mappa / f"lakok/{l}/LAKO.md") for l in lakok},
                promptok={p.stem: szoveg(p) for p in sorted(mappa.glob("promptok/*.md"))})


def kerdesek():
    """A specifikáció 11. részének [nyitott] pontjai, szó szerint; semmit nem ír hozzájuk."""
    m = re.search(r"^## 11\..*?(?=^## 12\.|\Z)", szoveg(SPEC), re.S | re.M)
    ki, cim = [], None
    for sor in (m[0] if m else "").splitlines():
        c = re.match(r"(\d+)\.\s+\*\*(.+?)\*\*", sor)
        if c: cim = (int(c[1]), c[2].strip(" ."))
        if not cim: continue
        for q in re.finditer(r"\[nyitott\](?:\*\*)?:?(?:\*\*)?\s*(.+?)(?=\. |\.$|\*\*|\[nyitott\]|$)", sor):
            t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", q[1]).replace("`", "").strip(" :.")
            if len(t) > 8 and not re.match(r"[.\s*]*Azóta eldőlt", sor[q.end():]): ki.append(dict(pont=cim[0], cim=cim[1], t=t[0].upper() + t[1:]))
    return ki

tar = {}
def futasok():
    return sorted((p for F in FORRASOK if F.is_dir() for p in F.iterdir() if p.is_dir()), key=lambda p: (ido(p.name), p.name), reverse=True)
def kiserlet_ut(futas, nev):
    """Egy korábbi kísérlet világának mappája, vagy None."""
    return next((f / nev for f in futasok() if f.name == futas and (f / nev / "jogok.json").is_file()), None)
def adat(sajatok):
    ki, ebred = [], []
    for m in (sorted(sajatok.iterdir()) if sajatok.is_dir() else []):
        if (m / "jogok.json").is_file(): ki.append(vilag(sajatok, m, None, {}, js(m / "allapot.json", None), True) | {"id": f"vilagok/{m.name}"})
    for f in futasok():
        er, al = js(f / "eredmeny.json", {}), js(f / "allapot.json", None)
        if not isinstance(er, dict): er = {}
        korok = {}
        for k in er.get("korok") or []:
            if k.get("fajta") == "A": ebred.append(dict(pontos=bool(k.get("pontos")), valasz=k.get("valasz"))); continue
            cs = {"világ ad": "vilag-ad", "szülő ad": "szulo-ad"}.get(k.get("csoport"), k.get("csoport") or "vilag")
            korok[f"{cs}-{k.get('ism')}"] = k
        for m in sorted(p for p in f.iterdir() if (p / "helyek").is_dir() or (p / "lakok").is_dir()):
            a = al or js(m / "allapot.json", None)
            kulcs = (max((p.stat().st_mtime_ns for p in m.rglob("*")), default=0), m.name in korok, json.dumps(a))
            regi = tar.get(str(m))
            if regi and regi[0] == kulcs and regi[1]["allapot"] != "fut": ki.append(regi[1]); continue
            v = vilag(f, m, korok.get(m.name), er.get("beallitas") or {}, a)
            if f.parent.name == "eredmeny" and f.parent.parent.parent.name == "kiserletek":  # sorozat: a futtatója nem ír állapotot, ezért a csend itt nem megszakadás
                v.update(koteg=f"{f.parent.parent.name}/{f.name}", id=f"{f.name}/{m.name}", nev=m.name, ism=None, leiras=f"Egy kísérletsorozat egyik világa: {f.parent.parent.name}, {f.name}.")
                if v["allapot"] == "megszakadt" and not a: v.update(allapot="kesz", vege="korlat")
            tar[str(m)] = (kulcs, v); ki.append(v)
    return dict(most=time.time(), vilagok=ki, ebredes=ebred, kerdesek=kerdesek(), tervek=js(ITT / "tervezett.json", []))
