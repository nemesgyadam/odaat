"""Világ indítása, leállítása, energia és emberi sor. Mindent a mag végez; ez csak megkérdezi a feltételeket, és elindítja. Írta: Claude, 2026-12-29.
Minden futásnak kötelező felső korlátja van: dollár, hívás és perc. A mag maga áll le, ha bármelyiket eléri."""
import json, math, os, shutil, signal, subprocess, sys, threading, time
from datetime import datetime
from pathlib import Path
import mag
from figyelo import fut_e, js

MAG = Path(mag.__file__).resolve()
ALAP = {"max_usd": 0.03, "max_hivas": 20, "max_perc": 5}
PLAFON = {"max_usd": 1.0, "max_hivas": 500, "max_perc": 120}      # ennél többet a lapról nem lehet kérni
NEVE = {"max_usd": "költség (dollár)", "max_hivas": "hívások száma", "max_perc": "idő (perc)"}
MAX_KWH = 100
ZAR = threading.Lock()
class Nem(Exception): pass
# Ha a szervert háttérből indították, a leállítás jele (SIGINT) le lehet tiltva, és ezt a világ is örökölné. Ez a pár sor visszakapcsolja, aztán a magot futtatja.
INDITO = ("import runpy, signal, sys; signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGINT]); signal.signal(signal.SIGINT, signal.default_int_handler); "
          "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')")

def korny():
    """A claude parancs akkor is meglegyen, ha a kiszolgálót nem terminálból indították."""
    k = dict(os.environ); h = Path.home()
    k["PATH"] = os.pathsep.join(filter(None, [k.get("PATH"), str(h / ".local/bin"), str(h / ".claude/local"), "/opt/homebrew/bin", "/usr/local/bin"])); return k
def jo_szam(x): return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0

def korlatok(d):
    ki = {}
    for k, alap in ALAP.items():
        x = d.get(k, alap)
        if not jo_szam(x) or x > PLAFON[k]: raise Nem(f"Hibás korlát: {NEVE[k]}. Nullánál nagyobb szám kell, legfeljebb {PLAFON[k]:g}.")
        ki[k] = int(x) if k == "max_hivas" else float(x)
    if ki["max_hivas"] < 1: raise Nem("Legalább egy hívás kell.")
    return ki

def akadaly(m):
    """Miért nem indítható most ez a világ; None, ha indítható."""
    if fut_e(m): return "Ez a világ már fut."
    v = mag.Vilag(m)
    try: _, M = mag.Indito(v, 0).arlap(); legkisebb = min(mag.egys(x["foglalas"]) for x in M.values())
    except (KeyError, TypeError, ValueError, AttributeError): return "Az árlap hiányos: legalább egy elme kell, foglalással."
    if not (m / "lakok").is_dir() or not (m / "helyek").is_dir(): return "Nincs még lakó vagy hely ebben a világban."
    elok = [l for l in v.lakok() if not v.ember(l) and not v.konyv.halott(l) and v.lat_hol(l)]
    if not elok: return "Nincs, aki gondolkodjon: legalább egy élő ügynök kell, akinek van joga egy helyhez."
    ures = [l for l in elok if v.konyv.egyenleg(l) < legkisebb]
    if ures: return "Nincs elég energiája egyetlen gondolatra sem, ezért induláskor azonnal meghalna: " + ", ".join(ures) + ". Előbb adj neki energiát."
    for n, x in M.items():
        if not x.get("modell"): return f"A(z) {n} elmének nincs modellje az árlapon."
        if x.get("hivo") not in mag.HIVOK: return f"A(z) {n} elme hívóját a mag nem ismeri: {x.get('hivo')}."
    hivok = {x["hivo"] for x in M.values()}
    if "claude" in hivok and not shutil.which("claude", path=korny()["PATH"]): return "Nem találom a claude parancsot ezen a gépen."
    if "openrouter" in hivok and not os.environ.get("OPENROUTER_API_KEY"): return "Az OpenRouter-kulcs nincs a szerver környezetében (OPENROUTER_API_KEY), ezért ez a világ innen most nem indítható."

def indit(m, d):
    k = korlatok(d)
    with ZAR:
        a = akadaly(m)
        if a: raise Nem(a)
        with open(m / "futtato.log", "wb") as log:
            p = subprocess.Popen([sys.executable, "-c", INDITO, str(MAG), "indit", str(m), "--max-usd", str(k["max_usd"]), "--max-hivas", str(k["max_hivas"]), "--max-perc", str(k["max_perc"])],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=korny(), cwd=MAG.parent)
        threading.Thread(target=p.wait, daemon=True).start()
        (m / "futtato.json").write_text(json.dumps({"pid": p.pid, "kezdte": datetime.now().astimezone().isoformat(timespec="seconds"), **k}), encoding="utf-8")
        for _ in range(100):
            if fut_e(m): return {"fut": True, **k}
            if p.poll() is not None: break
            time.sleep(0.05)
        if p.poll() not in (None, 0): raise Nem("Nem indult el: " + (m / "futtato.log").read_text(encoding="utf-8", errors="replace")[-400:].strip())
        return {"fut": p.poll() is None, **k}

def leallit(m):
    """Szól a futó magnak. A már kifizetett gondolatok még befejeződnek, utána lezárja a világot."""
    if not fut_e(m): raise Nem("Ez a világ most nem fut.")
    pid = (js(m / "futtato.json", None) or {}).get("pid")
    parancs = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout if isinstance(pid, int) and pid > 1 else ""
    if "mag.py" not in parancs or f" {m} " not in parancs + " ": raise Nem("Ezt a világot nem innen indították, ezért innen nem állítható le. A saját korlátja megállítja.")
    os.kill(pid, signal.SIGINT); return {"leall": True}

def tolt(m, d):
    v = mag.Vilag(m); kinek = d.get("kinek")
    if not isinstance(kinek, dict) or not kinek: raise Nem("Add meg, ki mennyi energiát kap.")
    arany = v.js("keret.json").get("usd_per_kwh")
    if not jo_szam(arany): raise Nem("Az árlapon nincs megadva, mennyit ér 1 kWh.")
    for l, x in kinek.items():
        if l not in v.lakok() or v.ember(l) or v.konyv.halott(l): raise Nem(f"Nem kaphat energiát: {l}. Csak élő ügynök kaphat.")
        if not jo_szam(x) or x > MAX_KWH: raise Nem(f"Hibás mennyiség: {l}. Nullánál nagyobb szám kell, legfeljebb {MAX_KWH} kWh.")
    for l, x in kinek.items(): v.konyv.betolt(l, x * arany, "kívülről")
    return {"kwh": {l: v.konyv.egyenleg(l) / mag.E / arany for l in kinek}}

def szol(m, d):
    v = mag.Vilag(m); l, h, t = d.get("ember"), d.get("hely"), d.get("szoveg")
    if not isinstance(l, str) or l not in v.lakok() or not v.ember(l): raise Nem("Csak olyan lakó nevében szólhatsz, akit a Jogoknál embernek jelöltél.")
    if not isinstance(t, str) or not t.strip() or len(t) > 20000: raise Nem("Írj be valamit (legfeljebb 20 000 jel).")
    s = v.sor(l, h, t.strip()) if isinstance(h, str) else None
    if not s: raise Nem(f"{l} ezen a helyen nem írhat.")
    return {"id": s["id"]}
