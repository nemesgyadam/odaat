"""A szerkesztő tesztjei, modellhívás nélkül, ideiglenes mappákban:  python3 -m pytest -q test_szerkeszto.py
A mag (../mag.py) és a mintái változatlanul kellenek hozzá."""
import hashlib, http.client, json, os, shutil, sys, threading
from pathlib import Path
import pytest

ITT = Path(__file__).resolve().parent
sys.path.insert(0, str(ITT)); sys.path.insert(0, str(ITT.parent))
import mag, szerver

def J(**k): return json.dumps(k, ensure_ascii=False)
def lenyomat(m): return {str(p.relative_to(m)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(m).rglob("*")) if p.is_file()}
def csomag(w, **k):
    """Amit a lap küld mentéskor: a betöltött világ, módosítás nélkül."""
    return {"id": w["id"], "torol": [], **k,
            "szovegek": {u: {"alap": d["alap"], "fej": d["fej"], "elemek": [{a: e[a] for a in ("szoveg", "veg", "elem") if a in e} for e in d["elemek"]]} for u, d in w["szovegek"].items()},
            "json": {n: {"alap": x["alap"], "adat": x["adat"]} for n, x in w["json"].items()}}

@pytest.fixture
def hely(tmp_path, monkeypatch):
    """Ideiglenes világmappa és ideiglenes elemtár: a valódi mappákba a teszt nem ír."""
    (tmp_path / "vilagok").mkdir(); shutil.copytree(ITT / "elemtar", tmp_path / "elemtar")
    monkeypatch.setattr(szerver, "UJ_VILAGOK", tmp_path / "vilagok"); monkeypatch.setattr(szerver, "ELEMTAR", tmp_path / "elemtar")
    return tmp_path
@pytest.fixture
def muhely(hely):
    """A mag kézzel írt mintája, ideiglenes mappába másolva."""
    shutil.copytree(mag.ITT / "mintak/muhely", hely / "vilagok/muhely"); return hely / "vilagok/muhely"
def elem(id): return next(e for e in szerver.elemtar() if e["id"] == id)
def betesz(doc, id): e = elem(id); doc["elemek"].append({"szoveg": e["szoveg"], "veg": "\n", "elem": id})

# --- a kézzel írt világ
def test_kezzel_irt_vilag_megnyilik_es_valtozatlanul_ment_vissza(muhely):
    elotte = lenyomat(muhely); w = szerver.vilag_olvas("vilagok/muhely")
    assert {"promptok/L0-gyoker.md", "keszsegek/vita/SKILL.md", "helyek/muhely/SKILL.md", "lakok/bela/LAKO.md", "VILAG.md"} <= set(w["szovegek"])
    assert all(d["allapot"] == "nincs_jegyzet" for d in w["szovegek"].values()) and w["json"]["jogok.json"]["adat"]["bela"]["ir"] == ["muhely"]
    for u, d in w["szovegek"].items(): assert szerver.osszerak(d) == (muhely / u).read_text(encoding="utf-8")      # semmi nem vész el a bontásban
    assert szerver.ment(csomag(w)) == {"irt": [], "kivett": []}
    assert lenyomat(muhely) == elotte                                              # egy bájt sem változott, jegyzet sem jött létre

def test_hianyos_vilag_is_megnyilik(hely):
    v = hely / "vilagok/csupasz"; v.mkdir(); (v / "jogok.json").write_text("{}")
    w = szerver.vilag_olvas("vilagok/csupasz"); assert w["szovegek"]["promptok/L0-gyoker.md"]["elemek"] == [] and not w["json"]["keret.json"]["van"]
    szerver.ment(csomag(w)); assert lenyomat(v) == {"jogok.json": hashlib.sha256(b"{}").hexdigest()}

# --- az előnézet a mag szava
def test_az_elonezet_ugyanaz_mint_amit_a_mag_rak_ossze(muhely):
    w = szerver.vilag_olvas("vilagok/muhely"); e = szerver.elonezet({**csomag(w), "lako": "bela"})
    ind = mag.Indito(mag.Vilag(muhely), 0)
    assert e["rendszer"] == ind.rendszer("bela") and "A neved: bela." in e["rendszer"]
    K, M = ind.arlap(); assert e["pillanat"] == ind.pillanat("bela", ind.elme("bela", M), M, {})
def test_az_elonezet_a_mentetlen_allapotot_mutatja_es_nem_ir_a_vilagba(muhely):
    elotte = lenyomat(muhely); w = szerver.vilag_olvas("vilagok/muhely")
    betesz(w["szovegek"]["lakok/bela/LAKO.md"], "lako/erzekeles-es-rovidseg")
    e = szerver.elonezet({**csomag(w), "lako": "bela"})
    assert e["rendszer"].endswith(elem("lako/erzekeles-es-rovidseg")["szoveg"] + "\n") and lenyomat(muhely) == elotte
    (muhely / "konyveles").mkdir(exist_ok=True)                                    # a mag saját mappája is csak a másolatban jön létre
    szerver.ment(csomag(w)); assert mag.Indito(mag.Vilag(muhely), 0).rendszer("bela") == e["rendszer"]     # mentés után a mag pontosan ezt adja

# --- a szerkesztővel készült világ fut a magon
def test_a_szerkesztovel_keszult_vilag_fut_a_valtozatlan_magon(hely):
    id = szerver.uj_vilag({"nev": "Próba Világ"})["id"]; assert id == "vilagok/probavilag"
    w = szerver.vilag_olvas(id); S = w["szovegek"]
    uj = lambda fej="": {"alap": None, "fej": fej, "elemek": []}
    betesz(S["promptok/L0-gyoker.md"], "torveny/negy-alapszabaly"); betesz(S["promptok/L0-univerzum.md"], "univerzum/fejsor"); betesz(S["promptok/L0-univerzum.md"], "univerzum/dolgok-megmaradnak")
    betesz(S["promptok/L1-szokasok.md"], "szokas/csak-ha-uj")
    S["keszsegek/vita/SKILL.md"] = uj(elem("keszseg/vita")["fej"]); betesz(S["keszsegek/vita/SKILL.md"], "keszseg/vita")
    S["helyek/terem/SKILL.md"] = uj("---\nname: terem\ndescription: próba\n---\n"); S["helyek/terem/SKILL.md"]["elemek"].append({"szoveg": "Egy terem, ahol beszélgetni lehet.", "veg": "\n"})
    S["lakok/dora/LAKO.md"] = uj(); S["lakok/dora/LAKO.md"]["elemek"].append({"szoveg": "A neved: dora.", "veg": "\n"}); betesz(S["lakok/dora/LAKO.md"], "lako/szovegiro")
    S["lakok/emil/LAKO.md"] = uj(); S["lakok/emil/LAKO.md"]["elemek"].append({"szoveg": "A neved: emil. Sajátos, kézzel írt jellem.", "veg": "\n"})
    S["lakok/anna/LAKO.md"] = uj(); S["lakok/anna/LAKO.md"]["elemek"].append({"szoveg": "Anna, ember.", "veg": "\n"})
    w["json"]["jogok.json"]["adat"] = {"anna": {"ember": True, "ir": ["terem"]}, "dora": {"felel": "anna", "ir": ["terem"]}, "emil": {"felel": "anna", "ir": ["terem"]}}
    w["json"]["beallitas.json"]["adat"] = dict(szunet_mp=0.02, leghosszabb_szunet_mp=0.3, ablak=40, max_lako=4)
    szerver.ment(csomag(w))
    m = hely / "vilagok/probavilag"; v = mag.Vilag(m); v.elokeszit()
    for l in ("dora", "emil"): assert v.konyv.betolt(l, 1.0, "teszt")
    v.sor("anna", "terem", "Kérek egy mondatot.")
    kapott = {}
    def hivo(mod, rendszer, uz):                                                  # álmodell, ahogy a test_mag.py-ban
        l = uz.split("A neved: ")[1].split(".")[0]; kapott[l] = (rendszer, uz)
        return (J(szoveg=f"{l} mondata") if f"{l} mondata" not in uz else "semmi"), 0.0005
    s = mag.Indito(v, max_usd=1, max_hivas=8, max_perc=0.1, hivok={"claude": hivo}).fut()
    assert not s.hibak and {x["szoveg"] for x in v.olvasat()} >= {"Kérek egy mondatot.", "dora mondata", "emil mondata"}
    r = kapott["dora"][0]
    assert r == szerver.elonezet({**csomag(szerver.vilag_olvas(id)), "lako": "dora"})["rendszer"]               # a modell azt kapta, amit az előnézet mutatott
    assert r.index("Ebben a világban élsz") < r.index("Ami ég, az egyenletesen fogy") < r.index("Csak akkor szólj") < r.index("mindkét sor megmarad") < r.index("Szövegeket írsz")
    assert "Egy terem, ahol beszélgetni lehet." in kapott["dora"][1]
    for szo in ("szerkeszto", "elemtar", "sha256", "lako/szovegiro", "name: vita"): assert szo not in r and szo not in kapott["dora"][1]   # jelölő nem kerül a promptba
    # a futás után: a világ futottnak számít, a naplóhoz és a könyvhöz a szerkesztő nem ér hozzá
    tortenet = {u: h for u, h in lenyomat(m).items() if u.startswith("konyveles/") or "/naplo/" in u or u == "allapot.json"}; assert tortenet
    w = szerver.vilag_olvas(id); assert w["futott"] and w["naplos_helyek"] == ["terem"]
    w["szovegek"]["lakok/dora/LAKO.md"]["elemek"][1]["szoveg"] = "Verseket írsz."
    with pytest.raises(szerver.Hiba) as h: szerver.ment(csomag(w))
    assert h.value.k.get("futott") and "Szövegeket írsz" in (m / "lakok/dora/LAKO.md").read_text(encoding="utf-8")
    with pytest.raises(szerver.Hiba): szerver.ment(csomag(w, tudom=True, torol=["helyek/terem"]))               # naplós hely nem vehető ki
    szerver.ment(csomag(w, tudom=True)); assert "Verseket írsz" in (m / "lakok/dora/LAKO.md").read_text(encoding="utf-8")
    assert {u: h for u, h in lenyomat(m).items() if u in tortenet} == tortenet
    # másolat történet nélkül: a szövegek megvannak, a múlt nincs, és a mag futtatni tudja
    id2 = szerver.uj_vilag({"nev": "masolat", "alap": id})["id"]; m2 = hely / "vilagok/masolat"
    assert not szerver.vilag_olvas(id2)["futott"] and not [u for u in lenyomat(m2) if u.startswith("konyveles/") or "/naplo/" in u or u == "allapot.json"]
    assert (m2 / "lakok/dora/LAKO.md").read_text(encoding="utf-8") == (m / "lakok/dora/LAKO.md").read_text(encoding="utf-8")
    assert szerver.vilag_olvas(id2)["szovegek"]["lakok/dora/LAKO.md"]["elemek"][1]["elem"] == "lako/szovegiro"   # az eredet is átjött

# --- eredet és kézi módosítás
def test_az_eredet_megmarad_a_jegyzetben_es_a_promptba_nem_kerul(muhely):
    w = szerver.vilag_olvas("vilagok/muhely"); d = w["szovegek"]["lakok/bela/LAKO.md"]; betesz(d, "lako/erzekeles-es-rovidseg"); d["elemek"].append({"szoveg": "Saját mondat.", "veg": "\n"})
    assert szerver.ment(csomag(w))["irt"] == ["lakok/bela/LAKO.md"]
    assert (muhely / "lakok/bela/LAKO.md").read_text(encoding="utf-8") == "A neved: bela. Szövegeket írsz, röviden és pontosan.\n" + elem("lako/erzekeles-es-rovidseg")["szoveg"] + "\nSaját mondat.\n"
    d = szerver.vilag_olvas("vilagok/muhely")["szovegek"]["lakok/bela/LAKO.md"]
    assert d["allapot"] == "egyezik" and [e.get("elem") for e in d["elemek"]] == [None, "lako/erzekeles-es-rovidseg", None] and d["elemek"][1]["egyezik"]
    (muhely / "szerkeszto.json").rename(muhely / "eltett.json")                    # jegyzet nélkül is megnyílik, egy darab saját szövegként
    d = szerver.vilag_olvas("vilagok/muhely")["szovegek"]["lakok/bela/LAKO.md"]; assert d["allapot"] == "nincs_jegyzet" and len(d["elemek"]) == 1 and "Saját mondat." in d["elemek"][0]["szoveg"]

def test_a_kezi_modositast_eszreveszi_es_nem_irja_felul(muhely):
    w = szerver.vilag_olvas("vilagok/muhely"); betesz(w["szovegek"]["lakok/bela/LAKO.md"], "lako/erzekeles-es-rovidseg"); szerver.ment(csomag(w))
    regi = szerver.vilag_olvas("vilagok/muhely")                                    # ezt látja egy nyitva maradt lap
    f = muhely / "lakok/bela/LAKO.md"; f.write_text(f.read_text(encoding="utf-8").replace("röviden és pontosan", "hosszan és cifrán") + "Kézzel hozzáírt sor.\n", encoding="utf-8")
    kezi = f.read_text(encoding="utf-8")
    regi["szovegek"]["lakok/bela/LAKO.md"]["elemek"][0]["szoveg"] += " Még valami."
    with pytest.raises(szerver.Hiba) as h: szerver.ment(csomag(regi))               # a régi lap nem írhatja felül a kézi módosítást
    assert h.value.kod == 409 and h.value.k["utkozes"] == ["lakok/bela/LAKO.md"] and f.read_text(encoding="utf-8") == kezi
    regi2 = szerver.vilag_olvas("vilagok/muhely"); regi2["szovegek"]["lakok/bela/LAKO.md"]["alap"] = regi["szovegek"]["lakok/bela/LAKO.md"]["alap"]
    with pytest.raises(szerver.Hiba): szerver.ment(csomag(regi))                    # akkor sem, ha a lap semmit nem írt át abban a fájlban
    d = szerver.vilag_olvas("vilagok/muhely")["szovegek"]["lakok/bela/LAKO.md"]     # újratöltve: látszik, mi változott kézzel
    assert d["allapot"] == "kezzel_modositva" and szerver.osszerak(d) == kezi
    assert [(e.get("elem"), bool(e.get("kezi"))) for e in d["elemek"]] == [(None, True), ("lako/erzekeles-es-rovidseg", False), (None, True)]
    assert szerver.ment(csomag(szerver.vilag_olvas("vilagok/muhely")))["irt"] == [] and f.read_text(encoding="utf-8") == kezi
    assert szerver.vilag_olvas("vilagok/muhely")["szovegek"]["lakok/bela/LAKO.md"]["allapot"] == "egyezik"       # a mentés tudomásul vette

def test_kivetel_a_kukaba_kerul_nem_torlodik(muhely):
    w = szerver.vilag_olvas("vilagok/muhely"); del w["json"]["jogok.json"]["adat"]["cili"]; szerver.ment(csomag(w, torol=["lakok/cili", "keszsegek/vita"]))
    assert mag.Vilag(muhely).lakok() == ["anna", "bela"] and "mindkét sor megmarad" not in mag.Indito(mag.Vilag(muhely), 0).rendszer("bela")
    assert len(list(muhely.glob("kuka/*/lakok/cili/LAKO.md"))) == 1 and len(list(muhely.glob("kuka/*/keszsegek/vita/SKILL.md"))) == 1

def test_uj_elem_az_elemtarba_es_nem_ir_felul(hely):
    id = szerver.uj_elem({"fajta": "lako", "nev": "Kedves Hang", "mire": "próba", "szoveg": "Kedvesen szólsz.\n"}); assert id == "lako/kedveshang"
    e = elem(id); assert e["szoveg"] == "Kedvesen szólsz." and e["nev"] == "Kedves Hang" and "saját" in e["forras"]
    with pytest.raises(szerver.Hiba): szerver.uj_elem({"fajta": "lako", "nev": "Kedves Hang", "szoveg": "más"})
    assert elem(id)["szoveg"] == "Kedvesen szólsz."
def test_minden_elemtari_elemnek_van_forrasa_es_szovege():
    E = szerver.elemtar(); assert len(E) >= 15 and {e["fajta"] for e in E} >= {"torveny", "univerzum", "szokas", "keszseg", "hely", "lako"}
    for e in E: assert e["szoveg"].strip() and e["forras"] and e["mire"], e["id"]

# --- biztonság
@pytest.mark.parametrize("id", ["../x", "vilagok/..", "vilagok/../..", "vilagok/a/b", "/etc/passwd", "mintak/../../x", "nincs/muhely", "vilagok/.rejtett", "vilagok/", 5, None])
def test_kilogo_vilagazonositot_elutasit(muhely, id):
    with pytest.raises(szerver.Hiba): szerver.vilag_olvas(id)
    with pytest.raises(szerver.Hiba): szerver.ment({"id": id, "szovegek": {}, "json": {}})
@pytest.mark.parametrize("ut", ["../kint.md", "lakok/../../kint/LAKO.md", "/tmp/kint.md", "konyveles/bela.jsonl", "helyek/muhely/naplo/bela.jsonl", "allapot.json", "lakok/Bela/LAKO.md", "lakok/bela/emlek/x.md", "szerkeszto.json", "jogok.json", "promptok/L0-gyoker.md/../../x"])
def test_kilogo_vagy_tiltott_fajlt_nem_ir(muhely, hely, ut):
    elotte = lenyomat(hely); w = csomag(szerver.vilag_olvas("vilagok/muhely")); w["szovegek"][ut] = {"alap": None, "fej": "", "elemek": [{"szoveg": "x", "veg": "\n"}]}
    with pytest.raises(szerver.Hiba): szerver.ment(w)
    with pytest.raises(szerver.Hiba): szerver.elonezet({**w, "lako": "bela"})
    assert lenyomat(hely) == elotte
@pytest.mark.parametrize("t", ["../x", "lakok/../helyek", "konyveles", "helyek/muhely/naplo", "lakok"])
def test_kilogo_kivetelt_elutasit(muhely, hely, t):
    elotte = lenyomat(hely)
    with pytest.raises(szerver.Hiba): szerver.ment(csomag(szerver.vilag_olvas("vilagok/muhely"), torol=[t]))
    assert lenyomat(hely) == elotte
def test_kilogo_elemet_es_vilagnevet_elutasit(hely):
    for d in ({"fajta": "../x", "nev": "a", "szoveg": "b"}, {"fajta": "lako", "nev": "../..", "szoveg": "b"}, {"fajta": "lako", "nev": "a", "szoveg": " "}):
        with pytest.raises(szerver.Hiba): szerver.uj_elem(d)
    with pytest.raises(szerver.Hiba): szerver.uj_vilag({"nev": "../.."})
    assert szerver.uj_vilag({"nev": "../kint"})["id"] == "vilagok/kint" and (hely / "vilagok/kint/jogok.json").is_file()     # a névből csak betű és szám marad
    with pytest.raises(szerver.Hiba): szerver.uj_vilag({"nev": "kint"})                                                       # meglévőt nem ír felül
def test_a_minta_csak_olvashato(hely, monkeypatch):
    monkeypatch.setattr(szerver, "MAG_MAPPA", hely); shutil.copytree(mag.ITT / "mintak", hely / "mintak"); elotte = lenyomat(hely / "mintak")
    w = szerver.vilag_olvas("mintak/muhely"); assert not w["irhato"]; w["szovegek"]["lakok/bela/LAKO.md"]["elemek"][0]["szoveg"] = "más"
    with pytest.raises(szerver.Hiba) as h: szerver.ment(csomag(w))
    assert h.value.kod == 403 and lenyomat(hely / "mintak") == elotte

# --- a kiszolgáló
@pytest.fixture
def kiszolgalo(muhely):
    k = szerver.kiszolgalo(0); threading.Thread(target=k.serve_forever, daemon=True).start()
    yield k.server_address[1]
    k.shutdown(); k.server_close()
def ker(port, mod, ut, test=None, **fej):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10); c.request(mod, ut, body=test, headers=fej); r = c.getresponse(); b = r.read(); c.close(); return r.status, b
def test_csak_helyi_keres_es_csak_json(kiszolgalo):
    p = kiszolgalo; h = f"localhost:{p}"; test = json.dumps({"nev": "x"})
    assert szerver.kiszolgalo.__defaults__ == (8899,) and ker(p, "GET", "/api/allapot", Host=h)[0] == 200 and ker(p, "GET", "/", Host=f"127.0.0.1:{p}")[0] == 200
    assert ker(p, "GET", "/api/allapot", Host="gonosz.example")[0] == 403 and ker(p, "GET", "/api/allapot", Host=f"gonosz.example:{p}")[0] == 403
    assert ker(p, "GET", "/api/allapot", Host=h, Origin="http://gonosz.example")[0] == 403
    assert ker(p, "POST", "/api/uj", test, Host=h, Origin="http://gonosz.example", **{"Content-Type": "application/json"})[0] == 403
    assert ker(p, "POST", "/api/uj", test, Host=h, **{"Content-Type": "text/plain"})[0] == 415
    assert ker(p, "POST", "/api/uj", "nev=x", Host=h, **{"Content-Type": "application/x-www-form-urlencoded"})[0] == 415
    assert ker(p, "POST", "/api/uj", "[1]", Host=h, **{"Content-Type": "application/json"})[0] == 400
    assert not (szerver.UJ_VILAGOK / "x").exists()
    k, b = ker(p, "POST", "/api/uj", test, Host=h, Origin=f"http://localhost:{p}", **{"Content-Type": "application/json"}); assert k == 200 and json.loads(b)["id"] == "vilagok/x"
    assert ker(p, "GET", "/api/vilag?id=vilagok/../..", Host=h)[0] == 400 and ker(p, "GET", "/api/vilag?id=vilagok/muhely", Host=h)[0] == 200
    assert ker(p, "GET", "/../szerver.py", Host=h)[0] == 404 and ker(p, "GET", "/elemtar/lako/alpha.md", Host=h)[0] == 404

def test_helyi_modell_watt_nelkul_nem_mentheto(muhely):
    elotte = lenyomat(muhely); w = szerver.vilag_olvas("vilagok/muhely"); M = w["json"]["keret.json"]["adat"]["modellek"]
    for rossz in ({}, {"watt": 0}, {"watt": True}, {"watt": "30"}):
        M["helyi"] = {"hivo": "ollama", "modell": "qwen", "foglalas": 0.002, **rossz}
        with pytest.raises(szerver.Hiba): szerver.ment(csomag(w))
        assert lenyomat(muhely) == elotte
    M["helyi"]["watt"] = 30; assert szerver.ment(csomag(w))["irt"] == ["keret.json"]
