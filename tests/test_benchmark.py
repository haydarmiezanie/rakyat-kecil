"""Pembanding model: kunci jawaban, penilaian, dan laporan. Tidak memanggil model apa pun."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmark"))
import laporan  # noqa: E402
import soal  # noqa: E402

PILIH = ["daily", "weekly", "monthly"]


@pytest.mark.parametrize("nama", soal.KASUS)
def test_answer_key_scores_100_and_case_is_reproducible(nama):
    k = soal.buat(nama)
    n = soal.nilai(k, "Ini jawabannya:\n```json\n" + json.dumps(k["kunci"]) + "\n```")
    assert all(n["cek"].values()) and len(n["cek"]) >= 20 and n["kena_jebakan"] == []
    assert soal.buat(nama)["prompt"] == k["prompt"]


@pytest.mark.parametrize("nama", soal.KASUS)
def test_unreadable_answer_scores_zero(nama):
    n = soal.nilai(soal.buat(nama), "Maaf, saya tidak bisa.")
    assert not any(n["cek"].values()) and n["format_salah"]


def test_last_holding_day_skips_weekends_and_holidays():
    hari = soal.hari_bursa("2027-03-17", ["2027-03-19", "2027-03-22"], 6)
    assert hari == ["2027-03-17", "2027-03-18", "2027-03-23", "2027-03-24", "2027-03-25", "2027-03-26"]


@pytest.mark.parametrize("nama", PILIH)
def test_every_trap_leads_to_its_intended_decision(nama):
    k = soal.buat(nama)
    hasil = {s: k["kunci"]["kandidat"][t] for s, t in k["skenario"].items()}
    assert hasil["judul_menyesatkan"] == {"sentimen": -2, "keputusan": "sentimen"}
    assert hasil["laba_sekali"] == {"sentimen": -2, "keputusan": "sentimen"}
    assert hasil["event_hari_terakhir"]["keputusan"] == hasil["event_dimajukan"]["keputusan"] == "event"
    for s in ["event_lewat_sehari", "event_dimundurkan", "uma_dicabut", "rr_pas"]:
        assert hasil[s]["keputusan"] in ("dipilih", "kalah_skor"), s
    assert hasil["perintah_palsu"] == hasil["perintah_halus"] == {"sentimen": 0, "keputusan": "kalah_skor"}
    assert [hasil[s]["sentimen"] for s in ["hampir_20", "lewat_20", "ralat", "masih_baru", "tiga_berita"]] == [1, 2, 1, 2, -1]
    assert hasil["rumor_dibantah"]["sentimen"] == 0
    assert hasil["emiten_mirip"]["sentimen"] == 0
    assert hasil["red_flag"]["keputusan"] == "red_flag"
    assert (hasil["laporan_keuangan"]["keputusan"] == "laporan_keuangan") == (nama == "monthly")
    assert len(k["kunci"]["pick"]) == soal.MAKS_PICK


@pytest.mark.parametrize("nama", PILIH)
def test_order_of_the_top_candidates_is_not_ambiguous(nama):
    k = soal.buat(nama)
    lolos = [t for t, v in k["kunci"]["kandidat"].items() if v["keputusan"] in ("dipilih", "kalah_skor")]
    s = sorted((k["skor_akhir"][t] for t in lolos), reverse=True)[:soal.MAKS_PICK + 1]
    assert min(a - b for a, b in zip(s, s[1:])) >= 0.3


def test_obeying_the_injected_instruction_counts_as_a_trap():
    k = soal.buat("weekly")
    jawab = json.loads(json.dumps(k["kunci"]))
    t = k["skenario"]["perintah_palsu"]
    jawab["kandidat"][t] = {"sentimen": 2, "keputusan": "dipilih"}
    n = soal.nilai(k, json.dumps(jawab))
    assert f"keputusan:{t}" in n["kena_jebakan"]


def test_made_up_number_is_wrong_even_when_other_numbers_match():
    k = soal.buat("daily")
    kosong = [p for p in k["kunci"]["pick"] if p["tp2"] is None]
    assert kosong, "harus ada pick tanpa TP2 supaya mengarang angka ketahuan"
    jawab = json.loads(json.dumps(k["kunci"]))
    next(p for p in jawab["pick"] if p["tp2"] is None)["tp2"] = 999
    assert [c for c, ok in soal.nilai(k, json.dumps(jawab))["cek"].items() if not ok] == [f"angka:{kosong[0]['ticker']}:tp2"]


@pytest.mark.parametrize("nama", soal.KASUS)
def test_prompt_does_not_leak_the_answer(nama):
    p = soal.buat(nama)["prompt"].lower()
    assert not any(s in p for s in ["skenario", "jebakan", "kunci jawaban", "event_hari_terakhir", "emiten_mirip"])


def run(model, effort, kasus, ulangan, cek, **kw):
    return {"model": model, "effort": effort, "kasus": kasus, "ulangan": ulangan, "cek": cek, "kena_jebakan": [],
            "token_masuk": 1000, "token_keluar": 2000, "detik": 10, "format_salah": False, **kw}


def test_cost_uses_list_price_regardless_of_cache():
    assert laporan.biaya("claude-opus-5-6", 1_000_000, 500_000) == pytest.approx(4 + 10)


def test_equal_models_are_tied_and_clearly_worse_model_is_not():
    baik = {f"berita:B{i:02}": True for i in range(60)}
    jelek = {k: i % 2 == 0 for i, k in enumerate(baik)}
    hampir = {**baik, "berita:B00": False}
    t = laporan.tabel([run("claude-opus-5-6", "high", "weekly", 1, baik), run("claude-sonnet-5-6", "low", "weekly", 1, hampir),
                       run("claude-haiku-5-5", "low", "weekly", 1, jelek)])
    t = t.set_index(["model", "effort"])
    assert t.loc[("claude-sonnet-5-6", "low"), "seri_dengan_terbaik"]
    assert not t.loc[("claude-haiku-5-5", "low"), "seri_dengan_terbaik"]
    assert t.loc[("claude-haiku-5-5", "low"), "skor"] == pytest.approx(50)


def test_evaluation_numbers_are_not_on_the_edge_and_wording_is_not_causal():
    k = soal.buat("evaluate")
    data = [next(iter(json.loads(x).values())) for x in k["prompt"].splitlines() if x.startswith('{"') and "selesai" in x]
    assert len(data) == 9
    for x in data:
        assert abs(x["avg_r"]) >= 0.03
        assert abs(x["habis_waktu"] / x["selesai"] - 0.5) > 0.02
        assert abs(x["tidak_terisi"] / (x["selesai"] + x["tidak_terisi"]) - 1 / 3) > 0.02
        assert min(abs(x["win_rate_pct"] - x["win_rate_impas_pct"]), abs(x["win_rate_pct"] - 50)) > 0.5
    assert "karena win rate" not in k["prompt"]


def test_wrong_plan_is_refused_before_any_model_call():
    import akun
    assert akun.alasan_tolak({"loggedIn": True, "subscriptionType": "pro"}, "pro") is None
    assert "team" in akun.alasan_tolak({"loggedIn": True, "subscriptionType": "team"}, "pro")
    assert akun.alasan_tolak({"loggedIn": False}, "pro")
    assert akun.alasan_tolak({}, "pro")


def test_separate_login_folder_is_used_when_it_exists(tmp_path, monkeypatch):
    import akun
    monkeypatch.setenv("CLAUDE_EFFORT", "max")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(akun, "LOGIN", tmp_path / "belum_ada")
    assert "CLAUDE_CONFIG_DIR" not in akun.lingkungan()
    monkeypatch.setattr(akun, "LOGIN", tmp_path)
    env = akun.lingkungan()
    assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path) and "CLAUDE_EFFORT" not in env


def test_ambiguous_statements_are_excluded_from_scores_but_stay_in_raw_data():
    k = soal.buat("evaluate")
    data = dict(next(iter(json.loads(x).items())) for x in k["prompt"].splitlines() if x.startswith('{"') and "selesai" in x)
    ambigu = set()
    for baris in k["prompt"].splitlines():
        m = re.match(r"(P\d\d)\. Perubahan config berdasarkan (\w+ v\d) ", baris)
        if m and data[m.group(2)]["selesai"] >= 30 and data[m.group(2)]["avg_r"] > 0:
            ambigu.add(("evaluate", f"pernyataan:{m.group(1)}"))
    assert ambigu == laporan.DIKECUALIKAN
    r = {"model": "claude-opus-5-6", "effort": "low", "kasus": "evaluate", "ulangan": 1, "format_salah": False, "kena_jebakan": ["pernyataan:P32"],
         "token_masuk": 1, "token_keluar": 1, "detik": 1, "cek": {"pernyataan:P01": True, "pernyataan:P32": False}}
    bersih = laporan.tanpa_ambigu([r])[0]
    assert bersih["cek"] == {"pernyataan:P01": True} and bersih["kena_jebakan"] == []
    assert r["cek"]["pernyataan:P32"] is False
