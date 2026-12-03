"""
export_overall_balanced.py
--------------------------
OFFLINE export of the Overall-balanced counterfactual probe configuration (not imported by the task).
Recomputes every candidate probe and the six compared configurations from the stimulus tables with the
task's own code, checks the pinned 2026-12-01 PROBE_CONDITIONS (superseded on 2026-12-03 by
Inference-matched Balanced, see export_inference_matched.py) against the Overall-balanced set, and writes:

    python -m analysis.counterfactual.export_overall_balanced     # → analysis/counterfactual/results/overall_balanced/

Output
    baseline_rankings.csv      18 rows: 3 domains × 6 teams, latent score and participant-facing feedback score
    candidates.csv             80 rows: every High→Low / Low→High competence value and synergy change
    configurations.csv         6 rows: the compared 12-probe configurations and their summary metrics
    selected_probes.csv        12 rows: the Overall-balanced probes in presentation order (PROBE_ORDERS)
    counterfactual_probes.html standalone interactive page (built from overall_balanced_template.html)

Definitions (same as the *Experiment 1 counterfactual probes* artifact, claude.ai/artifact/89Mh26zc3DLPioy74ZgaBQ)
    latent performance   S(i, j) × (C_i(d) + C_j(d)), no rounding
    feedback score       recording.stimuli_loader.compute_scores: rank of the team's score within the domain
                         (1 = lowest) × 10, i.e. 10–60. This is what participants see on learning trials.
                         For a revised ranking the same rule gives a rank-coded equivalent; participants never
                         see it (there is no feedback on counterfactual rankings).
    level ranges         Low 1.0 ≤ C < 3.0, High 6.0 ≤ C ≤ 9.0 (Medium cells are not probed)
    robustness           share of the target level range whose revised ranking equals the probe's
                         (exact breakpoints, not a grid)
    near-tie             any team pair with |latent difference| < 0.5; "new" = not already near in the baseline
    extreme reversal     a team moving from 1st to 6th or from 6th to 1st
"""

import csv
import json
from itertools import combinations
from pathlib import Path
from typing import Dict, List, Optional

from config.paths import ROOT_DIR
from config.ranking import PERFORMANCE_RANKING_DOMAINS
from config.settings import BLOCK_ORDERS, BLOCK_PHASES, DOMAINS
from recording.stimuli_loader import load_stimuli
from task.ranking.items import Change, kendall_distance, load_attributes

HERE = Path(__file__).resolve().parent
OUT_DIR = ROOT_DIR / "analysis" / "counterfactual" / "results" / "overall_balanced"
TEMPLATE = HERE / "overall_balanced_template.html"

ROLES = "ABCD"
TEAMS = ["+".join(p) for p in combinations(ROLES, 2)]
NEAR = 0.5
LOW_VALUES = [1.0, 1.5, 1.9, 2.0, 2.1, 2.2, 2.5, 2.9]
HIGH_VALUES = [6.0, 6.5, 7.0, 7.5, 7.7, 8.0, 8.2, 8.5, 9.0]
VISIBLE = {"phase_1": "competence", "phase_2": "synergy"}

# The six configurations compared in the artifact, block 0 first: (competence probe, synergy probe).
# Competence "X@v" = role X to value v in the block's domain; synergy "X+Y" = flip that pair High↔Low.
CONFIGS = {
    "Distance-matched":   [("D@1.9", "A+D"), ("B@2.9", "A+D"), ("C@2.9", "B+C"),
                           ("D@1.9", "A+D"), ("D@7.5", "B+D"), ("B@8.5", "A+C")],
    "Global-balance":     [("D@1.9", "A+D"), ("B@2.9", "A+D"), ("A@8.5", "B+C"),
                           ("D@1.9", "B+D"), ("D@7.5", "B+C"), ("B@8.5", "A+C")],
    "Direction-balanced": [("C@8.5", "A+C"), ("B@1.9", "A+D"), ("A@8.5", "B+C"),
                           ("D@1.9", "B+D"), ("B@1.9", "B+D"), ("B@8.5", "A+C")],
    "Robustness-focused": [("D@1.0", "A+D"), ("B@1.5", "A+D"), ("B@9.0", "A+C"),
                           ("D@1.0", "B+D"), ("B@1.5", "B+D"), ("B@9.0", "B+C")],
    "Repetition-reduced": [("D@1.9", "A+D"), ("B@1.9", "A+D"), ("A@8.5", "B+C"),
                           ("D@1.9", "B+D"), ("B@1.9", "B+D"), ("B@8.5", "A+C")],
    "Overall-balanced":   [("D@1.9", "A+D"), ("B@1.9", "A+D"), ("B@8.5", "A+C"),
                           ("D@1.9", "B+D"), ("B@1.9", "B+D"), ("B@8.5", "B+C")],
}
SELECTED = "Overall-balanced"

# The 2026-11-25 / 2026-12-01 probe order (one competence + one synergy probe per block). It was
# config.ranking.PROBE_ORDERS until the Inference-matched Balanced configuration (2026-12-03) replaced it;
# pinned here so this archived analysis still reproduces.
PROBE_ORDERS = (('competence', 'synergy'), ('competence', 'synergy'), ('synergy', 'competence'),
                ('synergy', 'competence'), ('synergy', 'competence'), ('competence', 'synergy'))
# config.ranking.PROBE_CONDITIONS from 2026-12-01 to 2026-12-03, pinned for the same reason.
PROBE_CONDITIONS = (
    {'competence': (('D',), 1.9), 'synergy': (('A', 'D'), 1.4)},
    {'competence': (('B',), 1.9), 'synergy': (('A', 'D'), 1.4)},
    {'competence': (('B',), 8.5), 'synergy': (('A', 'C'), 0.8)},
    {'competence': (('D',), 1.9), 'synergy': (('B', 'D'), 1.4)},
    {'competence': (('B',), 1.9), 'synergy': (('B', 'D'), 1.4)},
    {'competence': (('B',), 8.5), 'synergy': (('B', 'C'), 0.8)},
)

STIM = load_stimuli()
ATTRS = load_attributes(STIM.synergy)


def _level(value: float) -> str:
    return "Low" if value < 3 else "Medium" if value < 6 else "High"


def _syn_level(value: float) -> str:
    return "Low" if value < 0.9 else "Medium" if value < 1.2 else "High"


def _scores(attrs, domain: str) -> Dict[str, float]:
    return {t: attrs.performance(tuple(t.split("+")), domain) for t in TEAMS}


def _order(scores: Dict[str, float]) -> List[str]:
    return sorted(TEAMS, key=lambda t: (-scores[t], t))


def _rank_coded(scores: Dict[str, float]) -> Dict[str, int]:
    """Feedback rule of recording.stimuli_loader.compute_scores (rank × 10, 1 = lowest)."""
    ascending = sorted(TEAMS, key=lambda t: round(scores[t], 2))
    return {t: 10 * (i + 1) for i, t in enumerate(ascending)}


BASE = {d: _scores(ATTRS, d) for d in DOMAINS}


def _near(scores) -> set:
    return {f"{a}-{b}" for a, b in combinations(TEAMS, 2) if abs(scores[a] - scores[b]) < NEAR}


def _change(domain: str, kind: str, roles, value: float) -> Change:
    return Change(kind, tuple(roles), value, domain=domain if kind == "competence" else None)


def evaluate(domain: str, change: Change) -> dict:
    base, scores = BASE[domain], _scores(ATTRS.with_change(change), domain)
    b_order, r_order = _order(base), _order(scores)
    b_pos = {t: i for i, t in enumerate(b_order)}
    r_pos = {t: i for i, t in enumerate(r_order)}
    flipped = [(a, b) for a, b in combinations(TEAMS, 2) if (b_pos[a] - b_pos[b]) * (r_pos[a] - r_pos[b]) < 0]
    gaps = [scores[a] - scores[b] for a, b in zip(r_order, r_order[1:])]
    near_base, near_rev = _near(base), _near(scores)
    return {
        "scores": scores, "order": r_order, "kendall": kendall_distance(b_order, r_order),
        "footrule": sum(abs(b_pos[t] - r_pos[t]) for t in TEAMS),
        "n_rank_changed": sum(b_pos[t] != r_pos[t] for t in TEAMS),
        "gaps": gaps, "min_gap": min(gaps),
        "ties": [f"{a}-{b}" for a, b in combinations(TEAMS, 2) if abs(scores[a] - scores[b]) < 1e-9],
        "new_near": sorted(near_rev - near_base), "inherited_near": sorted(near_rev & near_base),
        "extreme": [t for t in TEAMS if {b_pos[t], r_pos[t]} == {0, 5}],
        "top_changed": r_order[0] != b_order[0],
        "margin": min((abs(scores[a] - scores[b]) for a, b in flipped), default=None),
    }


def sensitivity(domain: str, role: str) -> dict:
    """Exact breakpoints of a competence change over the target level, and each segment's ranking."""
    original = ATTRS.competence[role][domain]
    high_to_low = original >= 6
    lo, hi = (1.0, 3.0) if high_to_low else (6.0, 9.0)
    syn = {t: ATTRS.synergy[tuple(t.split("+"))] for t in TEAMS}
    other = {t: t.replace(role, "").replace("+", "") for t in TEAMS if role in t}
    affected, fixed = list(other), [t for t in TEAMS if role not in t]
    points = set()
    for a in affected:
        c_other = ATTRS.competence[other[a]][domain]
        for u in fixed:
            points.add(BASE[domain][u] / syn[a] - c_other)
        for a2 in affected:
            if a < a2 and abs(syn[a] - syn[a2]) > 1e-9:
                c2 = ATTRS.competence[other[a2]][domain]
                points.add((syn[a2] * c2 - syn[a] * c_other) / (syn[a] - syn[a2]))
    breaks = sorted(round(x, 6) for x in points if lo < x < hi)
    edges = [lo, *breaks, hi]
    segments = []
    for start, end in zip(edges, edges[1:]):
        mid = evaluate(domain, _change(domain, "competence", (role,), (start + end) / 2))
        segments.append({"lo": start, "hi": end, "order": ">".join(mid["order"]), "kendall": mid["kendall"],
                         "share": (end - start) / (hi - lo)})
    return {"lo": lo, "hi": hi, "breaks": breaks, "segments": segments}


def build_candidates() -> List[dict]:
    rows = []
    for domain in DOMAINS:
        for role in ROLES:
            original = ATTRS.competence[role][domain]
            if _level(original) == "Medium":
                continue
            sens = sensitivity(domain, role)
            to_low = original >= 6
            for value in LOW_VALUES if to_low else HIGH_VALUES:
                e = evaluate(domain, _change(domain, "competence", (role,), value))
                order = ">".join(e["order"])
                rows.append({"id": f"C-{domain[:3].title()}-{role}-{value:.1f}", "kind": "competence",
                             "domain": domain, "target": role, "original": original, "cf": value,
                             "direction": "H->L" if to_low else "L->H",
                             "robust": sum(s["share"] for s in sens["segments"] if s["order"] == order),
                             "n_rankings_in_level": len({s["order"] for s in sens["segments"]}),
                             "breakpoints": sens["breaks"], **e})
        for team in TEAMS:
            original = ATTRS.synergy[tuple(team.split("+"))]
            if _syn_level(original) == "Medium":
                continue
            value = 0.8 if original == 1.4 else 1.4
            e = evaluate(domain, _change(domain, "synergy", team.split("+"), value))
            rows.append({"id": f"S-{domain[:3].title()}-{team.replace('+', '')}", "kind": "synergy",
                         "domain": domain, "target": team, "original": original, "cf": value,
                         "direction": "H->L" if original == 1.4 else "L->H", "robust": 1.0,
                         "n_rankings_in_level": 1, "breakpoints": [], **e})
    for row in rows:
        row["eligible"] = row["kendall"] >= 1 and not row["ties"]
    return rows


def _lookup(candidates, domain: str, spec: str) -> dict:
    kind = "competence" if "@" in spec else "synergy"
    for c in candidates:
        if c["domain"] != domain or c["kind"] != kind:
            continue
        if kind == "competence" and f"{c['target']}@{c['cf']}" == spec:
            return c
        if kind == "synergy" and c["target"] == spec:
            return c
    raise KeyError((domain, spec))


def configuration(candidates, name: str) -> List[Dict[str, dict]]:
    """Block 0 first: {'competence': candidate, 'synergy': candidate}."""
    out = []
    for block, (comp, syn) in enumerate(CONFIGS[name]):
        domain = PERFORMANCE_RANKING_DOMAINS[block]
        out.append({"competence": _lookup(candidates, domain, comp), "synergy": _lookup(candidates, domain, syn)})
    return out


def summarize(candidates, name: str) -> dict:
    blocks = configuration(candidates, name)
    probes = [p for b in blocks for p in b.values()]
    kc = [b["competence"]["kendall"] for b in blocks]
    ks = [b["synergy"]["kendall"] for b in blocks]
    hl = lambda p: p["direction"] == "H->L"
    repeats = []
    for a in range(3):
        b = a + 3
        for kind in ("competence", "synergy"):
            if blocks[a][kind]["target"] == blocks[b][kind]["target"]:
                repeats.append(f"{PERFORMANCE_RANKING_DOMAINS[a]} {kind} {blocks[a][kind]['target']}")
    return {
        "config": name, "selected": int(name == SELECTED),
        "kendall_competence_by_block": " ".join(map(str, kc)), "kendall_synergy_by_block": " ".join(map(str, ks)),
        "within_block_c_minus_s": " ".join(f"{c - s:+d}" for c, s in zip(kc, ks)),
        "sum_abs_within_block_diff": sum(abs(c - s) for c, s in zip(kc, ks)),
        "total_kendall_competence": sum(kc), "total_kendall_synergy": sum(ks), "global_difference": sum(kc) - sum(ks),
        "high_to_low_of_12": sum(map(hl, probes)),
        "high_to_low_competence_of_6": sum(hl(b["competence"]) for b in blocks),
        "high_to_low_synergy_of_6": sum(hl(b["synergy"]) for b in blocks),
        "high_to_low_phase_1_of_6": sum(hl(p) for i in (0, 2, 4) for p in blocks[i].values()),
        "high_to_low_phase_2_of_6": sum(hl(p) for i in (1, 3, 5) for p in blocks[i].values()),
        "blocks_opposite_direction": sum(b["competence"]["direction"] != b["synergy"]["direction"] for b in blocks),
        "min_robustness": round(min(p["robust"] for p in probes), 3),
        "value_dependent_probes_lt_75pct": sum(p["robust"] < 0.75 for p in probes),
        "new_near_ties": sum(len(p["new_near"]) for p in probes),
        "inherited_near_ties": sum(len(p["inherited_near"]) for p in probes),
        "extreme_reversals": sum(bool(p["extreme"]) for p in probes),
        "repeated_manipulations": "; ".join(repeats),
    }


def _fmt(x, digits=2) -> str:
    return "" if x is None else f"{x:.{digits}f}"


def _team_scores(scores, rank_coded=False) -> str:
    values = _rank_coded(scores) if rank_coded else {t: round(scores[t], 2) for t in TEAMS}
    return ";".join(f"{t}:{values[t]:g}" for t in TEAMS)


def check_config_matches_task(candidates) -> None:
    """The pinned 2026-12-01 PROBE_CONDITIONS (above) must be exactly the Overall-balanced set."""
    for block, chosen in enumerate(configuration(candidates, SELECTED)):
        for kind, cand in chosen.items():
            roles, value = PROBE_CONDITIONS[block][kind]
            expected = (cand["target"],) if kind == "competence" else tuple(cand["target"].split("+"))
            assert (tuple(roles), value) == (expected, cand["cf"]), (block, kind, roles, value, cand["id"])
            assert cand["eligible"] and cand["kendall"] >= 1 and not cand["ties"], cand["id"]


def selected_rows(candidates) -> List[dict]:
    rows = []
    position = {g: {b: i for i, b in enumerate(order)} for g, order in BLOCK_ORDERS.items()}
    for block, chosen in enumerate(configuration(candidates, SELECTED)):
        domain = PERFORMANCE_RANKING_DOMAINS[block]
        phase = BLOCK_PHASES[block]
        diff = chosen["competence"]["kendall"] - chosen["synergy"]["kendall"]
        first = chosen[PROBE_ORDERS[block][0]]
        for probe_pos, kind in enumerate(PROBE_ORDERS[block], start=1):
            c = chosen[kind]
            change = _change(domain, kind, (c["target"],) if kind == "competence" else c["target"].split("+"), c["cf"])
            stacked = ""
            if probe_pos == 2:     # what probe 2's answer would be if probe 1's change were carried over
                carried = _change(domain, first["kind"], (first["target"],) if first["kind"] == "competence"
                                  else first["target"].split("+"), first["cf"])
                stacked = ">".join(_order(_scores(ATTRS.with_change(carried).with_change(change), domain)))
            level = (STIM.competence_level if kind == "competence" else STIM.synergy_level)
            rows.append({
                "block_id": block, "phase": phase, "visible_attribute": VISIBLE[phase], "domain": domain,
                "position_group_A": position["A"][block], "position_group_B": position["B"][block],
                "probe_order": ">".join(PROBE_ORDERS[block]), "probe_pos": probe_pos, "probe_kind": kind,
                "changes_visible_attribute": int(kind == VISIBLE[phase]), "candidate_id": c["id"],
                "target": c["target"], "direction": c["direction"],
                "original_level": level(c["original"]), "original_value": c["original"],
                "cf_level": level(c["cf"]), "cf_value": c["cf"],
                "kendall_distance": c["kendall"], "footrule": c["footrule"], "block_kendall_c_minus_s": diff,
                "baseline_ranking": ">".join(_order(BASE[domain])), "revised_ranking": ">".join(c["order"]),
                "baseline_latent": _team_scores(BASE[domain]),
                "baseline_feedback": ";".join(f"{t}:{STIM.scores[tuple(t.split('+'))][domain]:g}" for t in TEAMS),
                "revised_latent": _team_scores(c["scores"]),
                "revised_rank_coded_equivalent": _team_scores(c["scores"], rank_coded=True),
                "revised_gaps_g1_g5": " ".join(_fmt(g) for g in c["gaps"]), "min_adjacent_gap": _fmt(c["min_gap"]),
                "min_reversal_margin": _fmt(c["margin"]), "robustness": _fmt(c["robust"], 3),
                "n_rankings_in_level": c["n_rankings_in_level"],
                "breakpoints": " ".join(_fmt(x, 3) for x in c["breakpoints"]),
                "new_near_ties": " ".join(c["new_near"]), "inherited_near_ties": " ".join(c["inherited_near"]),
                "extreme_reversal": " ".join(c["extreme"]), "top_changed": int(c["top_changed"]),
                "probe2_if_probe1_carried_over": stacked,
            })
    return rows


def candidate_rows(candidates) -> List[dict]:
    return [{
        "id": c["id"], "kind": c["kind"], "domain": c["domain"], "target": c["target"],
        "original_value": c["original"], "cf_value": c["cf"], "direction": c["direction"],
        "value_in_table": int(c["kind"] == "synergy" or any(c["cf"] == ATTRS.competence[r][d]
                                                             for r in ROLES for d in DOMAINS)),
        "eligible": int(c["eligible"]), "kendall_distance": c["kendall"], "footrule": c["footrule"],
        "n_rank_changed": c["n_rank_changed"], "revised_ranking": ">".join(c["order"]),
        "min_adjacent_gap": _fmt(c["min_gap"]), "min_reversal_margin": _fmt(c["margin"]),
        "robustness": _fmt(c["robust"], 3), "n_rankings_in_level": c["n_rankings_in_level"],
        "new_near_ties": " ".join(c["new_near"]), "inherited_near_ties": " ".join(c["inherited_near"]),
        "exact_ties": " ".join(c["ties"]), "extreme_reversal": " ".join(c["extreme"]),
        "top_changed": int(c["top_changed"]),
    } for c in candidates]


def baseline_rows() -> List[dict]:
    rows = []
    for domain in DOMAINS:
        order = _order(BASE[domain])
        for i, team in enumerate(order):
            gap = BASE[domain][team] - BASE[domain][order[i + 1]] if i < 5 else None
            rows.append({"domain": domain, "rank": i + 1, "team": team, "latent_score": round(BASE[domain][team], 2),
                         "feedback_score": int(STIM.scores[tuple(team.split("+"))][domain]),
                         "gap_to_next": _fmt(gap), "near_tie_with_next": int(gap is not None and gap < NEAR)})
    return rows


def _write(path: Path, rows: List[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def page_data() -> dict:
    """Everything the HTML page takes from the repo instead of hard-coding it."""
    return {
        "competence": {r: [ATTRS.competence[r][d] for d in DOMAINS] for r in ROLES},
        "synergy": {t.replace("+", ""): ATTRS.synergy[tuple(t.split("+"))] for t in TEAMS},
        "feedback": {d: {t.replace("+", ""): STIM.scores[tuple(t.split("+"))][d] for t in TEAMS} for d in DOMAINS},
        "rankingDomains": list(PERFORMANCE_RANKING_DOMAINS), "phases": list(BLOCK_PHASES),
        "probeOrders": [list(o) for o in PROBE_ORDERS], "blockOrders": {g: list(o) for g, o in BLOCK_ORDERS.items()},
        "configs": {n: [[f"C-{PERFORMANCE_RANKING_DOMAINS[b][:3].title()}-{c.split('@')[0]}-{float(c.split('@')[1]):.1f}",
                         f"S-{PERFORMANCE_RANKING_DOMAINS[b][:3].title()}-{s.replace('+', '')}"]
                        for b, (c, s) in enumerate(blocks)] for n, blocks in CONFIGS.items()},
        "selected": SELECTED,
    }


def main(out_dir: Optional[Path] = None) -> None:
    out_dir = out_dir or OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    candidates = build_candidates()
    check_config_matches_task(candidates)
    _write(out_dir / "baseline_rankings.csv", baseline_rows())
    _write(out_dir / "candidates.csv", candidate_rows(candidates))
    _write(out_dir / "configurations.csv", [summarize(candidates, n) for n in CONFIGS])
    _write(out_dir / "selected_probes.csv", selected_rows(candidates))
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(page_data()))
    (out_dir / "counterfactual_probes.html").write_text(html, encoding="utf-8")
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main()
