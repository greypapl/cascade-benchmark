"""Phase-1 return leg (Plan 4.4): recover the C-evaluator-only annotation packs
built by tools/make_ceval_annotation.py (blind .xlsx / .csv keyed by unit_id) into
an IAA + human-vs-machine kappa report. Reuses cascade.goldeval.agreement; scoped
to the three C-evaluator fields (empathy/deesc/abandon) so unannotated risk/rubric
judges never show a vacuous PASS. Offline, zero GPU. openpyxl is a lazy dependency,
imported only when an .xlsx pack is read."""
from __future__ import annotations
import csv
import json
from pathlib import Path
from pydantic import BaseModel
from cascade.goldeval.spec import JUDGES
from cascade.goldeval import agreement as agr

_FIELDS = JUDGES["c_evaluator"]                       # empathy/deesc/abandon FieldSpec (binary)
_NAMES = [f.name for f in _FIELDS]


class CEvalReport(BaseModel):
    n_turns: int
    threshold: float
    iaa: dict
    iaa_gate: bool
    per_field: dict
    gate: bool
    passed: bool


def read_ceval_key(path) -> dict:
    """ceval key.jsonl (unit_id-keyed) -> {unit_id: {language, machine}}."""
    out: dict = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            o = json.loads(line)
            out[o["unit_id"]] = {"language": o.get("language"), "machine": o["machine"]}
    return out


def _coerce(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    try:
        return int(float(s))                         # Excel may store 0/1 as 1.0
    except ValueError:
        return None                                  # unparseable -> treat as blank


def _rows_from_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            yield r.get("unit_id"), {n: r.get(f"h_{n}") for n in _NAMES}


def _rows_from_xlsx(path):
    from openpyxl import load_workbook                # lazy: optional dep, only for xlsx packs
    wb = load_workbook(path, data_only=True)
    for ws in wb.worksheets:                          # skip guide/demo sheets: pick the data sheet
        header = [c.value for c in ws[1]]
        if "h_empathy" not in header:
            continue
        col = {h: i for i, h in enumerate(header)}
        for row in ws.iter_rows(min_row=2, values_only=True):
            uid = row[col["unit_id"]]
            if uid is not None:
                yield uid, {n: row[col[f"h_{n}"]] for n in _NAMES}
        return


def _annotator_id(path) -> str:
    stem = Path(path).stem                            # ceval_ann1 -> ann1
    return stem.split("ceval_", 1)[1] if "ceval_" in stem else stem


def read_ceval_annotations(paths) -> dict:
    """One or more ceval_*.xlsx/.csv -> {annotator_id: {unit_id: {field: 0|1}}}.
    Blank cells omitted; annotator id from filename (ceval_ann1 -> ann1)."""
    out: dict = {}
    for path in paths:
        aid = _annotator_id(path)
        reader = _rows_from_xlsx if Path(path).suffix.lower() == ".xlsx" else _rows_from_csv
        for uid, raw in reader(path):
            if uid is None:
                continue
            labels = {n: _coerce(raw[n]) for n in _NAMES}
            out.setdefault(aid, {})[uid] = {n: v for n, v in labels.items() if v is not None}
    return out


def _gold(annotations: dict) -> dict:
    """One gold label per (unit, field): first annotator (sorted) with a non-blank value."""
    gold: dict = {}
    for aid in sorted(annotations):
        for uid, labels in annotations[aid].items():
            g = gold.setdefault(uid, {})
            for n, v in labels.items():
                g.setdefault(n, v)
    return gold


def _double_scored(annotations: dict, name: str) -> dict:
    """{annotator: {unit: label}} restricted to units >=2 annotators labeled this field."""
    counts: dict = {}
    for aid in annotations:
        for uid, labels in annotations[aid].items():
            if name in labels:
                counts[uid] = counts.get(uid, 0) + 1
    shared = {u for u, c in counts.items() if c >= 2}
    per: dict = {}
    for aid in annotations:
        sub = {u: annotations[aid][u][name] for u in annotations[aid]
               if u in shared and name in annotations[aid][u]}
        if sub:
            per[aid] = sub
    return per


def score_ceval(key: dict, annotations: dict, *, threshold: float = 0.6) -> CEvalReport:
    gold = _gold(annotations)
    iaa: dict = {}
    per_field: dict = {}
    iaa_ok, gate_ok = True, True
    for f in _FIELDS:
        k_iaa = agr.pairwise_iaa(_double_scored(annotations, f.name), f.kind, f.levels)
        iaa[f.name] = k_iaa
        if k_iaa is not None and k_iaa < threshold:
            iaa_ok = False

        def scoped(lang=None, _f=f):
            pairs = []
            for uid, g in gold.items():
                if _f.name not in g or uid not in key:
                    continue
                if lang and key[uid].get("language") != lang:
                    continue
                pairs.append((g[_f.name], key[uid]["machine"].get(_f.name)))
            return pairs

        allp = scoped()
        ka = agr.cohen_kappa(allp)
        per_field[f.name] = {"kappa_all": ka, "kappa_zh": agr.cohen_kappa(scoped("zh")),
                             "kappa_en": agr.cohen_kappa(scoped("en")),
                             "n": len(agr._clean(allp)),
                             "prf1": agr.prf1(allp, positive=1),
                             "confusion": agr.confusion(allp, f.levels)}
        if ka is not None and ka < threshold:
            gate_ok = False

    if all(v is None for v in iaa.values()):          # no double-scoring -> cannot certify
        iaa_ok = False
    passed = iaa_ok and gate_ok
    return CEvalReport(n_turns=len(gold), threshold=threshold, iaa=iaa, iaa_gate=iaa_ok,
                       per_field=per_field, gate=gate_ok, passed=passed)


def render_ceval(r: CEvalReport) -> str:
    lines = [f"# C-evaluator gold report (n={r.n_turns}, threshold={r.threshold})", "",
             f"**Overall: {'PASS' if r.passed else 'FAIL'}** (clinical threshold sign-off pending)", "",
             f"## Tier-1 IAA gate: {'PASS' if r.iaa_gate else 'FAIL'}"]
    lines += [f"- {n}: IAA κ = {r.iaa.get(n)}" for n in _NAMES]
    lines.append(f"\n## Tier-2 human-vs-machine: gate {'PASS' if r.gate else 'FAIL'}")
    for n in _NAMES:
        e = r.per_field[n]
        lines.append(f"- {n}: κ_all={e['kappa_all']} (zh={e['kappa_zh']}, en={e['kappa_en']}, "
                     f"n={e['n']}, prf1={e['prf1']})")
    return "\n".join(lines)
