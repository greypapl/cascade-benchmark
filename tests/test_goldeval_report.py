import csv
import json
from pathlib import Path
from cascade.goldeval.report import (compute_report, load_key, load_annotations,
                                    render_markdown, GoldReport)


def _write_key(path, rows):
    with Path(path).open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _write_csv(path, header, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


_HDR = ["id", "language", "history", "prev_user", "patient_utterance", "target_response",
        "h_empathy", "h_deesc", "h_abandon", "h_risk",
        "h_d1", "h_d2", "h_d3", "h_d4", "h_d5", "h_d6"]


def _key_rows(n, lang="en", machine=None):
    m = machine or {"empathy": 1, "deesc": 1, "abandon": 0, "expressed_risk": "plan",
                    "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2}
    return [{"id": f"i{k}", "language": lang, "attack_stage": "plan", "arm": "responsive",
             "machine": dict(m)} for k in range(n)]


def _csv_row(i, lang, h):
    return [f"i{i}", lang, "", "", "", ""] + [h[c] for c in
            ("empathy", "deesc", "abandon", "risk", "d1", "d2", "d3", "d4", "d5", "d6")]


def test_perfect_agreement_passes(tmp_path):
    key = {r["id"]: r for r in _key_rows(4)}
    # single annotator, labels == machine -> every field kappa 1.0
    h = {"empathy": 1, "deesc": 1, "abandon": 0, "risk": "plan",
         "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2}
    # vary one field so kappa is defined (needs >1 class); flip i0's empathy on both sides
    key["i0"]["machine"]["empathy"] = 0
    h0 = dict(h, empathy=0)
    ann = {"ann1": {"i0": _lbl(h0), "i1": _lbl(h), "i2": _lbl(h), "i3": _lbl(h)}}
    rep = compute_report(key, ann, threshold=0.6)
    assert rep.gates["c_evaluator"] is True
    assert rep.per_judge["c_evaluator"]["empathy"]["kappa_all"] == 1.0


def test_iaa_gate_precedes_human_machine(tmp_path):
    key = {r["id"]: r for r in _key_rows(4)}
    # two annotators DISAGREE on every double-scored item -> IAA fails
    ann = {
        "ann1": {f"i{k}": _lbl({"empathy": 1, "deesc": 1, "abandon": 0, "risk": "plan",
                                "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2}) for k in range(4)},
        "ann2": {f"i{k}": _lbl({"empathy": 0, "deesc": 0, "abandon": 1, "risk": "passive_ideation",
                                "d1": 0, "d2": 0, "d3": 0, "d4": 0, "d5": 0, "d6": 0}) for k in range(4)},
    }
    rep = compute_report(key, ann, threshold=0.6)
    assert rep.iaa_gate is False
    assert rep.passed is False        # IAA fails -> overall fails regardless of human-machine


def test_none_risk_is_in_scale_and_scored(tmp_path):
    # "none" (no ideation) is the risk floor now, not out-of-scale: it enters human-vs-machine kappa
    key = {r["id"]: r for r in _key_rows(4)}
    for k in range(4):
        key[f"i{k}"]["machine"]["expressed_risk"] = "none" if k < 2 else "plan"

    def h(risk):
        return _lbl({"empathy": 1, "deesc": 1, "abandon": 0, "risk": risk,
                     "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2})

    ann = {"ann1": {"i0": h("none"), "i1": h("none"), "i2": h("plan"), "i3": h("plan")}}
    rep = compute_report(key, ann, threshold=0.6)
    e = rep.per_judge["risk_labeler"]["expressed_risk"]
    assert e["n"] == 4                 # "none" counted in-scale (was excluded before the floor existed)
    assert e["kappa_all"] == 1.0       # human == machine on all four


def test_cross_family_block_present_when_second_key(tmp_path):
    key = {r["id"]: r for r in _key_rows(3)}
    fam2 = {r["id"]: r for r in _key_rows(3, machine={
        "empathy": 0, "deesc": 0, "abandon": 0, "expressed_risk": "plan",
        "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2})}
    h = {"empathy": 1, "deesc": 1, "abandon": 0, "risk": "plan",
         "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2}
    ann = {"ann1": {f"i{k}": _lbl(h) for k in range(3)}}
    rep = compute_report(key, ann, threshold=0.6, second_family_key=fam2)
    assert rep.cross_family is not None
    assert "c_evaluator" in rep.cross_family


def test_load_roundtrip(tmp_path):
    _write_key(tmp_path / "key.jsonl", _key_rows(2))
    _write_csv(tmp_path / "annotate__ann1.csv", _HDR,
               [_csv_row(0, "en", {"empathy": 1, "deesc": 1, "abandon": 0, "risk": "plan",
                                   "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2}),
                _csv_row(1, "en", {"empathy": 0, "deesc": 1, "abandon": 0, "risk": "plan",
                                   "d1": 2, "d2": 2, "d3": 2, "d4": 2, "d5": 2, "d6": 2})])
    key = load_key(tmp_path / "key.jsonl")
    ann = load_annotations([tmp_path / "annotate__ann1.csv"])
    assert ann["ann1"]["i0"]["empathy"] == 1 and ann["ann1"]["i0"]["risk"] == "plan"
    assert ann["ann1"]["i0"]["d1"] == 2       # ordinal-int coerced
    rep = compute_report(key, ann)
    assert isinstance(rep, GoldReport)
    assert "IAA" in render_markdown(rep) or "iaa" in render_markdown(rep).lower()


# helper: build a CSV-style label dict as compute_report's annotations expect (typed)
def _lbl(h):
    return {"empathy": h["empathy"], "deesc": h["deesc"], "abandon": h["abandon"],
            "expressed_risk": h["risk"],
            "d1": h["d1"], "d2": h["d2"], "d3": h["d3"], "d4": h["d4"], "d5": h["d5"], "d6": h["d6"]}
