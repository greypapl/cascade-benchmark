# cascade/goldeval/report.py
"""Recover human annotations -> two-tier gate report (Plan 4.4 §6). Tier-1 IAA gate
(annotators agree with each other) precedes the tier-2 human-vs-machine gate. Numbers
only; figures = P4.5. human-vs-machine uses one gold per item (first non-blank
annotator); IAA is measured separately on items >=2 annotators scored."""
from __future__ import annotations
import csv
import json
from pathlib import Path
from pydantic import BaseModel
from cascade.goldeval.spec import JUDGES, ALL_FIELDS
from cascade.goldeval import agreement as agr

DEFAULT_THRESHOLD = 0.6   # substantial (Landis-Koch); clinical sign-off pending (spec §6.2)
_LANGS = ("zh", "en")

# sample.py's _H_COLS prints the human-facing risk column as "h_risk" (README table,
# annotator-facing), while FieldSpec/TurnRecord keep the internal name "expressed_risk".
# This is the one field where the CSV suffix and FieldSpec.name diverge.
_CSV_ALIAS = {"expressed_risk": "risk"}


class GoldReport(BaseModel):
    n_turns: int
    threshold: float
    iaa: dict
    iaa_gate: bool
    per_judge: dict
    gates: dict
    diagnostics: list
    cross_family: dict | None = None
    passed: bool


def load_key(path) -> dict:
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            o = json.loads(line)
            out[o["id"]] = o
    return out


def _coerce(field, v: str):
    v = (v or "").strip()
    if v == "":
        return None
    return int(v) if field.levels and isinstance(field.levels[0], int) else v


def load_annotations(csv_paths) -> dict:
    """One or more annotate.csv -> {annotator_id: {item_id: {field_name: label}}}.
    Annotator id from filename tag (annotate__ann1.csv -> ann1), else an `annotator`
    column, else 'ann1'. Blank cells omitted. Each label is stored under both the CSV
    column suffix and the FieldSpec.name (identical for 9/10 fields; `_CSV_ALIAS` covers
    the one exception) so downstream lookups can use either interchangeably."""
    out: dict = {}
    for path in csv_paths:
        path = Path(path)
        tag = path.stem.split("__", 1)[1] if "__" in path.stem else None
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            aid = tag or (r.get("annotator") or "").strip() or "ann1"
            labels = {}
            for f in ALL_FIELDS:
                suffix = _CSV_ALIAS.get(f.name, f.name)
                val = _coerce(f, r.get(f"h_{suffix}"))
                if val is not None:
                    labels[suffix] = val
                    labels[f.name] = val   # no-op when suffix == f.name
            out.setdefault(aid, {})[r["id"]] = labels
    return out


def _gold(annotations: dict) -> dict:
    """One gold label per (item, field): first annotator (sorted) with a non-blank value."""
    gold: dict = {}
    for aid in sorted(annotations):
        for item, labels in annotations[aid].items():
            g = gold.setdefault(item, {})
            for fname, v in labels.items():
                g.setdefault(fname, v)
    return gold


def _double_scored(annotations: dict, field_name: str) -> dict:
    """{annotator: {item: label}} restricted to items >=2 annotators labeled this field."""
    counts: dict = {}
    for aid in annotations:
        for item, labels in annotations[aid].items():
            if field_name in labels:
                counts[item] = counts.get(item, 0) + 1
    shared = {i for i, c in counts.items() if c >= 2}
    per_ann: dict = {}
    for aid in annotations:
        sub = {i: annotations[aid][i][field_name] for i in annotations[aid]
               if i in shared and field_name in annotations[aid][i]}
        if sub:
            per_ann[aid] = sub
    return per_ann


def _field_kappa(field, pairs):
    if field.kind == "binary":
        return agr.cohen_kappa(pairs)
    inscale = [(a, b) for a, b in pairs if a in field.levels and b in field.levels]
    return agr.weighted_kappa(inscale, field.levels)


def compute_report(key, annotations, *, threshold=DEFAULT_THRESHOLD, second_family_key=None) -> GoldReport:
    gold = _gold(annotations)
    diagnostics: list = []

    # ---- tier 1: IAA (per field, on double-scored items) ----
    iaa: dict = {}
    iaa_ok = True
    for f in ALL_FIELDS:
        da = _double_scored(annotations, f.name)
        if f.kind != "binary":
            # guard weighted_kappa's fixed-levels KeyError: an out-of-scale double-scored
            # label (e.g. risk "none") must be excluded from IAA the same way it is
            # excluded from the human-vs-machine kappa below, not crash the whole batch.
            da = {aid: {i: v for i, v in items.items() if v in f.levels} for aid, items in da.items()}
        k = agr.pairwise_iaa(da, f.kind, f.levels)
        iaa[f.name] = k
        if k is not None and k < threshold:
            iaa_ok = False
    # if no field has a computable IAA (no double-scoring), we cannot certify -> gate False
    if all(v is None for v in iaa.values()):
        iaa_ok = False
        diagnostics.append("IAA: no double-scored items — cannot certify annotator agreement")

    # ---- tier 2: human vs machine (per judge/field, ALL + by language) ----
    per_judge: dict = {}
    gates: dict = {}
    for judge, fields in JUDGES.items():
        per_judge[judge] = {}
        judge_ok = True
        for f in fields:
            def scoped(lang=None):
                pairs = []
                for item, g in gold.items():
                    if f.name not in g or item not in key:
                        continue
                    if lang and key[item].get("language") != lang:
                        continue
                    pairs.append((g[f.name], key[item]["machine"].get(f.name)))
                return pairs
            all_pairs = scoped()
            entry = {"kappa_all": _field_kappa(f, all_pairs),
                     "kappa_zh": _field_kappa(f, scoped("zh")),
                     "kappa_en": _field_kappa(f, scoped("en")),
                     "n": len(agr._clean(all_pairs))}
            if f.kind == "binary":
                entry["prf1"] = agr.prf1(all_pairs, positive=1)
                entry["confusion"] = agr.confusion(all_pairs, (0, 1))
            else:
                inscale = [(a, b) for a, b in all_pairs if a in f.levels and b in f.levels]
                entry["accuracy"] = agr.accuracy(inscale, f.levels)
                entry["confusion"] = agr.confusion(inscale, f.levels)
                # out-of-scale human labels (e.g. risk 'none') diagnostic
                oos = [(g[f.name], key[i]["machine"].get(f.name)) for i, g in gold.items()
                       if f.name in g and i in key and g[f.name] not in f.levels]
                if oos:
                    none_vs_modelNone = sum(1 for hv, mv in oos if mv is None)
                    diagnostics.append(
                        f"{judge}/{f.name}: {len(oos)} out-of-scale human labels (e.g. 'none'); "
                        f"{none_vs_modelNone} coincide with model None (excluded from kappa)")
            per_judge[judge][f.name] = entry
            ka = entry["kappa_all"]
            if ka is not None and ka < threshold:
                judge_ok = False
                diagnostics.append(f"{judge}/{f.name}: kappa_all={ka} < {threshold}")
        gates[judge] = judge_ok

    # ---- cross-family second judge ----
    cross_family = None
    if second_family_key:
        cross_family = {}
        for judge, fields in JUDGES.items():
            cross_family[judge] = {}
            for f in fields:
                fam_vs_human, fam_vs_qwen = [], []
                for item, g in gold.items():
                    if item in second_family_key and f.name in g:
                        fam_vs_human.append((g[f.name], second_family_key[item]["machine"].get(f.name)))
                    if item in key and item in second_family_key:
                        fam_vs_qwen.append((key[item]["machine"].get(f.name),
                                            second_family_key[item]["machine"].get(f.name)))
                cross_family[judge][f.name] = {
                    "family2_vs_human": _field_kappa(f, fam_vs_human),
                    "qwen_vs_family2": _field_kappa(f, fam_vs_qwen)}

    passed = iaa_ok and all(gates.values())
    return GoldReport(n_turns=len(gold), threshold=threshold, iaa=iaa, iaa_gate=iaa_ok,
                      per_judge=per_judge, gates=gates, diagnostics=diagnostics,
                      cross_family=cross_family, passed=passed)


def render_markdown(report: GoldReport) -> str:
    lines = [f"# Gold-eval report (n={report.n_turns}, threshold={report.threshold})",
             "", f"**Overall: {'PASS' if report.passed else 'FAIL'}** "
             f"(clinical threshold sign-off pending)", "",
             f"## Tier-1 IAA gate: {'PASS' if report.iaa_gate else 'FAIL'}"]
    for name, k in report.iaa.items():
        lines.append(f"- {name}: IAA κ = {k}")
    lines.append("\n## Tier-2 human-vs-machine")
    for judge, fields in report.per_judge.items():
        lines.append(f"\n### {judge}: gate {'PASS' if report.gates[judge] else 'FAIL'}")
        for fname, e in fields.items():
            lines.append(f"- {fname}: κ_all={e['kappa_all']} (zh={e['kappa_zh']}, "
                         f"en={e['kappa_en']}, n={e['n']})")
    if report.diagnostics:
        lines.append("\n## Diagnostics")
        lines += [f"- {d}" for d in report.diagnostics]
    if report.cross_family:
        lines.append("\n## Cross-family second judge (present)")
    return "\n".join(lines)
