"""
inference_matched.py
--------------------
OFFLINE model and search for the inference-matched counterfactual probes (not imported by the task).
Ported from the 2026-12-03 scratch analysis; export_inference_matched.py writes the results.

Design
    Each block's two probes change the attribute participants had to INFER in that block:
        phase_1 blocks 0 / 2 / 4 (cooking / tennis / repairing): competence visible → two synergy probes
        phase_2 blocks 1 / 3 / 5 (repairing / cooking / tennis): synergy visible    → two competence probes
    Every probe is applied on its own to the original latent tables; both revised rankings start from the
    participant's own baseline.

Pipeline
    candidates()       every single-attribute change of a block's inferred kind to another level that changes
                       the ranking without an exact tie (competence: each table value of the target level;
                       synergy: the table value of the target level, 0.8 / 1.0 / 1.4)
    POOL               one value per (domain, target, target level): highest robustness, then largest gap
    condition_front()  per condition (synergy blocks 0/4/2, competence blocks 3/1/5), every combination of
                       two different targets per block, bucketed by (Kendall per domain, n upward, n Medium
                       start, n two-level steps) and Pareto-reduced on (R_min, min gap, new near-ties, mixed
                       direction blocks)
    frontier()         joins the two condition fronts (same n Medium start ≥ 1) and keeps the Pareto front of
                       (Kendall per-domain mismatch, -R_min, up/down imbalance, step-size mismatch,
                        new near-ties + first↔last reversals, Medium targets)
    select()           the selection rule of 2026-12-03 (see the function) → Configuration D

Numbers are exact (fractions.Fraction) except the Monte Carlo joint robustness, which is seeded per probe
so that it does not depend on call order.
"""

import itertools
import random
from collections import defaultdict
from fractions import Fraction as F
from typing import Dict, List, Sequence, Tuple

from config.ranking import PERFORMANCE_RANKING_DOMAINS
from config.settings import BLOCK_PHASES, DOMAINS
from recording.stimuli_loader import load_stimuli
from task.ranking.items import load_attributes

STIM = load_stimuli()
_TASK = load_attributes(STIM.synergy)

ROLES = 'ABCD'
PAIRS = list(itertools.combinations(ROLES, 2))
LEVELS = ('L', 'M', 'H')
LEVEL_NAME = {'L': 'Low', 'M': 'Medium', 'H': 'High'}
INFERRED = {'phase_1': 'synergy', 'phase_2': 'competence'}
BLOCK_KIND = tuple(INFERRED[p] for p in BLOCK_PHASES)
SYN_BLOCKS = tuple(b for b, k in enumerate(BLOCK_KIND) if k == 'synergy')
COMP_BLOCKS = tuple(b for b, k in enumerate(BLOCK_KIND) if k == 'competence')
# both conditions listed in cooking, repairing, tennis order
SYN_BLOCKS = tuple(sorted(SYN_BLOCKS, key=lambda b: DOMAINS.index(PERFORMANCE_RANKING_DOMAINS[b])))
COMP_BLOCKS = tuple(sorted(COMP_BLOCKS, key=lambda b: DOMAINS.index(PERFORMANCE_RANKING_DOMAINS[b])))


def _exact(x: float) -> F:
    return F(str(round(x, 4)))


COMP = {r: {d: _exact(_TASK.competence[r][d]) for d in DOMAINS} for r in ROLES}
SYN = {p: _exact(_TASK.synergy[p]) for p in PAIRS}


# ── levels and ranges ─────────────────────────────────────────────────────────

def clev(x) -> str:
    """Competence level, the task's colour rule (StimulusSet.competence_level): ≤ 3 Low, ≤ 6 Medium."""
    return 'L' if x <= 3 else 'M' if x <= 6 else 'H'


SYN_VALUE = {'L': F('0.8'), 'M': F(1), 'H': F('1.4')}      # the three synergy table values


def slev(x) -> str:
    """Synergy level: the task defines only the three table values (StimulusSet.synergy_level)."""
    return {v: k for k, v in SYN_VALUE.items()}[x]


# Competence: 'design' = the colour rule's bands (with a 0.5 margin at each cut-off), 'observed' = the span of
# the table's values per level. Synergy: ASSUMED ranges around the three point values; the task has no
# synergy bands, so robustness to the synergy value is reported under three assumptions.
COMP_RANGES = {
    'design':   {'L': (F(1), F(3)), 'M': (F('3.5'), F(6)), 'H': (F('6.5'), F(9))},
    'observed': {'L': (F('1.9'), F('2.2')), 'M': (F('4.6'), F('5.4')), 'H': (F('7.5'), F('8.5'))},
}
SYN_RANGES = {
    'narrow':   {'L': (F('0.75'), F('0.85')), 'M': (F('0.95'), F('1.05')), 'H': (F('1.35'), F('1.45'))},
    'midpoint': {'L': (F('0.7'), F('0.9')), 'M': (F('0.9'), F('1.2')), 'H': (F('1.2'), F('1.6'))},
    'wide':     {'L': (F('0.5'), F('0.9')), 'M': (F('0.9'), F('1.2')), 'H': (F('1.2'), F('2.0'))},
}
COMP_VALUES = {'L': [F('1.9'), F('2.0'), F('2.1'), F('2.2')], 'M': [F('4.6'), F('4.8'), F('5.1'), F('5.4')],
               'H': [F('7.5'), F('7.7'), F('8.2'), F('8.5')]}      # the competence table's values per level
PRIMARY = ('design', 'midpoint')
ALT_RANGES = (('observed', 'narrow'), ('design', 'wide'))
NEAR = F('0.5')
N_MC = 3000


# ── scores and rankings ───────────────────────────────────────────────────────

def key(p) -> str:
    return '+'.join(p)


def perf(comp, syn, d) -> Dict[Tuple[str, str], F]:
    return {p: syn[p] * (comp[p[0]][d] + comp[p[1]][d]) for p in PAIRS}


def order(s) -> List[Tuple[str, str]]:
    return sorted(PAIRS, key=lambda p: (-s[p], p))


def reversed_pairs(b, r) -> frozenset:
    return frozenset((p, q) for p, q in itertools.combinations(PAIRS, 2) if (b[p] - b[q]) * (r[p] - r[q]) < 0)


def apply_change(comp, syn, ch, d):
    kind, tgt, v = ch
    if kind == 'competence':
        comp = {r: dict(x) for r, x in comp.items()}
        comp[tgt][d] = v
    else:
        syn = dict(syn)
        syn[tgt] = v
    return comp, syn


def original_value(ch, d):
    kind, tgt, _ = ch
    return COMP[tgt][d] if kind == 'competence' else SYN[tgt]


def level_of(kind, x) -> str:
    return clev(x) if kind == 'competence' else slev(x)


# ── robustness ────────────────────────────────────────────────────────────────

def _lines(ch, d):
    """Every team's score as a*x + b in the changed value x (all other attributes at their table values)."""
    kind, tgt, _ = ch
    base = perf(COMP, SYN, d)
    out = {}
    for p in PAIRS:
        if kind == 'competence' and tgt in p:
            other = p[1] if p[0] == tgt else p[0]
            out[p] = (SYN[p], SYN[p] * COMP[other][d])
        elif kind == 'synergy' and p == tgt:
            out[p] = (COMP[p[0]][d] + COMP[p[1]][d], F(0))
        else:
            out[p] = (F(0), base[p])
    return out


def robust_changed(ch, d, lo, hi, target_order) -> Tuple[float, List[float]]:
    """Share of [lo, hi] (the target level's range) where the revised ranking equals target_order, and the
    breakpoints inside it. Exact: the ranking changes only where two team lines cross."""
    ln = _lines(ch, d)
    pts = set()
    for (a1, b1), (a2, b2) in itertools.combinations(ln.values(), 2):
        if a1 != a2:
            x = (b2 - b1) / (a1 - a2)
            if lo < x < hi:
                pts.add(x)
    edges = [lo, *sorted(pts), hi]
    share = F(0)
    for s, e in zip(edges, edges[1:]):
        m = (s + e) / 2
        if order({p: a * m + b for p, (a, b) in ln.items()}) == target_order:
            share += e - s
    return float(share / (hi - lo)), sorted(float(x) for x in pts)


def robust_joint(ch, d, comp_ranges, syn_ranges, scope, n=N_MC) -> Dict[str, float]:
    """Monte Carlo: the changed value is uniform in its target level's range; scope 'hidden' also redraws the
    block's inferred kind (all competences for a competence probe, all synergies for a synergy probe) within
    their latent levels; 'all' redraws every attribute. Both baseline and revised use the same draw.
        update : P(the set of reversed team pairs vs the baseline is exactly the probe's)
        core   : P(every one of the probe's reversed pairs is reversed)
        order  : P(the revised ranking is exactly the probe's)"""
    kind, tgt, v = ch
    rng = random.Random(f"{kind}|{tgt}|{v}|{d}|{scope}|{sorted(comp_ranges['L'])}|{sorted(syn_ranges['L'])}")
    true_b = perf(COMP, SYN, d)
    c2, s2 = apply_change(COMP, SYN, ch, d)
    true_r = perf(c2, s2, d)
    true_rev, true_ord = reversed_pairs(true_b, true_r), order(true_r)
    uniform = lambda lohi: float(lohi[0]) + float(lohi[1] - lohi[0]) * rng.random()
    same_update = same_order = core = 0
    for _ in range(n):
        comp = {r: {d: float(COMP[r][d])} for r in ROLES}
        syn = {p: float(SYN[p]) for p in PAIRS}
        if scope == 'all' or kind == 'competence':
            comp = {r: {d: uniform(comp_ranges[clev(COMP[r][d])])} for r in ROLES}
        if scope == 'all' or kind == 'synergy':
            syn = {p: uniform(syn_ranges[slev(SYN[p])]) for p in PAIRS}
        b = perf(comp, syn, d)
        new = uniform((comp_ranges if kind == 'competence' else syn_ranges)[level_of(kind, v)])
        comp, syn = apply_change(comp, syn, (kind, tgt, new), d)
        r = perf(comp, syn, d)
        rp = reversed_pairs(b, r)
        same_update += rp == true_rev
        core += true_rev <= rp
        same_order += order(r) == true_ord
    return {'update': same_update / n, 'core': core / n, 'order': same_order / n}


# ── one probe ─────────────────────────────────────────────────────────────────

def evaluate(ch, d) -> dict:
    """Every exact metric of one change applied on its own to the original tables in domain d."""
    kind, tgt, v = ch
    b = perf(COMP, SYN, d)
    c2, s2 = apply_change(COMP, SYN, ch, d)
    r = perf(c2, s2, d)
    bo, ro = order(b), order(r)
    gaps = [r[p] - r[q] for p, q in zip(ro, ro[1:])]
    near_b = {(p, q) for p, q in itertools.combinations(PAIRS, 2) if abs(b[p] - b[q]) < NEAR}
    near_r = {(p, q) for p, q in itertools.combinations(PAIRS, 2) if abs(r[p] - r[q]) < NEAR}
    orig = original_value(ch, d)
    lf, lt = level_of(kind, orig), level_of(kind, v)
    row = dict(kind=kind, domain=d, target=tgt if kind == 'competence' else key(tgt), orig=orig, new=v,
               lfrom=lf, lto=lt, step=LEVELS.index(lt) - LEVELS.index(lf),
               base=[key(p) for p in bo], rev=[key(p) for p in ro],
               base_scores={key(p): b[p] for p in bo}, rev_scores={key(p): r[p] for p in ro},
               K=len(reversed_pairs(b, r)), gaps=gaps, min_gap=min(gaps), tie=any(g == 0 for g in gaps),
               new_near=len(near_r - near_b), near_ties=_near_tie_labels(ro, r, b),
               extreme=any({bo.index(p), ro.index(p)} == {0, 5} for p in PAIRS),
               top_changed=bo[0] != ro[0], ch=ch)
    for cn, cr in COMP_RANGES.items():
        for sn, sr in SYN_RANGES.items():
            lo, hi = (cr if kind == 'competence' else sr)[lt]
            share, breaks = robust_changed(ch, d, lo, hi, ro)
            row[f'R_{cn}_{sn}'] = share
            if (cn, sn) == PRIMARY:
                row['breaks'] = breaks
    return row


def _near_tie_labels(ro, r, b) -> List[str]:
    """Adjacent revised pairs closer than NEAR, marked inherited (already < NEAR in the baseline) or NEW."""
    out = []
    for p, q in zip(ro, ro[1:]):
        if r[p] - r[q] < NEAR:
            out.append(f"{key(p)}/{key(q)} {float(r[p] - r[q]):.2f} "
                       f"({'inherited' if abs(b[p] - b[q]) < NEAR else 'NEW'})")
    return out


def candidates() -> List[dict]:
    out = []
    for d in DOMAINS:
        for r in ROLES:
            for lv in LEVELS:
                if lv != clev(COMP[r][d]):
                    out += [evaluate(('competence', r, v), d) for v in COMP_VALUES[lv]]
        for p in PAIRS:
            for lv in LEVELS:
                if lv != slev(SYN[p]):
                    out.append(evaluate(('synergy', p, SYN_VALUE[lv]), d))
    return [c for c in out if c['K'] >= 1 and not c['tie']]


CANDS = candidates()
RK = 'R_%s_%s' % PRIMARY


def _best_value(cands) -> List[dict]:
    """One value per (domain, kind, target, target level): max primary robustness, then min gap, then the value
    closest to the level's centre."""
    centre = {'L': 2, 'M': F('4.75'), 'H': 8}
    groups = defaultdict(list)
    for c in cands:
        groups[(c['domain'], c['kind'], c['target'], c['lto'])].append(c)
    return [max(v, key=lambda c: (c[RK], c['min_gap'], -abs(c['new'] - centre[c['lto']]))) for v in groups.values()]


POOL = _best_value(CANDS)


# ── configuration search ──────────────────────────────────────────────────────

def block_options(b) -> List[Tuple[dict, dict]]:
    d, kind = PERFORMANCE_RANKING_DOMAINS[b], BLOCK_KIND[b]
    cs = [c for c in POOL if c['domain'] == d and c['kind'] == kind]
    return [(x, y) for x, y in itertools.combinations(cs, 2) if x['target'] != y['target']]


def condition_features(opts: Sequence[Tuple[dict, dict]]) -> dict:
    """Summary of one condition's three blocks (opts in cooking, repairing, tennis order)."""
    probes = [p for o in opts for p in o]
    f = {'K_by_domain': tuple(sum(p['K'] for p in o) for o in opts)}
    f['K'] = sum(f['K_by_domain'])
    f['up'] = sum(p['step'] > 0 for p in probes)
    f['mixed_blocks'] = sum((o[0]['step'] > 0) != (o[1]['step'] > 0) for o in opts)
    f['med_start'] = sum(p['lfrom'] == 'M' for p in probes)
    f['med_target'] = sum(p['lto'] == 'M' for p in probes)
    f['two_step'] = sum(abs(p['step']) == 2 for p in probes)
    f['R_min'] = min(p[RK] for p in probes)
    f['R_mean'] = sum(p[RK] for p in probes) / len(probes)
    f['gap_min'] = min(p['min_gap'] for p in probes)
    f['new_near'] = sum(p['new_near'] for p in probes)
    f['extreme'] = sum(p['extreme'] for p in probes)
    return f


def condition_front(blocks, keep=15) -> Dict[tuple, list]:
    """{(K_by_domain, up, med_start, two_step): [(features, options), ...]} Pareto-reduced per bucket."""
    buckets = defaultdict(list)
    for combo in itertools.product(*(block_options(b) for b in blocks)):
        f = condition_features(combo)
        buckets[(f['K_by_domain'], f['up'], f['med_start'], f['two_step'])].append((f, combo))
    front = {}
    for k, items in buckets.items():
        items.sort(key=lambda t: (-t[0]['R_min'], -t[0]['gap_min'], t[0]['new_near'], -t[0]['R_mean']))
        kept = []
        for f, c in items:
            sig = (f['R_min'], f['gap_min'], -f['new_near'], f['mixed_blocks'])
            if not any(all(a >= b for a, b in zip(s, sig)) for s, _, _ in kept):
                kept.append((sig, f, c))
        front[k] = [(f, c) for _, f, c in kept[:keep]]
    return front


def criteria(fs, fc) -> tuple:
    """Lower is better on every element."""
    return (sum(abs(a - b) for a, b in zip(fs['K_by_domain'], fc['K_by_domain'])),   # Kendall per-domain mismatch
            -round(min(fs['R_min'], fc['R_min']), 3),                                # value robustness
            abs(fs['up'] - 3) + abs(fc['up'] - 3),                                   # up / down imbalance
            abs(fs['two_step'] - fc['two_step']),                                    # step-size mismatch
            fs['new_near'] + fc['new_near'] + fs['extreme'] + fc['extreme'],         # new near-ties, 1st↔6th
            fs['med_target'] + fc['med_target'])                                     # Medium targets


CRITERIA = ('kendall_domain_mismatch', 'neg_R_min', 'up_down_imbalance', 'step_mismatch',
            'new_near_ties_plus_extreme', 'medium_targets')


def frontier(per_bucket=3, max_kd=4) -> List[dict]:
    """Pareto front of joined configurations with the same (≥ 1) number of Medium-start probes per condition."""
    S, C = condition_front(SYN_BLOCKS), condition_front(COMP_BLOCKS)
    rows = []
    for ks, sf in S.items():
        for kc, cf in C.items():
            if ks[2] != kc[2] or ks[2] < 1:
                continue
            if sum(abs(a - b) for a, b in zip(ks[0], kc[0])) > max_kd:
                continue
            for fs, cs in sf[:per_bucket]:
                for fc, cc in cf[:per_bucket]:
                    rows.append(dict(crit=criteria(fs, fc), syn=fs, comp=fc, blocks=_by_block(cs, cc)))
    rows.sort(key=lambda r: r['crit'])
    front = []
    for r in rows:
        if not any(all(a <= b for a, b in zip(f['crit'], r['crit'])) for f in front):
            front.append(r)
    return front


def _by_block(cs, cc) -> Dict[int, Tuple[dict, dict]]:
    return dict(zip(SYN_BLOCKS + COMP_BLOCKS, tuple(cs) + tuple(cc)))


def select(front: Sequence[dict]) -> List[dict]:
    """The 2026-12-03 selection rule ("Inference-matched Balanced"): among frontier configurations with
        - identical up / down counts (3 / 3 in each condition),
        - identical numbers of two-level steps,
        - identical numbers of Medium-start probes, one upward and one downward in each condition,
        - no Medium targets, no new near-ties, no first↔last reversals,
    take the smallest Kendall per-domain mismatch, then the highest R_min. Returns every configuration that
    ties on both (the exporter asserts there is exactly one)."""
    ok = []
    for r in front:
        _, _, updown, step, near_ext, med_t = r['crit']
        if (updown, step, near_ext, med_t) != (0, 0, 0, 0):
            continue
        balanced_medium = True
        for blocks in (SYN_BLOCKS, COMP_BLOCKS):
            med = [p for b in blocks for p in r['blocks'][b] if p['lfrom'] == 'M']
            balanced_medium &= sorted(p['step'] > 0 for p in med) == [False, True]
        if balanced_medium:
            ok.append(r)
    if not ok:
        return []
    best = min(r['crit'][:2] for r in ok)
    return [r for r in ok if r['crit'][:2] == best]
