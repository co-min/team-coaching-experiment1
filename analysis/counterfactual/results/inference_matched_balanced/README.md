# Counterfactual probe configuration: Inference-matched Balanced (Configuration D, selected 2026-12-03)

Status: **in the task.** `config/ranking.py` `PROBE_CONDITIONS` holds these 12 probes in this order, looked up by
original block ID. It replaces Overall-balanced (`../overall_balanced/`, 2026-12-01), which paired one competence
and one synergy probe per block.

Tests: `tests/test_ranking.py` (`TestProbeConditionSchedule`, `TestSavedRankingCheck`,
`TestInferenceMatchedConditions`, `TestSharedBaselineScreen`, `TestInferenceMatchedScreen`, `TestRankingEventsScreen`)
and `tests/test_experiment_flow.py` (whole session, both groups).

Unchanged: the stimulus tables (competence and synergy), `PERFORMANCE_RANKING_DOMAINS`, block counterbalancing
(`BLOCK_ORDERS`), the learning trials' 10–60 feedback, the estimate and confidence pages, the shared-baseline ranking
flow, the ranking UI and the LabJack codes.

## Design

Each block's two probes change the attribute participants had to **infer** in that block:

| Blocks | Phase | Visible | Inferred = probed | Domains |
|---|---|---|---|---|
| 0, 2, 4 | phase_1 | competence | **synergy** | cooking, tennis, repairing |
| 1, 3, 5 | phase_2 | synergy | **competence** | repairing, cooking, tennis |

Each probe is applied on its own to the original latent tables, and both revised rankings start from the
participant's own baseline ranking. The reset screen between the two probes tells participants that the first change
no longer applies.

## The 12 probes (presentation order)

| Block | Domain | Probe 1 | Probe 2 | K (P1 / P2) |
|---|---|---|---|---|
| 0 | cooking | synergy A+B 1.0 → 0.8 (Medium → Low) | synergy B+D 0.8 → 1.4 (Low → High) | 1 / 3 |
| 1 | repairing | competence B 8.2 → 1.9 (High → Low) | competence C 5.1 → 8.5 (Medium → High) | 4 / 1 |
| 2 | tennis | synergy C+D 1.0 → 1.4 (Medium → High) | synergy B+C 1.4 → 0.8 (High → Low) | 2 / 2 |
| 3 | cooking | competence B 4.8 → 2.2 (Medium → Low) | competence D 7.5 → 1.9 (High → Low) | 3 / 2 |
| 4 | repairing | synergy B+C 1.4 → 0.8 (High → Low) | synergy A+D 0.8 → 1.4 (Low → High) | 2 / 2 |
| 5 | tennis | competence A 1.9 → 8.2 (Low → High) | competence B 2.0 → 8.2 (Low → High) | 3 / 1 |

Baselines (latent scores; shared by both probes of a block):
- cooking: A+C 14.98 > A+B 13.30 > A+D 12.80 > B+D 9.84 > B+C 9.80 > C+D 9.70
- repairing: B+C 18.62 > A+C 13.58 > A+B 12.80 > B+D 8.24 > C+D 7.20 > A+D 5.36
- tennis: B+C 13.58 > A+C 13.44 > C+D 13.10 > B+D 5.92 > A+D 5.84 > A+B 3.90

The revised rankings, latent scores, gaps and every robustness value per probe are in `selected_probes.csv` and
`report.md`. Before / after score and rank per team and probe are in `probe_scores.csv`.

## Files

| File | Contents |
|---|---|
| `selected_probes.csv` | The 12 probes: exact original and new values, levels, Kendall distance, baseline and revised rankings with latent scores, baseline 10–60 feedback, revised rank-coded equivalent, gaps, near-ties, robustness under all 6 range combinations, breakpoints, joint Monte Carlo robustness, the answer if the other probe were carried over |
| `probe_scores.csv` | 72 rows: each team's latent score, rank and 10–60 score before and after each probe |
| `configurations.csv` | The 5 compared configurations (C, D, E, F, G) and their summary metrics |
| `configuration_probes.csv` | Their 60 probes in presentation order |
| `candidates.csv` | All 112 eligible single-attribute changes of the inferred kind (K ≥ 1, no exact tie); `in_search_pool` marks the 48 used by the search |
| `search_frontier.csv` | The Pareto front of the configuration search (24 configurations) and the one the selection rule picks |
| `robustness_ranges.csv` | The level ranges assumed for robustness, and what each is based on |
| `displayed_scores.csv`, `near_ties_displayed.csv` | Baseline latent score → displayed 10–60 score, and every baseline team pair closer than 0.5 |
| `report.md` | Generated tables (do not edit by hand) |

Scripts (offline, never imported by the task):
- `analysis/counterfactual/inference_matched.py`: model, candidate enumeration, robustness, configuration search,
  selection rule.
- `analysis/counterfactual/export_inference_matched.py`: writes this folder. It asserts that `PROBE_CONDITIONS` is
  Configuration D in this order, that the selection rule returns exactly D, that every revised ranking computed here
  equals the task's own (`Attributes.with_change`, `kendall_distance`), and that `compute_scores` reproduces the task's
  feedback scores.

Reproduce from the repo root (about 15 s; the output is byte-identical between runs):

    python -m analysis.counterfactual.export_inference_matched

## Methods

**Latent performance.** Team score S(i, j) × (C_i(d) + C_j(d)) from the raw tables, computed exactly with fractions.
The ranking is in descending score order. No baseline or revised ranking has an exact tie.

**Kendall distance (K).** The number of team pairs whose order differs between the baseline and the revised ranking.

**Candidates.** Every change of one attribute of the block's inferred kind to another level. Competence: each table
value of the target level (Low 1.9 / 2.0 / 2.1 / 2.2, Medium 4.6 / 4.8 / 5.1 / 5.4, High 7.5 / 7.7 / 8.2 / 8.5).
Synergy: the target level's table value (0.8 / 1.0 / 1.4). A candidate is kept only if K ≥ 1 and it creates no exact
tie. Per (domain, target, target level), the search keeps the value with the highest primary robustness, then the
largest minimum gap.

**Robustness of the changed value (R_changed).** Participants see only the level, not the value. R_changed is the
share of the target level's range over which the revised ranking equals the probe's, with every other attribute at
its table value. It is exact: team scores are linear in the changed value, so the ranking can change only where two
team lines cross. These crossings are the reported breakpoints. The primary range combination is *design*
(competence) × *midpoint* (synergy).

**Joint robustness (Monte Carlo, 3000 draws, seeded per probe).** The changed value is drawn uniformly from its
target range. With scope *hidden*, every attribute of the block's inferred kind is also redrawn within its own level.
With scope *all*, every attribute is redrawn. The baseline and the revised ranking use the same draw.
- `update`: P(the set of reversed team pairs is exactly the probe's)
- `core`: P(all of the probe's reversed pairs are reversed)
- `order`: P(the revised ranking is exactly the probe's)

**Near-tie.** Two teams adjacent in the revised ranking whose scores differ by less than 0.5. A near-tie is
*inherited* if the pair was already that close in the baseline and *NEW* otherwise. A *first↔last reversal* is a team
moving from 1st to 6th or from 6th to 1st.

**Carryover check.** `answer_if_other_probe_carried_over` is the probe's correct answer if the block's other change
had wrongly been kept. For probe 2 this differs from the independent answer in all six blocks (K 1–4), so the saved
ground truth would reveal any carryover.

### Assumed robustness ranges (`robustness_ranges.csv`)

| Attribute | Range set | Low | Medium | High | Basis |
|---|---|---|---|---|---|
| competence | **design** (primary) | 1.0–3.0 | 3.5–6.0 | 6.5–9.0 | the task's colour rule (≤ 3 Low, ≤ 6 Medium), with a 0.5 margin at each cut-off |
| competence | observed | 1.9–2.2 | 4.6–5.4 | 7.5–8.5 | span of the table's values per level |
| synergy | narrow | 0.75–0.85 | 0.95–1.05 | 1.35–1.45 | **assumed** |
| synergy | **midpoint** (primary) | 0.7–0.9 | 0.9–1.2 | 1.2–1.6 | **assumed**, cut at the midpoints between 0.8 / 1.0 / 1.4 |
| synergy | wide | 0.5–0.9 | 0.9–1.2 | 1.2–2.0 | **assumed** |

The task defines synergy only as the three point values 0.8 / 1.0 / 1.4, so every synergy range is an assumption.
Synergy robustness is therefore reported under three range sets.

## Search and selection

1. **Per condition** (synergy blocks 0 / 4 / 2; competence blocks 3 / 1 / 5): every combination of two different
   targets per block. The combinations are bucketed by (K per domain, n upward, n Medium-start, n two-level steps) and
   Pareto-reduced on (minimum R_changed, minimum gap, new near-ties, mixed-direction blocks).
2. **Joined** across conditions with the same number (≥ 1) of Medium-start probes. The Pareto front is taken on these
   criteria, lower being better on each: K per-domain mismatch, −minimum R_changed, up / down imbalance, step-size
   mismatch, new near-ties + first↔last reversals, Medium targets. This gives 24 configurations
   (`search_frontier.csv`).
3. **Selection rule** (`inference_matched.select`):
   - keep configurations with identical up / down counts (3 / 3 per condition);
   - keep identical two-level-step counts;
   - require exactly two Medium-start probes per condition, one upward and one downward;
   - require no Medium targets, no new near-ties and no first↔last reversals;
   - among those, take the smallest K per-domain mismatch, then the highest minimum R_changed.

   The rule returns exactly one configuration, D. It still returns only D when the search keeps 5 or 15 configurations
   per bucket instead of 3.
4. **Order within a block.** The order was chosen so that carrying probe 1 over would change probe 2's answer
   (carryover detectable in every block), and then to alternate which direction comes first.

## Why Configuration D

| | C Kendall-matched | **D (selected)** | E Kendall-exact | F Kendall-close | G Medium-max |
|---|---|---|---|---|---|
| K synergy / competence (cook/rep/ten) | 3/4/3 / 5/5/3 | **4/4/4 / 5/5/4** | 8/3/4 / 8/3/4 | 4/4/4 / 4/5/4 | 4/2/4 / 4/2/4 |
| Up synergy / competence | 3 / 2 | **3 / 3** | 3 / 3 | 3 / 3 | 3 / 3 |
| Medium-start syn / comp (up + down) | 0 / 3 | **1+1 / 1+1** | 2+0 / 0+2 | 1+1 / 1+1 | 2+1 / 1+2 |
| Medium targets | 0 / 0 | **0 / 0** | 0 / 0 | 1 / 1 | 1 / 1 |
| Two-level steps | 6 / 3 | **4 / 4** | 4 / 4 | 3 / 3 | 2 / 2 |
| Min R_changed syn / comp | 0.93 / 0.80 | **0.80 / 0.80** | 0.96 / 0.83 | 0.80 / 0.80 | 0.80 / 0.83 |
| New near-ties / 1st↔6th | 0 / 0 | **0 / 0** | 1 / 1 | 0 / 0 | 1 / 0 |

D is the only configuration with all of the following:
- two probes of the inferred attribute in every block;
- comparable Kendall distances across conditions (12 vs 14) and domains (mismatch 1 / 1 / 0);
- identical up / down distributions (3 / 3 each);
- identical two-level-step counts (4 / 4);
- identical Medium-start distributions (one up and one down per condition) and no Medium targets;
- no new near-ties, no exact ties and no first↔last reversals;
- unchanged latent tables.

C has no synergy Medium-start probe and a 6 / 3 step-size mismatch. E and G add new near-ties or a reversal. F and G
need Medium targets.

## Displayed-score check (10–60)

The learning trials show `compute_scores`: each team's score rounded to 2 decimals, ranked within the domain
(1 = lowest) and multiplied by 10. Seven baseline team pairs are closer than 0.5 (`near_ties_displayed.csv`). **None of
them share a displayed score.** The 2-decimal scores are all distinct, so the six teams of each domain get 10, 20, …,
60 and the displayed order equals the latent order:

| Domain | Pair | Latent gap | Displayed |
|---|---|---|---|
| cooking | B+D / B+C | 0.04 | 30 / 20 |
| cooking | B+C / C+D | 0.10 | 20 / 10 |
| cooking | B+D / C+D | 0.14 | 30 / 10 |
| tennis | B+D / A+D | 0.08 | 30 / 20 |
| tennis | B+C / A+C | 0.14 | 60 / 50 |
| tennis | A+C / C+D | 0.34 | 50 / 40 |
| tennis | B+C / C+D | 0.48 | 60 / 40 |

The transform therefore makes these near-ties look like ordinary one-rank steps: a latent gap of 0.04 is shown
the same way as a gap of 3. Revised rankings are never shown as scores. Their 2-decimal scores are also tie-free
for all 12 probes, so their rank-coded equivalents (`revised_rank_coded_10_60`) follow the latent order too.

## Remaining limitations

1. **Inherited baseline near-ties.** Cooking B+D / B+C (0.04) and B+C / C+D (0.10), and tennis B+D / A+D (0.08),
   remain in several revised rankings (b0 P1 and P2, b2 P1 and P2, b5). They come from the tables, which are
   unchanged by design. They also limit joint robustness: the hidden-scope `core` is lowest for the tennis synergy
   probes (0.28, 0.33), cooking B → Low (0.34) and repairing B → Low (0.37).
2. **Synergy ranges are assumed.** b0 P1 (A+B → Low) holds over 80% of the midpoint Low range (breakpoints 0.729,
   0.737, 0.740) but only 40% of the wide range. b2 P2 and b4 P1 (B+C → Low) drop to 0.72 and 0.70 under the wide range.
3. **Competence value-dependence.** b1 P1 (B → 1.9) holds over 80% of design Low (breakpoint 2.6). b3 P1 (B → 2.2)
   holds over 90% (breakpoint 1.2).
4. **Direction within blocks.** Four blocks pair an upward and a downward change. Block 3 has two downward changes and
   block 5 has two upward ones. The counts are balanced only per condition.
5. **Kendall within blocks.** b0 (1 vs 3), b1 (4 vs 1), b5 (3 vs 1) pair a small and a large change. The totals are
   matched per domain, not per probe.
6. **Exact joint-robustness values** depend on the Monte Carlo seeds. They match the 2026-12-03 scratch analysis to
   within about ±0.02. Every exact metric (K, gaps, R_changed, breakpoints) is identical.

## Implementation (task code)

- `config/ranking.py`: `PROBE_CONDITIONS` is now a tuple of two `(kind, roles, value)` per block in presentation
  order. `PROBE_KIND_BY_PHASE` gives the inferred kind per phase. `PROBE_ORDERS` / `PROBE_KINDS` are removed.
- `task/ranking/assessments.py`: `block_conditions` returns an ordered list, and `block_probes` binds conditions to
  positions 1, 2. The baseline row's `probe_order` names the targets, e.g. `synergy:A+B>synergy:B+D`.
- Probe IDs: `ranking_id` = `b{block}_probe{position}_{kind}` (also the JSON file name), and the Neon label part is
  `PROBE{position}_{KIND}`. The two same-kind probes of a block never share an ID.
- `task/ranking/schedule.py`: `probe_condition_problems` replaces `probe_order_problems`. It checks that both probes
  change the inferred kind, that roles are valid and that the two targets differ. `saved_ranking_problems` now
  checks each revised row's kind **and target** at its position, and reports a `ranking_id` saved more than once.
- `rankings.csv` / JSON columns are unchanged. Only the content of `probe_order` changed (it now includes targets).
