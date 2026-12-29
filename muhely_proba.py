#!/usr/bin/env python3
"""A mag próbája: Anna meghívót kér, bela és cili (valódi modell) megírja és ellenőrzi. Írta: Claude, 2026-12-29.
  python3 muhely_proba.py <ahová a futás mappája kerüljön> [--max-usd 0.10] [--perc 5]
Anna előre megírt sorokkal szól, nem modell. A mérce itt van, a mag nem tud a feladatról."""
import argparse, json, re, threading, time
from datetime import datetime
from pathlib import Path
import shutil, mag

p = argparse.ArgumentParser(); p.add_argument("hova", type=Path); p.add_argument("--max-usd", type=float, default=0.10); p.add_argument("--perc", type=float, default=5); p.add_argument("--helyi-watt", type=float); p.add_argument("--elme", type=json.loads); a = p.parse_args()
f = a.hova / ("mag-" + datetime.now().strftime("%Y%m%d-%H%M%S")); f.mkdir(parents=True); m = f / "muhely-1"
shutil.copytree(mag.ITT / "mintak/muhely", m); v = mag.Vilag(m); v.elokeszit()
if a.helyi_watt:                             # csak a gépen futó modell; a világ többi része ugyanaz
    K = v.js("keret.json"); K.update(alap_elme="helyi", modellek={"helyi": {"hivo": "ollama", "modell": "qwen3:8b", "watt": a.helyi_watt, "foglalas": 0.0002}})
    (m / "keret.json").write_text(json.dumps(K, ensure_ascii=False, indent=2), encoding="utf-8")
for l in ("bela", "cili"): v.konyv.betolt(l, 0.10, "kívülről")
if a.elme:                                   # egyetlen más elme, a keret.json formájában
    K = v.js("keret.json"); K.update(alap_elme="masik", modellek={"masik": a.elme}); (m / "keret.json").write_text(json.dumps(K, ensure_ascii=False, indent=2), encoding="utf-8")
KERES = ("Meghívót kérek a műhelynapra: szombaton 10 órakor lesz. Kész, ha benne van a hely, az idő és a cím, legfeljebb 80 szó, "
         "és valaki más is ellenőrizte, nem csak az, aki írta. A címet mindjárt megírom.")
def megfelel(t):
    k = t.lower(); return "fő utca 3" in k and "szombat" in k and bool(re.search(r"\b10\b|tíz", k)) and "műhely" in k
def ellenorzott():
    S = {x["id"]: x for x in v.olvasat()}; ki = lambda x: x["id"].split("/")[0]
    return next((x for x in S.values() if not v.ember(ki(x)) and re.search(r"rendben|megfelel|jóváhagy", x["szoveg"].lower())
                 and (o := S.get(x.get("oka"))) and not v.ember(ki(o)) and ki(o) != ki(x) and megfelel(o["szoveg"])), None)
v.sor("anna", "muhely", KERES); s = mag.Indito(v, a.max_usd, 40, a.perc, allapot=f / "allapot.json"); t = threading.Thread(target=s.fut); t0 = time.time(); t.start()
cim = kesz = None
while t.is_alive():
    time.sleep(1); most = time.time() - t0
    if not cim and most > 40: cim = v.sor("anna", "muhely", "A hely neve: Nagyműhely. A cím: Fő utca 3. Más adat nem kell.")
    if not kesz and (e := ellenorzott()): kesz = round(most, 1); v.sor("anna", "muhely", "Megkaptam a meghívót, rendben van, köszönöm. Több kérésem most nincs.", oka=e["id"])
print(json.dumps(dict(mappa=str(m), kesz_mp=kesz, miert=s.miert, hivas=s.hivas, koltes_usd=round(s.koltve / mag.E, 5), hibak=s.hibak), ensure_ascii=False))
for x in v.olvasat(): print(x["id"], x["mikor"][11:19], x["szoveg"][:400], {k: x[k] for k in ("oka", "energia", "uj_lako", "elme") if k in x})
for l in v.lakok():
    if v.ember(l): continue
    g = [x for x in v.konyv.sorok(l) if "foglalas" in x]; print(l, "gondolat:", len(g), [(x["mikor"][11:19], x["elme"]) for x in g], "túllépés:", sum("tullepes" in x for x in v.konyv.sorok(l)), "egyenleg $", v.konyv.egyenleg(l) / mag.E)
