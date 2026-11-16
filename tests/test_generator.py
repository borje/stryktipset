import math

import pytest

from stryktipset import generator as g
from stryktipset.svenskaspel import odds_to_probs, parse_draw

PROBS = [[0.6, 0.25, 0.15]] * 7 + [[0.2, 0.3, 0.5]] * 6


def test_odds_to_probs_removes_margin():
    p = odds_to_probs([6.0, 4.35, 1.60])
    assert math.isclose(sum(p), 1.0)
    assert p[2] > p[1] > p[0]


def test_blend_weights_and_fallbacks():
    odds = [0.5, 0.3, 0.2]
    tips = [10, 0, 0]
    folket = [0.2, 0.2, 0.6]
    assert g.blend(odds, tips, folket, (1, 0, 0)) == pytest.approx(odds)
    assert g.blend(odds, None, None, (0.2, 0.8, 0)) == pytest.approx(odds)  # tips saknas -> bara odds
    only_tips = g.blend(None, tips, None, (0.5, 0.5, 0))
    assert only_tips[0] > 0.9 and only_tips[1] > 0  # utjämnat, inte omöjligt
    mixed = g.blend(odds, tips, folket, (1, 1, 1))
    assert math.isclose(sum(mixed), 1.0)
    half = g.blend(odds, None, folket, (1, 0, 1))
    assert all(math.isclose(h, (o + f) / 2) for h, o, f in zip(half, odds, folket))
    assert g.blend(odds, tips, folket, (0, 0, 0)) == odds  # allt noll -> odds
    assert g.blend(None, None, None) == [1 / 3] * 3


def test_value_tilt_favours_understreckade_signs():
    p = [0.5, 0.3, 0.2]
    folket = [0.8, 0.1, 0.1]  # 1:an överstreckad
    assert g.value_tilt(p, folket, 0) == p
    assert g.value_tilt(p, None, 1) == p
    t = g.value_tilt(p, folket, 1)
    assert math.isclose(sum(t), 1.0)
    assert t[0] < p[0] and t[1] > p[1] and t[2] > p[2]


def test_most_probable_rows_ordered_and_unique():
    rows = g.generate(PROBS, 500, "sannolik")
    assert len(rows) == len(set(rows)) == 500
    assert rows[0] == "1" * 7 + "2" * 6
    ps = [g.row_probability(r, PROBS) for r in rows]
    assert all(a >= b - 1e-15 for a, b in zip(ps, ps[1:]))


def test_sampled_rows_unique_reproducible():
    a = g.generate(PROBS, 300, "slump", seed=7)
    b = g.generate(PROBS, 300, "slump", seed=7)
    assert a == b and len(set(a)) == 300
    assert all(len(r) == 13 and set(r) <= set("1X2") for r in a)


def test_sampled_rows_fills_up_when_probs_are_spiked():
    spiked = [[0.998, 0.001, 0.001]] * 13
    rows = g.generate(spiked, 50, "slump", seed=1)
    assert len(set(rows)) == 50


def test_row_count_is_capped():
    assert len(g.generate(PROBS, 50_000, "sannolik")) == g.MAX_ROWS


def test_svenskaspel_file_format():
    txt = g.to_svenskaspel_file(["1X21X21X21X21", "2222222222222"])
    assert txt == "Stryktipset\r\nE,1,X,2,1,X,2,1,X,2,1,X,2,1\r\nE,2,2,2,2,2,2,2,2,2,2,2,2,2\r\n"


def test_parse_draw_reads_tips_and_odds():
    ev = {
        "eventNumber": 1,
        "eventDescription": "A - B",
        "odds": {"one": "2,00", "x": "3,50", "two": "4,00"},
        "svenskaFolket": {"one": "50", "x": "30", "two": "20"},
        "tioTidningarsTips": {"one": 6, "x": 3, "two": 1},
        "match": {"participants": [{"type": "home", "name": "A"}, {"type": "away", "name": "B"}],
                  "league": {"name": "L"}},
    }
    d = parse_draw({"drawNumber": 1, "drawEvents": [ev]})
    m = d["matches"][0]
    assert m["odds"] == [2.0, 3.5, 4.0]
    assert m["tips"] == [6, 3, 1]
    assert m["folket"] == [0.5, 0.3, 0.2]
    assert (m["home"], m["away"]) == ("A", "B")


def test_parse_draw_without_tips():
    ev = {"eventNumber": 1, "eventDescription": "A - B", "tioTidningarsTips": None, "odds": None}
    m = parse_draw({"drawEvents": [ev]})["matches"][0]
    assert m["tips"] is None and m["oddsProbs"] is None


@pytest.mark.parametrize("mode", ["slump", "sannolik"])
def test_api_generate_and_file(mode):
    from fastapi.testclient import TestClient

    from stryktipset.app import app

    client = TestClient(app)
    body = {
        "matches": [{"oddsProbs": p, "tips": None, "folket": [0.4, 0.3, 0.3]} for p in PROBS],
        "weights": {"odds": 70, "tips": 30, "folket": 20},
        "value": 0.5,
        "rows": 20, "mode": mode, "seed": 3,
    }
    r = client.post("/api/generate", json=body)
    assert r.status_code == 200
    rows = r.json()["rows"]
    assert len(rows) == 20
    f = client.post("/api/file", json={"rows": rows, "drawNumber": 4980})
    assert f.status_code == 200
    assert f.text.startswith("Stryktipset\r\nE,")
    assert "stryktipset_4980_20rader.txt" in f.headers["content-disposition"]
    assert client.post("/api/file", json={"rows": ["123"]}).status_code == 422


def test_restrict_and_locked_generation():
    assert g.restrict([0.5, 0.3, 0.2], "1X") == pytest.approx([0.625, 0.375, 0.0])
    assert g.restrict([0.5, 0.3, 0.2], None) == [0.5, 0.3, 0.2]
    assert g.restrict([1.0, 0.0, 0.0], "2") == [0.0, 0.0, 1.0]  # spik på ett "omöjligt" tecken
    probs = [g.restrict(p, a) for p, a in zip(PROBS, ["1", "X2", "2"] + [None] * 10)]
    assert g.possible_rows(probs) == 2 * 3**10
    for mode in ("slump", "sannolik"):
        rows = g.generate(probs, 300, mode, seed=2)
        assert all(r[0] == "1" and r[1] in "X2" and r[2] == "2" for r in rows)


def test_generate_caps_at_possible_rows():
    probs = [g.restrict(p, "1") for p in PROBS[:12]] + [g.restrict(PROBS[12], "1X")]
    for mode in ("slump", "sannolik"):
        assert sorted(g.generate(probs, 100, mode, seed=1)) == ["1" * 12 + "1", "1" * 12 + "X"]
