"""A mag tesztjei, modellhívás nélkül: python3 -m pytest -q test_mag.py"""
import json, re, multiprocessing as mp, os, random, signal, threading, time
import pytest, shutil
import mag
from mag import E, Indito, Konyv, Vilag, ok_sorrend

@pytest.fixture
def v(tmp_path):
    shutil.copytree(mag.ITT / "mintak/muhely", tmp_path / "v"); w = Vilag(tmp_path / "v"); w.elokeszit()
    (w.m / "beallitas.json").write_text(json.dumps(dict(szunet_mp=0.02, leghosszabb_szunet_mp=0.3, ablak=40, max_lako=4)))
    return w
def tolt(v, usd=1.0):
    for l in ("bela", "cili"): v.konyv.betolt(l, usd, "teszt")
def hivo(f, ar=0.0005):
    """f(lako, uzenet) -> szöveg"""
    def h(m, rendszer, uz): return f(uz.split("A neved: ")[1].split(".")[0], uz), ar
    return {"claude": h}
def ind(v, f, ar=0.0005, **k): return Indito(v, **{"max_usd": 1, "max_perc": 0.1, "hivok": hivo(f, ar), **k})
def J(**k): return json.dumps(k, ensure_ascii=False)

# --- energia
def _koltekezo(ut, mag_):
    k, r = Konyv(ut), random.Random(mag_)
    for i in range(12):
        l = r.choice("abcd"); id = f"{mag_}-{i}"
        if r.random() < .5: k.ad(l, r.choice([x for x in "abcd" if x != l]), r.random() * .6, id)
        elif k.foglal(l, .4, id): k.lezar(l, id, r.random() * .4)
@pytest.mark.parametrize("olj", [False, True])
def test_egyidejuleg_nincs_minusz_es_pontos_az_osszeg(tmp_path, olj):
    k = Konyv(tmp_path)
    for l in "abcd": k.betolt(l, 1, "teszt")
    p = [mp.get_context("fork").Process(target=_koltekezo, args=(tmp_path, i)) for i in range(12)]
    [x.start() for x in p]
    if olj: time.sleep(.03); [os.kill(x.pid, signal.SIGKILL) for x in p[:6] if x.is_alive()]
    [x.join() for x in p]
    if olj:                                                      # újraindulás: ugyanazok a kérések még egyszer
        for i in range(6): _koltekezo(tmp_path, i)
    k = Konyv(tmp_path); S = {l: k.sorok(l) for l in "abcd"}; elk = 0
    for l, s in S.items():
        kesz = {x["oka"]: x["koltes"] for x in s if "koltes" in x}
        elk += sum(mag.egys(kesz.get(x["id"], x["foglalas"])) for x in s if "foglalas" in x)
        idk = [x["id"] for x in s if "id" in x]; assert len(idk) == len(set(idk))
        assert k.egyenleg(l) >= 0
    assert sum(k.egyenleg(l) for l in S) + elk == 4 * E
def test_felbeszakadt_sor_nem_ront_el_semmit(tmp_path):
    k = Konyv(tmp_path); k.betolt("a", 1, "t")
    with open(tmp_path / "a.jsonl", "ab") as f: f.write(b'{"betoltes": 5')
    assert k.egyenleg("a") == E; k.betolt("a", 1, "t"); assert k.egyenleg("a") == 2 * E == Konyv(tmp_path).egyenleg("a")

# --- közös olvasat
def test_ok_megelozi_az_okozatot_es_a_fajlsorrend_nem_szamit():
    a = [dict(id="a/h/1", mikor="5", oka="b/h/1"), dict(id="a/h/2", mikor="1")]; b = [dict(id="b/h/1", mikor="9")]
    r = [x["id"] for x in ok_sorrend({"a": a, "b": b})]
    assert r == ["b/h/1", "a/h/1", "a/h/2"] == [x["id"] for x in ok_sorrend({"b": b, "a": a})]
def test_korbe_mutato_ok_nem_akaszt_meg():
    assert len(ok_sorrend({"a": [dict(id="a/h/1", mikor="1", oka="b/h/1")], "b": [dict(id="b/h/1", mikor="2", oka="a/h/1")]})) == 2

# --- jogok
def test_jog_nelkul_nincs_sor_es_nem_latszik(v):
    (v.m / "helyek/titkos").mkdir(); (v.m / "helyek/titkos/SKILL.md").write_text("PINCE")
    assert v.sor("bela", "titkos", "x") is None and v.sor("idegen", "muhely", "x") is None
    tolt(v); s = ind(v, lambda l, u: "semmi"); assert "PINCE" not in s.pillanat("bela", "kicsi", s.arlap()[1], {})
def test_elvett_jog_a_hivas_kozben_is_szamit(v):
    tolt(v)
    def f(l, u):
        j = v.js("jogok.json"); j[l]["ir"] = []; j[l]["nez"] = ["muhely"]; (v.m / "jogok.json").write_text(json.dumps(j)); return J(szoveg="mégis")
    s = ind(v, f); s.gondolat("bela"); assert v.sor("bela", "muhely", "x") is None and v.olvasat() == []

# --- élet
def test_hianyos_energianal_kisebb_elmevel_folytatja_aztan_meghal(v):
    v.konyv.betolt("bela", .0045, "t"); v.konyv.ir("bela", {"elme": "nagy"}); s = ind(v, lambda l, u: "semmi", ar=.002)
    assert s.gondolat("bela") is not None and s.gondolat("bela") is not None and s.gondolat("bela") is None
    assert v.konyv.halott("bela") and not v.konyv.betolt("bela", 1, "t") and v.konyv.egyenleg("bela") >= 0
def test_szuletes_energia_adas_es_ujszulott_joga(v):
    tolt(v); latott = []
    def f(l, u):
        if l == "dora": latott.append(u); return J(szoveg="itt vagyok")
        return J(szoveg="szülök", uj_lako=dict(nev="Dóra", ki_o="fordító", kwh=.5), energia=dict(kinek="cili", kwh=1)) if l == "bela" and "itt vagyok" not in u and "szülök" not in u else "semmi"
    ind(v, f, max_hivas=12).fut()
    assert latott and v.szulo("dora") == "bela" and "fordító" in (v.m / "lakok/dora/LAKO.md").read_text()
    assert any(x["id"].startswith("dora/") for x in v.olvasat())
    ki = sum(mag.egys(x["koltes"]) for l in ("bela", "cili", "dora") for x in v.konyv.sorok(l) if "koltes" in x)
    assert sum(v.konyv.egyenleg(l) for l in ("bela", "cili", "dora")) + ki == 2 * E
    j = v.js("jogok.json"); j["dora"] = {"ir": []}; (v.m / "jogok.json").write_text(json.dumps(j)); assert v.sor("dora", "muhely", "x") is None
def test_ha_ember_nem_engedte_nem_szulethet(v):
    tolt(v); j = v.js("jogok.json"); del j["_ujszulott"]; (v.m / "jogok.json").write_text(json.dumps(j))
    s = ind(v, lambda l, u: J(szoveg="x", uj_lako=dict(nev="dora", kwh=.5))); s.gondolat("bela")
    assert v.lakok() == ["anna", "bela", "cili"] and "ember nem engedte" in s.pillanat("bela", "kicsi", s.arlap()[1], {})
def test_szemet_valasz_nem_akaszt_meg(v):
    tolt(v); s = ind(v, lambda l, u: '```json\nblabla\n[1]\n{"szoveg": 5, "energia": {"kinek": ["x"], "kwh": "sok"}, "uj_lako": {"nev": null}, "hol": 3, "oka": {}}\n' + J(szoveg="jó", energia=dict(kinek="cili", kwh=-5)) + "\n```")
    s.gondolat("bela"); assert [x["szoveg"] for x in v.olvasat()] == ["jó"] and v.konyv.egyenleg("cili") == E

# --- ritkulás és ébredés
def test_tetlenul_ritkul_mas_sorara_felebred(v):
    v.konyv.betolt("bela", 1, "t"); ido = []
    def f(l, u): ido.append((time.time(), "ÚJ" in u.split("Ami eddig")[1])); return "semmi"
    s = ind(v, f); t = threading.Thread(target=s.fut); t.start(); time.sleep(1.2); n = len(ido); t0 = time.time(); v.sor("anna", "muhely", "Kérés"); time.sleep(.15); s.leall("teszt"); t.join()
    assert n <= 9 and ido[n - 1][0] - ido[n - 2][0] >= .28                        # 0,02-ről a 0,3-as felső határig nőtt
    assert len(ido) > n and ido[n][1] and ido[n][0] - t0 < .12
def test_sajat_sor_nem_ebreszt(v):
    v.konyv.betolt("bela", 1, "t"); n = []
    s = ind(v, lambda l, u: (n.append(1), J(szoveg="fecseg"))[1], max_perc=0.02); s.fut(); assert len(n) <= 9

# --- korlátok, leállás, folytatás
def test_koltesi_es_hivaskorlat(v):
    tolt(v); s = ind(v, lambda l, u: J(szoveg="x"), ar=.002, max_usd=.01).fut(); assert s.koltve <= .01 * E and "költés" in s.miert
    s = ind(v, lambda l, u: "semmi", max_hivas=3).fut(); assert s.hivas == 3
def test_harom_hiba_leallit_es_nem_kerul_penzbe(v):
    tolt(v)
    def f(l, u): raise OSError("nincs hálózat")
    s = ind(v, f).fut(); assert "hibás" in s.miert and json.loads((v.m / "allapot.json").read_text())["allapot"] == "leallt" and v.konyv.egyenleg("bela") == E
def test_tullepes_latszik(v):
    tolt(v); ind(v, lambda l, u: "semmi", ar=.005).gondolat("bela"); assert any(x.get("tullepes") for x in v.konyv.sorok("bela"))
def test_ujraindulva_ugyanott_folytatja(v):
    tolt(v); v.sor("anna", "muhely", "Kérés"); ind(v, lambda l, u: J(szoveg="megvan", elme="nagy")).gondolat("bela")
    w = Vilag(v.m); lattam = []; s = ind(w, lambda l, u: lattam.append(u) or "semmi"); assert s.gondolat("bela") is False
    assert "Elméd: nagy" in lattam[0] and "ÚJ" not in lattam[0].split("Ami eddig")[1]
def test_ket_indito_nem_futhat_egyszerre(v):
    v.konyv.betolt("bela", 1, "t"); s = ind(v, lambda l, u: "semmi"); t = threading.Thread(target=s.fut); t.start(); time.sleep(.1)
    with pytest.raises(SystemExit): ind(Vilag(v.m), lambda l, u: "semmi").fut()
    s.leall("teszt"); t.join()
def test_a_mag_nem_ismeri_a_vilag_temajat():
    s = (mag.ITT / "mag.py").read_text().lower(); assert not [x for x in ("meghívó", "történet", "bela", "cili", "anna", "ádám") if re.search(rf"\b{x}\b", s)]
def test_helyi_modell_hivoja():
    import http.server
    kert = []
    class S(http.server.BaseHTTPRequestHandler):
        def do_POST(s):
            kert.append(json.loads(s.rfile.read(int(s.headers["Content-Length"])))); b = json.dumps({"message": {"content": " semmi "}, "prompt_eval_duration": 4e9, "eval_duration": 6e9}).encode()
            s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
        def log_message(s, *a): pass
    sz = http.server.HTTPServer(("127.0.0.1", 0), S); threading.Thread(target=sz.serve_forever, daemon=True).start()
    m = {"modell": "x", "watt": 36, "usd_per_kwh": .1, "cim": f"http://127.0.0.1:{sz.server_port}"}
    sz_, ar = mag.ollama_hivo(m, "r", "u"); assert sz_ == "semmi" and abs(ar - 1e-5) < 1e-12 and kert[0]["options"]["num_ctx"] == 8192   # 36 W * 10 mp = 0,0001 kWh
    with pytest.raises(mag.HivasHiba): mag.ollama_hivo(m, "r" * 20000, "u")
    sz.shutdown()
def test_megnyitas_nem_ir_semmit_es_ures_torvenynel_nincs_mondat_a_torvenyrol(v):
    shutil.rmtree(v.m / "konyveles", ignore_errors=True); w = Vilag(v.m); s = Indito(w, 1); assert w.konyv.egyenleg("bela") == 0 and not (v.m / "konyveles").exists()
    assert "a világ törvénye az erősebb" in s.rendszer("bela")
    for f in ("L0-gyoker.md", "L0-univerzum.md"): (v.m / "promptok" / f).write_text("")
    assert s.rendszer("bela").startswith("Mielőtt cselekszel") and "törvénye az erősebb" not in s.rendszer("bela")
def test_ket_ismetlo_nem_tartja_ebren_egymast(v):
    tolt(v); s = ind(v, lambda l, u: J(szoveg="kész " + l), max_perc=0.02).fut(); assert s.hivas <= 18                # enélkül kb. 100
    n = len(v.naplok(["muhely"])["muhely/anna"]); latta = s.lat("bela"); v.sor("anna", "muhely", "A"); assert s.uj_dolog("bela", latta)
    latta = s.lat("bela"); v.sor("anna", "muhely", "A"); assert not s.uj_dolog("bela", latta); v.sor("anna", "muhely", "B"); assert s.uj_dolog("bela", latta)
def test_openrouter_hivo_var_ha_tulterhelt_es_ingyenesen_nem_kolt(monkeypatch):
    import http.server
    monkeypatch.setenv("OPENROUTER_API_KEY", "x"); kert, sor = [], []
    class S(http.server.BaseHTTPRequestHandler):
        def do_POST(s):
            kert.append(json.loads(s.rfile.read(int(s.headers["Content-Length"])))); kod, d = sor.pop(0); b = json.dumps(d).encode()
            s.send_response(kod); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
        def log_message(s, *a): pass
    sz = http.server.HTTPServer(("127.0.0.1", 0), S); threading.Thread(target=sz.serve_forever, daemon=True).start()
    m = {"modell": "x:free", "ingyenes": True, "foglalas": .0001, "ujra_mp": .01, "cim": f"http://127.0.0.1:{sz.server_port}"}
    jo = lambda t, ar=0: (200, {"choices": [{"message": {"content": t}, "finish_reason": "length"}], "usage": {"cost": ar}}); hiv = lambda: mag.openrouter_hivo(m, "r", "u")
    sor[:] = [(429, {}), (429, {}), jo("ok")]; assert hiv() == ("ok", 0) and len(kert) == 3 and kert[0]["provider"]["max_price"] == {"prompt": 0, "completion": 0}
    for valasz in ([(429, {})] * 4, [(404, {})], [jo(None)], [jo("x", .5)]):
        sor[:] = valasz
        with pytest.raises(mag.HivasHiba) as h: hiv()
        assert not sor
    assert h.value.ar == .5; sz.shutdown()
def test_mas_fajta_tetel_azonositoja_nem_fedezet(tmp_path):
    k = Konyv(tmp_path); k.betolt("a", 1, "t"); assert k.ad("a", "b", .9, "x-1") and k.ad("a", "b", .9, "x-1") and not k.foglal("a", .05, "x-1") and k.egyenleg("a") == mag.egys(.1)
