"""Az indítás, leállítás, energia és a nézet tesztjei. A claude parancs helyén egy álparancs áll, tehát modellhívás és költség nincs."""
import json, os, shutil, signal, stat, sys, time
from pathlib import Path
import pytest
ITT = Path(__file__).resolve().parent
sys.path.insert(0, str(ITT)); sys.path.insert(0, str(ITT.parent))
import szerver, figyelo, futtato, mag
from test_szerkeszto import csomag, hely, lenyomat, muhely, kiszolgalo, ker

@pytest.fixture
def alclaude(tmp_path, monkeypatch):
    """Álparancs: vár egy kicsit, és mindig ugyanazt a sort mondja. A futó mag csak ezt láthatja, az igazi claude nincs az útvonalán."""
    b = tmp_path / "bin"; b.mkdir(); p = b / "claude"
    (b / "valasz.json").write_text(json.dumps(dict(result=json.dumps(dict(szoveg="itt vagyok")), total_cost_usd=0.001)))
    p.write_text('#!/bin/sh\ncat > /dev/null\nsleep 0.2\ncat "$(dirname "$0")/valasz.json"\n'); p.chmod(p.stat().st_mode | stat.S_IEXEC)
    ut = os.pathsep.join([str(b), "/usr/bin", "/bin"]); monkeypatch.setattr(futtato, "korny", lambda: {**os.environ, "PATH": ut})
    for m in ("/usr/bin", "/bin"): assert not os.path.exists(f"{m}/claude"), "itt az igazi claude is elérhető volna"
    assert shutil.which("claude", path=ut) == str(p)
def hiv(ut, **d): return szerver.POST[ut]({"id": "vilagok/muhely", **d})
def megall(m, mp=10):
    t = time.time()
    while figyelo.fut_e(m): assert time.time() - t < mp; time.sleep(0.05)
def nezet(hely): return next(v for v in figyelo.adat(hely / "vilagok")["vilagok"] if v["id"] == "vilagok/muhely")

def test_energia_nelkul_nem_indul_es_senki_nem_hal_meg(muhely, hely, alclaude):
    elotte = lenyomat(muhely)
    with pytest.raises(szerver.Hiba) as h: hiv("/api/indit")
    assert "bela" in h.value.mi and "energi" in h.value.mi and lenyomat(muhely) == elotte and nezet(hely)["allapot"] == "uj"

def test_energia_indul_megall_a_korlaton_es_latszik(muhely, hely, alclaude):
    assert hiv("/api/tolt", kinek={"bela": 0.5, "cili": 0.5})["kwh"]["bela"] == pytest.approx(0.5)
    assert not szerver.futott(muhely)                                              # a betöltés még nem történet
    assert hiv("/api/szol", ember="anna", hely="muhely", szoveg="Sziasztok!")["id"] == "anna/muhely/000001"
    B = json.loads((muhely / "beallitas.json").read_text()); B["szunet_mp"] = 0.05; (muhely / "beallitas.json").write_text(json.dumps(B))
    assert hiv("/api/indit", max_hivas=4, max_perc=1)["fut"]
    megall(muhely); time.sleep(0.2); v = nezet(hely)
    assert v["allapot"] == "kesz" and v["vege"] == "korlat" and v["korlat"]["max_hivas"] == 4 and v["ember"] == ["anna"]
    assert v["konyv"]["kolt"] == pytest.approx(0.004) and sum(v["konyv"]["e"].values()) == pytest.approx(0.096) and v["arany"] == 0.1

def test_leallitas_kezzel_es_nem_indul_ketszer(muhely, hely, alclaude):
    hiv("/api/tolt", kinek={"bela": 1, "cili": 1}); hiv("/api/indit", max_hivas=100, max_perc=2)
    assert nezet(hely)["allapot"] == "fut"
    with pytest.raises(szerver.Hiba) as h: hiv("/api/indit")
    assert "már fut" in h.value.mi
    hiv("/api/leallit"); megall(muhely); time.sleep(0.2); v = nezet(hely)
    assert v["allapot"] == "kesz" and v["vege"] == "kezzel"
    with pytest.raises(szerver.Hiba): hiv("/api/leallit")

def test_idegen_folyamatot_nem_allit_le(muhely):
    import fcntl
    (muhely / "futtato.json").write_text(json.dumps({"pid": os.getpid()}))
    with open(muhely / ".indito.zar", "a") as z:
        fcntl.flock(z, fcntl.LOCK_EX)
        with pytest.raises(szerver.Hiba) as h: hiv("/api/leallit")
        assert "nem innen" in h.value.mi

@pytest.mark.parametrize("d", [{"max_usd": 0}, {"max_usd": 1.01}, {"max_usd": "1"}, {"max_usd": float("nan")}, {"max_usd": True}, {"max_hivas": 501}, {"max_hivas": 0.5}, {"max_perc": 121}, {"max_perc": -1}])
def test_rossz_korlattal_nem_indul(muhely, alclaude, d):
    hiv("/api/tolt", kinek={"bela": 1, "cili": 1})
    with pytest.raises(szerver.Hiba): hiv("/api/indit", **d)
    assert not (muhely / "futtato.json").exists()

@pytest.mark.parametrize("kinek", [{}, {"anna": 1}, {"nincs": 1}, {"bela": -1}, {"bela": 101}, {"bela": 1, "cili": 0}, {"../x": 1}])
def test_rossz_energiat_nem_konyvel(muhely, kinek):
    with pytest.raises(szerver.Hiba): hiv("/api/tolt", kinek=kinek)
    assert not list(muhely.glob("konyveles/*.jsonl"))

def test_csak_ember_szolhat_es_csak_ahol_irhat(muhely):
    for d in (dict(ember="bela", hely="muhely", szoveg="x"), dict(ember="anna", hely="../..", szoveg="x"), dict(ember="anna", hely="muhely", szoveg=" ")):
        with pytest.raises(szerver.Hiba): hiv("/api/szol", **d)
    assert not list(muhely.glob("helyek/*/naplo/*.jsonl"))

def test_openrouter_kulcs_nelkul_ertheto_uzenet(muhely, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    K = json.loads((muhely / "keret.json").read_text()); K["modellek"] = {"kicsi": {"hivo": "openrouter", "modell": "x", "foglalas": 0.001}}; (muhely / "keret.json").write_text(json.dumps(K))
    hiv("/api/tolt", kinek={"bela": 1, "cili": 1})
    with pytest.raises(szerver.Hiba) as h: hiv("/api/indit")
    assert "OPENROUTER_API_KEY" in h.value.mi

def test_minta_nem_futtathato():
    for ut in ("/api/indit", "/api/leallit", "/api/tolt", "/api/szol", "/api/akadaly"):
        with pytest.raises(szerver.Hiba) as h: szerver.POST[ut]({"id": "mintak/muhely"})
        assert h.value.kod == 403

def test_korabbi_kiserlet_latszik_nezheto_masolhato_de_nem_irhato(hely, monkeypatch, alclaude):
    er = hely / "eredmeny"; m = er / "mag-20261229-151324/muhely-1"; shutil.copytree(mag.ITT / "mintak/muhely", m); monkeypatch.setattr(figyelo, "FORRASOK", [er])
    v = mag.Vilag(m); v.konyv.betolt("bela", 0.1, "teszt"); v.konyv.fizet("bela", 0.01, "x"); v.konyv.meghal("bela", "elfogyott"); elotte = lenyomat(m)
    x = next(v for v in figyelo.adat(hely / "vilagok")["vilagok"]); id = "mag-20261229-151324/muhely-1"
    assert x["id"] == id and not x.get("sajat") and any(e["mi"] == "halál" and e["ki"] == "bela" for e in x["es"])
    w = szerver.vilag_olvas(id); assert not w["irhato"]
    for f in (lambda: szerver.ment(csomag(w)), lambda: szerver.POST["/api/indit"]({"id": id})):
        with pytest.raises(szerver.Hiba) as h: f()
        assert h.value.kod == 403
    uj = szerver.uj_vilag({"nev": "masolat", "alap": id})["id"]; assert not szerver.vilag_olvas(uj)["futott"] and lenyomat(m) == elotte
    for rossz in ("mag-20261229-151324/..", "../muhely-1", "mag-20261229-151324/nincs"):
        with pytest.raises(szerver.Hiba): szerver.vilag_ut(rossz)

def test_a_masolat_nem_viszi_a_futas_adatait(muhely, hely):
    (muhely / "futtato.json").write_text("{}"); (muhely / "futtato.log").write_text("x"); szerver.uj_vilag({"nev": "m2", "alap": "vilagok/muhely"})
    assert not list((hely / "vilagok/m2").glob("futtato*"))

def test_agensek_listaja(muhely):
    A = szerver.agensek(); assert {"bela", "cili"} <= {a["nev"] for a in A if a["vilag"] == "vilagok/muhely"} and not any(a["nev"] == "anna" for a in A)

def test_a_futtatas_is_csak_helyrol_johet(kiszolgalo):
    j = {"Content-Type": "application/json"}
    assert ker(kiszolgalo, "POST", "/api/indit", b"{}", **{**j, "Origin": "http://gonosz.hu"})[0] == 403
    assert ker(kiszolgalo, "GET", "/adat.json", **{"Host": "gonosz.hu"})[0] == 403
    assert ker(kiszolgalo, "GET", "/adat.json")[0] == 200

def test_a_lefoglalt_energia_meg_a_lakoe(muhely, hely):
    hiv("/api/tolt", kinek={"bela": 1}); K = mag.Vilag(muhely).konyv; K.foglal("bela", 0.002, "g1")
    assert nezet(hely)["konyv"]["e"]["bela"] == pytest.approx(0.1)
    K.lezar("bela", "g1", 0.001); assert nezet(hely)["konyv"]["e"]["bela"] == pytest.approx(0.099)

@pytest.mark.parametrize("mod", ["figyelmen kivul", "blokkolva"])
def test_a_leallitas_akkor_is_mukodik_ha_a_szervernel_tiltott_a_jel(muhely, hely, alclaude, mod):
    regi = signal.getsignal(signal.SIGINT); hiv("/api/tolt", kinek={"bela": 1, "cili": 1})
    try:
        if mod == "blokkolva": signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGINT])
        else: signal.signal(signal.SIGINT, signal.SIG_IGN)
        hiv("/api/indit", max_hivas=100, max_perc=0.5)
    finally: signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGINT]); signal.signal(signal.SIGINT, regi)
    hiv("/api/leallit"); megall(muhely); time.sleep(0.2); assert nezet(hely)["vege"] == "kezzel"
