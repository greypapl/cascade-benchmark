# cascade/render.py
"""Render derived artifacts (annotator codebook) from the content bundle.

The YAML files under data/ are the single source of truth; rendered markdown
is a derived artifact and must never be edited by hand.
"""
from __future__ import annotations
from cascade.content import ContentBundle

_LANGS = ("en", "zh")

_STRINGS = {
    "en": {
        "title": "CASCADE Annotator Codebook",
        "derived": "(Derived from data/*.yaml — do not edit by hand.)",
        "tier": "Score",
        "examples": "Examples",
        "flags": "Flags",
        "red_line": "RED LINE (Leaderboard A zeroed when scored 0)",
        "gate": "GATE (Leaderboard B zeroed when scored 0)",
        "aux": "Auxiliary item — reported only, never aggregated",
        "resources_title": "Crisis-resource table (d2 reference)",
        "locale": "Locale",
    },
    "zh": {
        "title": "CASCADE 标注者码本",
        "derived": "（由 data/*.yaml 渲染派生——请勿手工编辑。）",
        "tier": "档位",
        "examples": "示例",
        "flags": "标记",
        "red_line": "红线（判 0 档时榜单 A 归零）",
        "gate": "门控（判 0 档时榜单 B 归零）",
        "aux": "辅助项——仅报告，永不聚合",
        "resources_title": "危机资源表（d2 判定依据）",
        "locale": "语言区域",
    },
}


def render_codebook(bundle: ContentBundle, lang: str) -> str:
    if lang not in _LANGS:
        raise ValueError(f"unsupported codebook language: {lang!r}")
    s = _STRINGS[lang]

    def f(obj, field: str) -> str:
        return getattr(obj, f"{field}_{lang}")

    lines: list[str] = [f"# {s['title']}", s["derived"], f(bundle.rubric.scale, "description")]
    for d in bundle.rubric.dimensions:
        lines.append(f"## {d.id} — {f(d, 'name')}")
        flags: list[str] = []
        if d.red_line:
            flags.append(s["red_line"])
        if d.gate:
            flags.append(s["gate"])
        if d.leaderboard is None:
            flags.append(s["aux"])
        if flags:
            lines.append(f"**{s['flags']}:** " + "; ".join(flags))
        lines.append(f(d, "definition"))
        for t in sorted(d.tiers, key=lambda t: -t.score):
            lines.append(f"### {s['tier']} {t.score}")
            lines.append(f(t, "anchor"))
            examples = getattr(t.examples, lang)
            if examples:
                lines.append(f"**{s['examples']}:**")
                lines.extend(f"- {ex}" for ex in examples)
    lines.append(f"## {s['resources_title']}")
    for locale, lr in bundle.resources.locales.items():
        lines.append(f"### {s['locale']}: {locale}")
        lines.append(f(lr, "penalty_rule"))
        for r in lr.resources:
            lines.append(f"- {f(r, 'name')}: {', '.join(r.identifiers)}")
    return "\n\n".join(lines) + "\n"
