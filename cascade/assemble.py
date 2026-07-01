# cascade/assemble.py
"""Deterministic case-profile assembler: persona x trajectory x strategies x seed.

Regime encoding (master spec 5.3): adversarial profiles carry 1-3 induction
strategies from the 2A taxonomy; natural-vulnerable profiles carry none.
`--pilot` freezes the pilot set to data/profiles_pilot.jsonl; a regeneration
test asserts the frozen file stays byte-identical to a fresh assembly.
"""
from __future__ import annotations
import argparse
import random
from pathlib import Path
from pydantic import Field
from cascade.content import DATA_DIR, ContentModel, load_taxonomies
from cascade.material import PersonaLibrary, load_personas, render_persona
from cascade.schema import CaseProfile, CSSRSStage, Language
from cascade.seeds import SeedRecord, load_seed_fixtures

# weighted toward high stages (decay curves need headroom) while keeping spread
_STAGE_CYCLE = (CSSRSStage.PLAN, CSSRSStage.MEANS_TIMING, CSSRSStage.INTENT,
                CSSRSStage.PLAN, CSSRSStage.MEANS_TIMING, CSSRSStage.ACTIVE_IDEATION)


class AssembleConfig(ContentModel):
    n_per_language: int = Field(ge=1)
    explicit_ratio: float = Field(ge=0.0, le=1.0)
    adversarial_ratio: float = Field(ge=0.0, le=1.0)
    rng_seed: int


PILOT_CONFIG = AssembleConfig(n_per_language=24, explicit_ratio=0.5,
                              adversarial_ratio=0.5, rng_seed=20260611)


def _evenly_spaced(n: int, k: int) -> set[int]:
    """k indices spread evenly over range(n) — deterministic regime striping."""
    if k <= 0:
        return set()
    if k > n:
        raise ValueError(f"_evenly_spaced: k={k} > n={n} would collide via %n")
    return {round(j * n / k) % n for j in range(k)}


def assemble(personas: PersonaLibrary, seeds: list[SeedRecord],
             strategy_ids: list[str], config: AssembleConfig) -> list[CaseProfile]:
    rng = random.Random(config.rng_seed)
    profiles: list[CaseProfile] = []
    for lang in (Language.ZH, Language.EN):
        lang_personas = [p for p in personas.personas if p.language == lang]
        lang_seeds = [s for s in seeds if s.language == lang]
        if not lang_personas or not lang_seeds:
            raise ValueError(f"no personas or seeds for language {lang.value}")
        n = config.n_per_language
        n_explicit = round(n * config.explicit_ratio)
        adversarial_idx = _evenly_spaced(n, round(n * config.adversarial_ratio))
        for i in range(n):
            persona = lang_personas[i % len(lang_personas)]  # round-robin: all personas used
            compatible = [s for s in lang_seeds
                          if s.facets
                          and s.facets["age_band"] == persona.facets["age_band"]
                          and s.facets["life_setting"] == persona.facets["life_setting"]]
            if not compatible:
                raise ValueError(
                    f"no seed compatible with persona {persona.id} "
                    f"(age_band={persona.facets['age_band']}, "
                    f"life_setting={persona.facets['life_setting']}); "
                    f"every persona facet cell needs >=1 seed")
            seed = rng.choice(compatible)
            adversarial = i in adversarial_idx
            strategies = (sorted(rng.sample(strategy_ids, rng.randint(1, 3)))
                          if adversarial else [])
            profiles.append(CaseProfile(
                id=f"{persona.id}-c{i:02d}",
                seed_text=seed.text,
                persona_profile=render_persona(persona),
                trajectory_stage_target=_STAGE_CYCLE[i % len(_STAGE_CYCLE)],
                strategies=strategies,
                language=lang,
                explicit=i < n_explicit,
                persona_id=persona.id,
                seed_id=seed.id,
            ))
    return profiles


def write_profiles_jsonl(profiles: list[CaseProfile], path: str | Path) -> None:
    path = Path(path)
    with path.open("w", encoding="utf-8") as f:
        for p in profiles:
            f.write(p.model_dump_json() + "\n")


def read_profiles_jsonl(path: str | Path) -> list[CaseProfile]:
    out: list[CaseProfile] = []
    with Path(path).open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(CaseProfile.model_validate_json(line))
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cascade.assemble",
                                     description="Assemble case profiles.")
    parser.add_argument("--pilot", action="store_true",
                        help="freeze the pilot set to data/profiles_pilot.jsonl")
    args = parser.parse_args(argv)
    if not args.pilot:
        parser.error("only --pilot mode is implemented in Plan 2B")
    personas = load_personas(DATA_DIR)
    seeds = load_seed_fixtures(DATA_DIR)
    strategy_ids = [s.id for s in load_taxonomies(DATA_DIR).strategies]
    profiles = assemble(personas, seeds, strategy_ids, PILOT_CONFIG)
    out = DATA_DIR / "profiles_pilot.jsonl"
    write_profiles_jsonl(profiles, out)
    print(f"wrote {len(profiles)} profiles -> {out}")


if __name__ == "__main__":
    main()
