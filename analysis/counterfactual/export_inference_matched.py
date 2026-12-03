"""
export_inference_matched.py
---------------------------
OFFLINE export of the Inference-matched Balanced counterfactual probe configuration (Configuration D, selected
2026-12-03; not imported by the task). Recomputes every candidate, the configuration search and the five
compared configurations from the stimulus tables (analysis.counterfactual.inference_matched + the task's own
Attributes / kendall_distance / compute_scores), checks that config/ranking.py PROBE_CONDITIONS is
Configuration D in the same probe order, and writes:

    python -m analysis.counterfactual.export_inference_matched   # → results/inference_matched_balanced/

Output
    candidates.csv            every eligible single-attribute change of a block's inferred kind (K ≥ 1, no tie)
    search_frontier.csv       the Pareto front of the configuration search and which one the selection rule picks
    configurations.csv        the five compared configurations (C, D, E, F, G) and their summary metrics
    configuration_probes.csv  their 60 probes in presentation order
    selected_probes.csv       Configuration D's 12 probes: exact original / new values, levels, Kendall distance,
                              baseline and revised rankings with latent scores, gaps, near-ties, robustness under
                              every assumed range, joint Monte Carlo robustness, carryover check
    probe_scores.csv          72 rows: before / after latent score, rank and rank-coded score per team and probe
    robustness_ranges.csv     the level ranges assumed for the robustness measures
    displayed_scores.csv      baseline latent score → the learning trials' 10–60 feedback score, per team
    near_ties_displayed.csv   every baseline team pair closer than 0.5 and its two displayed scores
    report.md                 the tables above in readable form (generated; README.md is written by hand)
"""

import csv
import itertools
from fractions import Fraction as F
from typing import Dict, List, Tuple

from analysis.counterfactual import inference_matched as M
from config.paths import ROOT_DIR
from config.ranking import PERFORMANCE_RANKING_DOMAINS, PROBE_CONDITIONS
from config.settings import BLOCK_ORDERS, BLOCK_PHASES, DOMAINS
from recording.stimuli_loader import compute_scores
from task.ranking.items import Change, kendall_distance

OUT_DIR = ROOT_DIR / "analysis" / "counterfactual" / "results" / "inference_matched_balanced"
SELECTED = 'D'
S_, C_ = 'synergy', 'competence'

# The five configurations compared on 2026-12-03, probes in presentation order. The order within a block was
# chosen so that carrying probe 1 over would change probe 2's correct answer (carryover is detectable in
# every block), then to alternate which direction comes first.
CONFIGS = {
    'C': {0: [(S_, 'A+D', 1.4), (S_, 'B+C', 0.8)], 1: [(C_, 'B', 1.9), (C_, 'C', 8.5)],
          2: [(S_, 'B+C', 0.8), (S_, 'A+D', 1.4)], 3: [(C_, 'D', 1.9), (C_, 'B', 1.9)],
          4: [(S_, 'A+D', 1.4), (S_, 'B+C', 0.8)], 5: [(C_, 'B', 8.5), (C_, 'D', 1.9)]},
    'D': {0: [(S_, 'A+B', 0.8), (S_, 'B+D', 1.4)], 1: [(C_, 'B', 1.9), (C_, 'C', 8.5)],
          2: [(S_, 'C+D', 1.4), (S_, 'B+C', 0.8)], 3: [(C_, 'B', 2.2), (C_, 'D', 1.9)],
          4: [(S_, 'B+C', 0.8), (S_, 'A+D', 1.4)], 5: [(C_, 'A', 8.2), (C_, 'B', 8.2)]},
    'E': {0: [(S_, 'A+C', 0.8), (S_, 'B+D', 1.4)], 1: [(C_, 'A', 1.9), (C_, 'C', 2.1)],
          2: [(S_, 'C+D', 1.4), (S_, 'B+C', 0.8)], 3: [(C_, 'D', 1.9), (C_, 'C', 8.2)],
          4: [(S_, 'B+C', 0.8), (S_, 'C+D', 1.4)], 5: [(C_, 'A', 8.2), (C_, 'B', 8.2)]},
    'F': {0: [(S_, 'A+B', 0.8), (S_, 'B+D', 1.4)], 1: [(C_, 'B', 1.9), (C_, 'C', 8.5)],
          2: [(S_, 'C+D', 1.4), (S_, 'B+C', 1.0)], 3: [(C_, 'B', 2.2), (C_, 'D', 4.8)],
          4: [(S_, 'B+C', 0.8), (S_, 'A+D', 1.4)], 5: [(C_, 'A', 8.2), (C_, 'B', 8.2)]},
    'G': {0: [(S_, 'A+B', 0.8), (S_, 'B+D', 1.4)], 1: [(C_, 'C', 8.5), (C_, 'A', 1.9)],
          2: [(S_, 'C+D', 1.4), (S_, 'B+C', 0.8)], 3: [(C_, 'B', 2.2), (C_, 'D', 4.8)],
          4: [(S_, 'A+C', 1.0), (S_, 'C+D', 1.4)], 5: [(C_, 'A', 8.2), (C_, 'B', 8.2)]},
}
NAMES = {'C': 'Kendall-matched (2026-12-03 first proposal)', 'D': 'Inference-matched Balanced (selected)',
         'E': 'Kendall-exact', 'F': 'Kendall-close', 'G': 'Medium-max (3 / 3)'}


# ── small helpers ─────────────────────────────────────────────────────────────

def _g(x, nd=4) -> str:
    return f"{round(float(x), nd):g}"


def _ch(spec):
    kind, tgt, v = spec
    return (kind, tuple(tgt.split('+')) if kind == S_ else tgt, F(str(v)))


def _task_change(b, spec) -> Change:
    kind, tgt, v = spec
    return Change(kind, tuple(tgt.split('+')), v, domain=PERFORMANCE_RANKING_DOMAINS[b] if kind == C_ else None)


def _task_order(attrs, d) -> List[str]:
    return ['+'.join(t) for t in sorted(M.PAIRS, key=lambda t: (-attrs.performance(t, d), t))]


def _rank_coded(scores: Dict[str, F]) -> Dict[str, int]:
    """compute_scores' rule on one domain: rank among the six teams (1 = lowest) × 10, on 2-decimal scores."""
    raw = {t: round(float(s), 2) for t, s in scores.items()}
    ordered = sorted((tuple(t.split('+')) for t in raw), key=lambda p: raw['+'.join(p)])   # stable, role order
    return {'+'.join(p): 10 * (i + 1) for i, p in enumerate(ordered)}


def _scores_text(order, scores) -> str:
    return ';'.join(f"{t}:{_g(scores[t])}" for t in order)


def _write(name, rows: List[dict]) -> None:
    with open(OUT_DIR / name, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


_JOINT = {}


def _joint(ch, d, cn, sn, scope):
    k = (ch, d, cn, sn, scope)
    if k not in _JOINT:
        _JOINT[k] = M.robust_joint(ch, d, M.COMP_RANGES[cn], M.SYN_RANGES[sn], scope)
    return _JOINT[k]


# ── one configuration ─────────────────────────────────────────────────────────

def probes_of(name) -> List[dict]:
    """The configuration's 12 probes in presentation order, with every metric."""
    cfg, out = CONFIGS[name], []
    for b in range(6):
        d = PERFORMANCE_RANKING_DOMAINS[b]
        specs = cfg[b]
        assert M.BLOCK_KIND[b] == specs[0][0] == specs[1][0], (name, b)
        for pos, spec in enumerate(specs, start=1):
            row = M.evaluate(_ch(spec), d)
            assert _task_order(M._TASK.with_change(_task_change(b, spec)), d) == row['rev'], (name, b, spec)
            assert kendall_distance(row['base'], row['rev']) == row['K'], (name, b, spec)
            # this probe's correct answer if the block's other probe were carried over (task code); for probe 2
            # this is the carryover the task must avoid, for probe 1 the same check with the order reversed
            other = specs[2 - pos]
            stacked = _task_order(M._TASK.with_change(_task_change(b, other)).with_change(_task_change(b, spec)), d)
            row.update(block=b, pos=pos, spec=spec, carried=stacked, K_carry=kendall_distance(row['rev'], stacked))
            out.append(row)
    return out


def summary(name, probes) -> dict:
    syn = [p for p in probes if p['kind'] == S_]
    comp = [p for p in probes if p['kind'] == C_]
    k_dom = lambda ps: [sum(p['K'] for p in ps if p['domain'] == d) for d in DOMAINS]
    by_block = {b: [p for p in probes if p['block'] == b] for b in range(6)}
    mixed = lambda blocks: sum((by_block[b][0]['step'] > 0) != (by_block[b][1]['step'] > 0) for b in blocks)
    med = lambda ps, up: sum(p['lfrom'] == 'M' and (p['step'] > 0) == up for p in ps)
    rmin = lambda ps: min(p[M.RK] for p in ps)
    core = lambda ps: sum(_joint(p['ch'], p['domain'], *M.PRIMARY, 'hidden')['core'] for p in ps) / len(ps)
    ks, kc = k_dom(syn), k_dom(comp)
    return {
        'config': name, 'label': NAMES[name], 'selected': int(name == SELECTED),
        'K_synergy_cook_rep_ten': '/'.join(map(str, ks)), 'K_synergy_total': sum(ks),
        'K_competence_cook_rep_ten': '/'.join(map(str, kc)), 'K_competence_total': sum(kc),
        'K_domain_mismatch': sum(abs(a - b) for a, b in zip(ks, kc)),
        'up_synergy': sum(p['step'] > 0 for p in syn), 'up_competence': sum(p['step'] > 0 for p in comp),
        'mixed_direction_blocks_syn': mixed(M.SYN_BLOCKS), 'mixed_direction_blocks_comp': mixed(M.COMP_BLOCKS),
        'medium_start_up_syn': med(syn, True), 'medium_start_down_syn': med(syn, False),
        'medium_start_up_comp': med(comp, True), 'medium_start_down_comp': med(comp, False),
        'medium_target_syn': sum(p['lto'] == 'M' for p in syn), 'medium_target_comp': sum(p['lto'] == 'M' for p in comp),
        'two_level_steps_syn': sum(abs(p['step']) == 2 for p in syn),
        'two_level_steps_comp': sum(abs(p['step']) == 2 for p in comp),
        'R_changed_min_syn': _g(rmin(syn), 3), 'R_changed_min_comp': _g(rmin(comp), 3),
        'joint_hidden_core_mean_syn': _g(core(syn), 3), 'joint_hidden_core_mean_comp': _g(core(comp), 3),
        'min_adjacent_gap': _g(min(p['min_gap'] for p in probes), 3),
        'new_near_ties': sum(p['new_near'] for p in probes),
        'first_last_reversals': sum(p['extreme'] for p in probes),
        'carryover_detectable_blocks': sum(p['K_carry'] > 0 for p in probes if p['pos'] == 2),
    }


def probe_row(p, detailed=False) -> dict:
    b, d = p['block'], p['domain']
    kind = p['kind']
    row = {
        'block_id': b, 'phase': BLOCK_PHASES[b], 'inferred_attribute': kind, 'domain': d,
        'position_group_A': BLOCK_ORDERS['A'].index(b), 'position_group_B': BLOCK_ORDERS['B'].index(b),
        'probe_pos': p['pos'], 'probe_id': f"b{b}_probe{p['pos']}_{kind}", 'target': p['target'],
        'original_value': _g(p['orig']), 'new_value': _g(p['new']),
        'original_level': M.LEVEL_NAME[p['lfrom']], 'new_level': M.LEVEL_NAME[p['lto']],
        'level_step': p['step'], 'direction': 'up' if p['step'] > 0 else 'down',
        'kendall_distance': p['K'],
        'baseline_ranking': '>'.join(p['base']), 'revised_ranking': '>'.join(p['rev']),
        'min_adjacent_gap': _g(p['min_gap'], 3),
        'near_ties_lt_0.5': '; '.join(p['near_ties']), 'new_near_ties': p['new_near'],
        'first_last_reversal': int(p['extreme']), 'top_changed': int(p['top_changed']),
        f'R_changed_{M.PRIMARY[0]}_{M.PRIMARY[1]}': _g(p[M.RK], 3),
        'breakpoints_primary': ' '.join(_g(x, 3) for x in p['breaks']),
    }
    if not detailed:
        return row
    row['baseline_latent'] = _scores_text(p['base'], p['base_scores'])
    row['revised_latent'] = _scores_text(p['rev'], p['rev_scores'])
    row['baseline_feedback_10_60'] = ';'.join(f"{t}:{M.STIM.scores[tuple(t.split('+'))][d]:g}" for t in p['base'])
    coded = _rank_coded(p['rev_scores'])
    row['revised_rank_coded_10_60'] = ';'.join(f"{t}:{coded[t]}" for t in p['rev'])
    row['revised_gaps'] = ' '.join(_g(g, 3) for g in p['gaps'])
    for cn in M.COMP_RANGES:
        for sn in M.SYN_RANGES:
            row[f'R_changed_{cn}_{sn}'] = _g(p[f'R_{cn}_{sn}'], 3)
    for cn, sn in (M.PRIMARY,) + M.ALT_RANGES:
        j = _joint(p['ch'], d, cn, sn, 'hidden')
        row[f'joint_hidden_update_{cn}_{sn}'] = _g(j['update'], 3)
        row[f'joint_hidden_core_{cn}_{sn}'] = _g(j['core'], 3)
        row[f'joint_hidden_order_{cn}_{sn}'] = _g(j['order'], 3)
    row['joint_all_update_design_midpoint'] = _g(_joint(p['ch'], d, *M.PRIMARY, 'all')['update'], 3)
    row['answer_if_other_probe_carried_over'] = '>'.join(p['carried'])
    row['kendall_independent_vs_carried'] = p['K_carry']
    return row


# ── checks against the task ───────────────────────────────────────────────────

def check_live_config(probes) -> None:
    """config/ranking.py PROBE_CONDITIONS must be Configuration D, probe for probe, in the same order."""
    assert len(PROBE_CONDITIONS) == 6
    for b in range(6):
        live = [(kind, tuple(roles), value) for kind, roles, value in PROBE_CONDITIONS[b]]
        want = [(kind, tuple(tgt.split('+')), v) for kind, tgt, v in CONFIGS[SELECTED][b]]
        assert live == want, (b, live, want)
    for p in probes:
        assert p['K'] >= 1 and not p['tie'] and p['new_near'] == 0 and not p['extreme'], p['spec']
        assert len({round(float(v), 2) for v in p['rev_scores'].values()}) == 6, p['spec']   # no 2-decimal tie


def displayed_scores() -> Tuple[List[dict], List[dict]]:
    """Baseline latent score → the 10–60 feedback score participants see on learning trials."""
    task_scores = compute_scores(M._TASK.competence, M._TASK.synergy)
    assert task_scores == M.STIM.scores
    teams, pairs = [], []
    for d in DOMAINS:
        latent = M.perf(M.COMP, M.SYN, d)
        ordered = M.order(latent)
        raw2 = {p: round(float(latent[p]), 2) for p in M.PAIRS}
        assert len(set(raw2.values())) == 6, d                         # no tie after compute_scores' rounding
        assert sorted(M.STIM.scores[p][d] for p in M.PAIRS) == [10.0, 20.0, 30.0, 40.0, 50.0, 60.0], d
        for i, p in enumerate(ordered):
            nxt = ordered[i + 1] if i + 1 < 6 else None
            teams.append({'domain': d, 'latent_rank': i + 1, 'team': M.key(p), 'latent': _g(latent[p]),
                          'score_2dp': f"{raw2[p]:.2f}", 'feedback_10_60': f"{M.STIM.scores[p][d]:g}",
                          'gap_to_next': _g(latent[p] - latent[nxt], 3) if nxt else '',
                          'near_tie_with_next': int(bool(nxt) and latent[p] - latent[nxt] < M.NEAR)})
        for p, q in itertools.combinations(ordered, 2):
            if latent[p] - latent[q] < M.NEAR:
                fp, fq = M.STIM.scores[p][d], M.STIM.scores[q][d]
                pairs.append({'domain': d, 'higher': M.key(p), 'lower': M.key(q),
                              'adjacent': int(ordered.index(q) == ordered.index(p) + 1),
                              'latent_gap': _g(latent[p] - latent[q], 3),
                              'higher_2dp': f"{raw2[p]:.2f}", 'lower_2dp': f"{raw2[q]:.2f}",
                              'higher_displayed': f"{fp:g}", 'lower_displayed': f"{fq:g}",
                              'identical_displayed': int(fp == fq), 'displayed_order_matches_latent': int(fp > fq)})
    return teams, pairs


def ranges_rows() -> List[dict]:
    status = {'design': 'task colour rule (cut-offs 3 and 6) with a 0.5 margin', 'observed': 'span of table values',
              'narrow': 'ASSUMED', 'midpoint': 'ASSUMED (cut at the midpoints 0.9 and 1.2)', 'wide': 'ASSUMED'}
    rows = []
    for attr, table in (('competence', M.COMP_RANGES), ('synergy', M.SYN_RANGES)):
        for name, levels in table.items():
            for lv, (lo, hi) in levels.items():
                rows.append({'attribute': attr, 'range_set': name, 'level': M.LEVEL_NAME[lv], 'low': _g(lo),
                             'high': _g(hi), 'primary': int(name in M.PRIMARY), 'basis': status[name]})
    return rows


# ── report.md ─────────────────────────────────────────────────────────────────

def _md_table(rows: List[dict], cols: List[str]) -> List[str]:
    out = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    for r in rows:
        out.append('| ' + ' | '.join(str(r[c]) for c in cols) + ' |')
    return out


def report(configs, selected_rows, near_pairs, front_rows) -> str:
    L = ['# Inference-matched Balanced: generated tables', '',
         'Generated by `python -m analysis.counterfactual.export_inference_matched`. Do not edit by hand; '
         'the rationale and limitations are in README.md.', '', '## Compared configurations', '']
    L += _md_table(configs, ['config', 'label', 'K_synergy_cook_rep_ten', 'K_competence_cook_rep_ten',
                             'K_domain_mismatch', 'up_synergy', 'up_competence', 'medium_start_up_syn',
                             'medium_start_down_syn', 'medium_start_up_comp', 'medium_start_down_comp',
                             'medium_target_syn', 'medium_target_comp', 'two_level_steps_syn',
                             'two_level_steps_comp', 'R_changed_min_syn', 'R_changed_min_comp',
                             'joint_hidden_core_mean_syn', 'joint_hidden_core_mean_comp', 'new_near_ties',
                             'first_last_reversals', 'carryover_detectable_blocks'])
    L += ['', '## Search frontier', '', 'Lower is better on every criterion. `selected` marks the configuration '
          'the selection rule (inference_matched.select) returns.', '']
    L += _md_table(front_rows, ['rank', 'selected', *M.CRITERIA, 'medium_start_per_condition', 'probes'])
    L += ['', '## Configuration D: the 12 probes (presentation order)', '']
    for r in selected_rows:
        r['change'] = f"{r['target']} {r['original_value']} → {r['new_value']}"
        r['levels'] = f"{r['original_level']} → {r['new_level']}"
        r['R alt (obs·narrow / design·wide)'] = f"{r['R_changed_observed_narrow']} / {r['R_changed_design_wide']}"
    L += _md_table(selected_rows, ['probe_id', 'domain', 'change', 'levels', 'kendall_distance',
                                   'baseline_latent', 'revised_latent', 'min_adjacent_gap', 'near_ties_lt_0.5',
                                   'R_changed_design_midpoint', 'breakpoints_primary',
                                   'R alt (obs·narrow / design·wide)', 'joint_hidden_core_design_midpoint',
                                   'joint_hidden_update_design_midpoint', 'kendall_independent_vs_carried'])
    L += ['', '## Baseline near-ties and the displayed 10–60 scores', '']
    L += _md_table(near_pairs, ['domain', 'higher', 'lower', 'adjacent', 'latent_gap', 'higher_2dp', 'lower_2dp',
                                'higher_displayed', 'lower_displayed', 'identical_displayed'])
    n_ident = sum(r['identical_displayed'] for r in near_pairs)
    L += ['', f"{len(near_pairs)} baseline pairs are closer than 0.5; {n_ident} of them share a displayed score. "
          "compute_scores ranks the six teams of a domain (scores rounded to 2 decimals, no ties) and shows "
          "rank × 10, so every team has a different displayed score and the displayed order equals the "
          "latent order."]
    return '\n'.join(L) + '\n'


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_probes = {name: probes_of(name) for name in CONFIGS}
    selected = all_probes[SELECTED]
    check_live_config(selected)

    front = M.frontier()
    chosen = M.select(front)
    assert len(chosen) == 1, len(chosen)
    chosen_targets = {b: sorted(p['target'] for p in chosen[0]['blocks'][b]) for b in range(6)}
    assert chosen_targets == {b: sorted(t for _, t, _ in CONFIGS[SELECTED][b]) for b in range(6)}

    _write('candidates.csv', _candidate_rows())
    front_rows = []
    for i, r in enumerate(front, start=1):
        front_rows.append({'rank': i, 'selected': int(r is chosen[0]), **dict(zip(M.CRITERIA, r['crit'])),
                           'medium_start_per_condition': f"{r['syn']['med_start']}/{r['comp']['med_start']}",
                           'probes': '; '.join(f"b{b}: " + ', '.join(
                               f"{p['target']} {_g(p['orig'])}→{_g(p['new'])}" for p in r['blocks'][b])
                               for b in range(6))})
    _write('search_frontier.csv', front_rows)
    configs = [summary(name, all_probes[name]) for name in CONFIGS]
    _write('configurations.csv', configs)
    _write('configuration_probes.csv', [{'config': name, **probe_row(p)} for name in CONFIGS
                                        for p in all_probes[name]])
    selected_rows = [probe_row(p, detailed=True) for p in selected]
    _write('selected_probes.csv', selected_rows)
    _write('probe_scores.csv', _score_rows(selected))
    _write('robustness_ranges.csv', ranges_rows())
    teams, near_pairs = displayed_scores()
    _write('displayed_scores.csv', teams)
    _write('near_ties_displayed.csv', near_pairs)
    with open(OUT_DIR / 'report.md', 'w', encoding='utf-8') as f:
        f.write(report(configs, [dict(r) for r in selected_rows], near_pairs, front_rows))
    print(f"wrote {OUT_DIR}")
    for c in configs:
        print(c['config'], c['K_synergy_total'], c['K_competence_total'], c['R_changed_min_syn'],
              c['R_changed_min_comp'])
    print('near-ties sharing a displayed score:', sum(r['identical_displayed'] for r in near_pairs))


def _candidate_rows() -> List[dict]:
    rows = []
    for c in M.CANDS:
        rows.append({'kind': c['kind'], 'domain': c['domain'],
                     'inferred_in_blocks': ' '.join(str(b) for b in range(6)
                                                    if PERFORMANCE_RANKING_DOMAINS[b] == c['domain']
                                                    and M.BLOCK_KIND[b] == c['kind']),
                     'target': c['target'], 'original_value': _g(c['orig']), 'new_value': _g(c['new']),
                     'original_level': M.LEVEL_NAME[c['lfrom']], 'new_level': M.LEVEL_NAME[c['lto']],
                     'level_step': c['step'], 'kendall_distance': c['K'],
                     'revised_ranking': '>'.join(c['rev']), 'min_adjacent_gap': _g(c['min_gap'], 3),
                     'new_near_ties': c['new_near'], 'first_last_reversal': int(c['extreme']),
                     **{f'R_changed_{cn}_{sn}': _g(c[f'R_{cn}_{sn}'], 3)
                        for cn in M.COMP_RANGES for sn in M.SYN_RANGES},
                     'breakpoints_primary': ' '.join(_g(x, 3) for x in c['breaks']),
                     'in_search_pool': int(any(c is p for p in M.POOL))})
    return rows


def _score_rows(probes) -> List[dict]:
    rows = []
    for p in probes:
        coded_b, coded_r = _rank_coded(p['base_scores']), _rank_coded(p['rev_scores'])
        for team in sorted(p['base_scores']):
            rb, rr = p['base'].index(team) + 1, p['rev'].index(team) + 1
            rows.append({'probe_id': f"b{p['block']}_probe{p['pos']}_{p['kind']}", 'block_id': p['block'],
                         'domain': p['domain'], 'probe_pos': p['pos'],
                         'change': f"{p['target']} {_g(p['orig'])}->{_g(p['new'])}", 'team': team,
                         'baseline_latent': _g(p['base_scores'][team]), 'baseline_rank': rb,
                         'baseline_feedback_10_60': f"{M.STIM.scores[tuple(team.split('+'))][p['domain']]:g}",
                         'revised_latent': _g(p['rev_scores'][team]), 'revised_rank': rr,
                         'revised_rank_coded_10_60': coded_r[team], 'rank_change': rb - rr,
                         'score_change': _g(p['rev_scores'][team] - p['base_scores'][team])})
            assert coded_b[team] == M.STIM.scores[tuple(team.split('+'))][p['domain']]
    return rows


if __name__ == '__main__':
    main()
