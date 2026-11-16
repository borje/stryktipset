import pytest

from stryktipset import grading, reduce
from stryktipset.svenskaspel import parse_live, parse_result


@pytest.mark.parametrize(
    "allowed,guarantee,max_rows",
    [
        (["1X2"] * 4 + ["1"] * 9, 12, 9),  # perfekt ternär Hammingkod: 9 rader
        (["1X2"] * 3 + ["1X"] * 3 + ["1"] * 7, 12, 30),
        (["1X2"] * 5 + ["X2"] * 2 + ["2"] * 6, 11, 40),
        (["1X"] * 6 + ["1"] * 7, 11, 16),
    ],
)
def test_reduced_system_keeps_guarantee(allowed, guarantee, max_rows):
    rows = reduce.reduce_system(allowed, guarantee)
    assert len(rows) <= max_rows
    assert len(set(rows)) == len(rows)
    assert all(all(s in a for s, a in zip(r, allowed)) for r in rows)  # bara tillåtna tecken
    assert reduce.hamming_ok(rows, allowed, guarantee)


def test_guarantee_13_is_full_system():
    allowed = ["1X"] * 3 + ["1"] * 10
    assert len(reduce.reduce_system(allowed, 13)) == 8


def test_too_large_system_is_refused():
    with pytest.raises(reduce.SystemTooLarge):
        reduce.reduce_system(["1X2"] * 13, 11)


def test_probabilities_steer_choice_among_equals():
    allowed = ["1X"] + ["1"] * 12
    likely_x = [[0.1, 0.8, 0.1]] + [[0.6, 0.2, 0.2]] * 12
    assert reduce.reduce_system(allowed, 12, likely_x) == ["X" + "1" * 12]


def test_parse_rows_file_roundtrip():
    text = "Stryktipset\r\nE,1,X,2,1,X,2,1,X,2,1,X,2,1\r\ne,1,1,1,1,1,1,1,1,1,1,1,1,x\r\nskräp\r\n"
    assert grading.parse_rows_file(text) == ["1X21X21X21X21", "111111111111X"]


def test_grade_counts_and_winnings():
    outcomes = list("1111111111111")
    rows = ["1111111111111", "111111111111X", "11111111111XX", "XXXXXXXXXXXXX"]
    payouts = [{"correct": 13, "amount": 1000.0}, {"correct": 12, "amount": 50.0}, {"correct": 11, "amount": 0.0}]
    g = grading.grade(rows, outcomes, payouts)
    assert g["histogram"][13] == 1 and g["histogram"][12] == 1 and g["histogram"][11] == 1 and g["histogram"][0] == 1
    assert g["best"] == 13 and g["winnings"] == 1050.0 and g["stake"] == 4
    assert g["signCounts"][12] == [1, 3, 0] and g["signCounts"][11] == [2, 2, 0]


def test_grade_live_only_counts_decided_matches():
    outcomes = ["1", "X"] + [None] * 11
    g = grading.grade(["1X" + "1" * 11, "11" + "1" * 11], outcomes)
    assert g["decided"] == 2 and g["correctPerRow"] == [2, 1]


def test_parse_result_and_live():
    res = {
        "drawNumber": 1,
        "events": [{"eventNumber": 1, "eventDescription": "A - B", "outcome": "x", "outcomeScore": {"home": 1, "away": 1}}],
        "distribution": [{"winDiv": 0, "winners": 3, "amount": "14008,00", "name": "13 rätt"},
                         {"winDiv": 1, "winners": 9, "amount": "183,00", "name": "12 rätt"}],
    }
    r = parse_result(res)
    assert r["final"] and r["events"][0]["outcome"] == "X" and r["events"][0]["score"] == "1–1"
    assert r["payouts"][0] == {"correct": 13, "amount": 14008.0, "winners": 3}

    draw = {"drawNumber": 2, "drawEvents": [
        {"eventNumber": 1, "eventDescription": "A - B", "match": {"status": "Pågår", "sportEventStatus": "Live",
            "result": [{"sportEventResultType": "Current", "home": "0", "away": "2"}]}},
        {"eventNumber": 2, "eventDescription": "C - D", "match": {"status": "Inte startat", "sportEventStatus": "NotStarted", "result": []}},
    ]}
    live = parse_live(draw)
    assert not live["final"]
    assert [e["outcome"] for e in live["events"]] == ["2", None]


def test_api_garanti_mode():
    from fastapi.testclient import TestClient

    from stryktipset.app import app

    client = TestClient(app)
    matches = [{"oddsProbs": [0.5, 0.3, 0.2], "allowed": "1X2" if i < 4 else "1"} for i in range(13)]
    r = client.post("/api/generate", json={"matches": matches, "mode": "garanti", "guarantee": 12})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["rows"]) == 9 and body["fullSystemRows"] == 81
    assert body["systemChance"] == pytest.approx(0.5**9)
    too_big = client.post("/api/generate", json={"matches": [{"oddsProbs": [0.5, 0.3, 0.2]}] * 13, "mode": "garanti", "guarantee": 11})
    assert too_big.status_code == 422 and "för stort" in too_big.json()["detail"]
