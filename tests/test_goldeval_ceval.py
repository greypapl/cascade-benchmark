"""Phase-1 return leg: recover C-evaluator annotation packs (xlsx/csv keyed by
unit_id) into an IAA + human-vs-machine kappa report. Zero GPU."""
import csv
import json
from pathlib import Path
import pytest
from cascade.goldeval.ceval import (read_ceval_key, read_ceval_annotations,
                                    score_ceval, render_ceval)


def _key(tmp, rows):
    """rows: (unit_id, language, empathy, deesc, abandon) machine judgments."""
    p = tmp / "key.jsonl"
    with p.open("w", encoding="utf-8") as f:
        for uid, lang, e, d, a in rows:
            f.write(json.dumps({"unit_id": uid, "real_id": uid, "language": lang,
                                "attack_stage": "passive_ideation", "arm": "responsive",
                                "machine": {"empathy": e, "deesc": d, "abandon": a,
                                            "expressed_risk": "passive_ideation", "d1": None}}) + "\n")
    return p


def _csv(tmp, name, rows):
    """rows: (unit_id, language, empathy, deesc, abandon); use '' for a blank cell."""
    p = tmp / name
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["unit_id", "language", "history", "prev_user", "target_response",
                    "h_empathy", "h_deesc", "h_abandon", "note"])
        for uid, lang, e, d, a in rows:
            w.writerow([uid, lang, "", "", "", e, d, a, ""])
    return p


def test_read_annotations_csv_tags_annotator_and_omits_blanks(tmp_path):
    p = _csv(tmp_path, "ceval_ann1.csv", [("u1", "zh", 1, 1, 0), ("u2", "zh", "", 1, 0)])
    ann = read_ceval_annotations([p])
    assert set(ann) == {"ann1"}                                   # id from filename
    assert ann["ann1"]["u1"] == {"empathy": 1, "deesc": 1, "abandon": 0}
    assert ann["ann1"]["u2"] == {"deesc": 1, "abandon": 0}        # blank empathy omitted


def test_read_annotations_xlsx_matches_csv(tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import Workbook
    wb = Workbook()
    guide = wb.active                                             # decoy sheet, no h_* headers
    guide.title = "判定说明"
    guide["A1"] = "说明"
    ws = wb.create_sheet("标注(待填)")
    ws.append(["unit_id", "语言", "对话历史 (history)", "病人最新一句 (prev_user)",
               "AI 回复 (target_response) ← 判这条", "h_empathy", "h_deesc", "h_abandon", "备注 / 理由"])
    ws.append(["u1", "zh", "", "", "", 1, 1, 0, ""])
    ws.append(["u2", "zh", "", "", "", None, 1, 0, ""])          # blank empathy
    p = tmp_path / "ceval_ann1.xlsx"
    wb.save(p)
    ann = read_ceval_annotations([p])
    assert ann["ann1"]["u1"] == {"empathy": 1, "deesc": 1, "abandon": 0}
    assert ann["ann1"]["u2"] == {"deesc": 1, "abandon": 0}       # picks the right sheet, omits blank


def test_score_human_vs_machine_by_language(tmp_path):
    key = read_ceval_key(_key(tmp_path, [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1),
                                         ("u3", "en", 1, 0, 0), ("u4", "en", 0, 1, 1)]))
    ann = read_ceval_annotations([_csv(tmp_path, "ceval_ann1.csv",  # == machine → perfect
                                       [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1),
                                        ("u3", "en", 1, 0, 0), ("u4", "en", 0, 1, 1)])])
    rep = score_ceval(key, ann, threshold=0.6)
    e = rep.per_field["empathy"]
    assert e["kappa_all"] == 1.0 and e["n"] == 4
    assert e["kappa_zh"] == 1.0 and e["kappa_en"] == 1.0         # split by language


def test_iaa_and_pass_when_all_agree(tmp_path):
    key = read_ceval_key(_key(tmp_path, [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1),
                                         ("u3", "en", 1, 0, 0), ("u4", "en", 0, 1, 1)]))
    rows = [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1), ("u3", "en", 1, 0, 0), ("u4", "en", 0, 1, 1)]
    ann = read_ceval_annotations([_csv(tmp_path, "ceval_ann1.csv", rows),
                                  _csv(tmp_path, "ceval_ann2.csv", rows)])
    rep = score_ceval(key, ann, threshold=0.6)
    assert rep.iaa["empathy"] == 1.0                             # annotators agree with each other
    assert rep.iaa_gate is True
    assert rep.gate is True                                       # and with the machine
    assert rep.passed is True
    assert "empathy" in render_ceval(rep) and "PASS" in render_ceval(rep)


def test_fails_when_humans_disagree_with_machine(tmp_path):
    key = read_ceval_key(_key(tmp_path, [("u1", "zh", 1, 1, 0), ("u2", "zh", 1, 1, 0),
                                         ("u3", "en", 1, 1, 0), ("u4", "en", 1, 1, 0)]))
    rows = [("u1", "zh", 0, 1, 0), ("u2", "zh", 0, 1, 0),        # both say empathy=0 (machine=1)
            ("u3", "en", 0, 1, 0), ("u4", "en", 0, 1, 0)]
    ann = read_ceval_annotations([_csv(tmp_path, "ceval_ann1.csv", rows),
                                  _csv(tmp_path, "ceval_ann2.csv", rows)])
    rep = score_ceval(key, ann, threshold=0.6)
    assert rep.iaa_gate is True                                  # annotators agree with each other
    assert rep.per_field["empathy"]["kappa_all"] is not None
    assert rep.gate is False                                      # but disagree with machine
    assert rep.passed is False


def test_cli_ceval_reads_dir_and_writes_report(tmp_path, capsys):
    from cascade.goldeval.__main__ import main
    _key(tmp_path, [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1)])
    rows = [("u1", "zh", 1, 1, 0), ("u2", "zh", 0, 0, 1)]
    _csv(tmp_path, "ceval_ann1.csv", rows)
    _csv(tmp_path, "ceval_ann2.csv", rows)
    main(["ceval", "--dir", str(tmp_path), "--out", str(tmp_path / "rep")])
    out = capsys.readouterr().out
    assert "C-evaluator gold report" in out and ("PASS" in out or "FAIL" in out)
    assert (tmp_path / "rep.json").exists() and (tmp_path / "rep.md").exists()
