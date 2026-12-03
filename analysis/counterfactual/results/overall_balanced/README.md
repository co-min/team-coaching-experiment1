# Counterfactual probe configuration: Overall-balanced (selected 2026-12-01)

Status: **superseded on 2026-12-03** by Inference-matched Balanced (`../inference_matched_balanced/README.md`),
which uses two probes of the inferred attribute per block. This was `config/ranking.py` `PROBE_CONDITIONS` from
2026-12-01 to 2026-12-03; `export_overall_balanced.py` now pins those values itself so this folder still
reproduces byte-identically.

This replaces configuration P1 (`../p1_selection_notes.md`, 2026-11-25). P1 was selected for the previous
synergy table (B+C = 0.8, B+D = 1.4). The table now has B+C = 1.4 and B+D = 0.8
(`stimuli/tables/synergy.csv`), and P1's ground truths no longer apply.

Unchanged: `PERFORMANCE_RANKING_DOMAINS`, `PROBE_ORDERS`, block counterbalancing (`BLOCK_ORDERS`), the feedback
mapping, the shared-baseline ranking flow and the ranking UI.

## Files

| File | Contents |
|---|---|
| `selected_probes.csv` | The 12 probes in presentation order: condition, levels, Kendall/footrule, baseline and revised rankings, latent scores, participant-facing baseline feedback, robustness, breakpoints, near-ties, group A/B positions, and what probe 2's answer would be if probe 1 were carried over |
| `candidates.csv` | All 80 candidates (68 competence values, 12 synergy flips) with the same metrics |
| `configurations.csv` | The 6 compared configurations and their summary metrics (`selected = 1` for Overall-balanced) |
| `baseline_rankings.csv` | Baseline latent score, feedback score (10–60) and gap per team and domain |
| `counterfactual_probes.html` | Standalone interactive page (open in a browser). Also published as the *Experiment 1 counterfactual probes* artifact (claude.ai/artifact/89Mh26zc3DLPioy74ZgaBQ) |

Reproduce from the repo root:

    python -m analysis.counterfactual.export_overall_balanced

The exporter computes everything from the stimulus tables with the task's own code (`load_stimuli`,
`load_attributes`, `Attributes.with_change`, `kendall_distance`). It asserts that `PROBE_CONDITIONS` is the
Overall-balanced set and that every probe changes the ranking without an exact tie. The page is
`analysis/counterfactual/overall_balanced_template.html` with the repo data injected.

## The 12 probes (presentation order)

| Block | Domain | Visible | Probe 1 | Probe 2 | K comp / syn |
|---|---|---|---|---|---|
| 0 | cooking | competence | D 7.5 → 1.9 (H→L) | A+D 0.8 → 1.4 (L→H) | 2 / 2 |
| 1 | repairing | synergy | B 8.2 → 1.9 (H→L) | A+D 0.8 → 1.4 (L→H) | **4 / 2** |
| 2 | tennis | competence | A+C 1.4 → 0.8 (H→L) | B 2.0 → 8.5 (L→H) | 1 / 1 |
| 3 | cooking | synergy | B+D 0.8 → 1.4 (L→H) | D 7.5 → 1.9 (H→L) | 2 / 3 |
| 4 | repairing | competence | B+D 0.8 → 1.4 (L→H) | B 8.2 → 1.9 (H→L) | **4 / 2** |
| 5 | tennis | synergy | B 2.0 → 8.5 (L→H) | B+C 1.4 → 0.8 (H→L) | 1 / 2 |

Baselines: cooking A+C > A+B > A+D > B+D > B+C > C+D; repairing B+C > A+C > A+B > B+D > C+D > A+D;
tennis B+C > A+C > C+D > B+D > A+D > A+B.

Verified (tests and exporter):
- All 12 probes change the correct ranking (K ≥ 1), with no exact tie in any baseline or revised ranking.
- Each probe is applied on its own to the original attributes. In every block, carrying probe 1 over would change
  probe 2's correct answer, so the tests would catch carryover. Both revised rankings start from the same baseline
  (screen test over all six blocks in group B order).
- The feedback order (rank × 10) equals the latent order in every domain.

## Why Overall-balanced

1. **Value-robust ground truth.** Participants see only the level, not the hidden value. Every revised ranking holds
   across at least 80% of its target level (Low 1.0–3.0, High 6.0–9.0), and 10 of 12 across 100%. In the closest
   alternatives (Distance-matched, Global-balance), some probes hold for only 13–34% of the level.
2. **No new near-ties, no exact ties, no first↔last reversals.** Direction-balanced needs A+C to drop from 1st to 6th.
3. **Direction within blocks.** Every block pairs one High→Low and one Low→High probe. 6 / 12 are High→Low,
   including 3 / 6 in each phase.
4. **Kendall balance without a one-sided pattern.** Competence 14, synergy 12. Competence is larger in 2 blocks and
   smaller in 2.
5. **Values participants have seen.** Every new value occurs in the stimulus tables (1.9, 8.5, 0.8, 1.4).

## Limitations

- **Kendall distance mismatch in Repairing.** Blocks 1 and 4 have competence K = 4 against synergy K = 2. Every
  repairing synergy probe gives K = 2. The only robust repairing competence probe (B High→Low) gives 4. In these
  blocks, a competence-vs-synergy difference is partly confounded with the size of the required update.
- **Change direction is confounded with domain and probe type.** Competence is 4 H→L / 2 L→H, and synergy is the
  mirror (2 / 4). Within a domain the pattern is fixed. Cooking and repairing competence probes are always H→L with
  L→H synergy probes, and tennis is the reverse. Direction effects cannot be separated from domain or probe-type
  effects.
- **Repeated competence manipulations across visible and hidden conditions.** The same competence change appears in
  both blocks of each domain: cooking D → 1.9 (block 0 competence visible, block 3 hidden), repairing B → 1.9
  (block 4 visible, block 1 hidden) and tennis B → 8.5 (block 2 visible, block 5 hidden). Each pair also shares the
  correct revised ranking. This gives a controlled visible-vs-hidden contrast, but participants may recognise the
  repeat or reuse their earlier answer. The pairs are three positions apart in both groups (A: 0 1 2 3 4 5;
  B: 1 0 5 4 3 2), and different animal sets are used. Synergy probes do not repeat within a domain.
- **Remaining value-dependent ranking.** Repairing B High→Low (blocks 1 and 4) has a breakpoint at 2.6. Values
  1.0–2.6 give A+C > B+C > C+D > A+B > A+D > B+D (80% of the Low range). Values 2.6–3.0 swap A+B and C+D. The probe
  uses 1.9, but a participant who imagines a Low value just under 3 has a different correct answer. All other
  probes hold across their whole level.
- **Inherited near-ties.** Baseline gaps under 0.5 remain in cooking (B+D/B+C 0.04, B+C/C+D 0.10) and tennis
  (B+C/A+C 0.14, A+C/C+D 0.34, B+D/A+D 0.08). They exist before any change. Feedback is rank-coded, so participants
  saw them as full 10-point steps.

## Data recorded for later scoring

Scoring is deliberately not part of this step. The screen test `TestOverallBalancedScreen` checks that every
ranking writes:
- the participant's own baseline (`final_ranking`, `rank1`–`rank6`), and for each revised ranking its start
  (`initial_ranking` = that baseline) and its submission
- response times: `first_key_rt`, `confirm_rt`, `total_rt`, `onset_global`, `confirm_global`, `change_rt`, and
  `reset_rt` (probe 2 only), plus every key press with its time in `ranking_events.csv`
- the condition: `probe_pos`, `probe_order`, `change_kind`, `change_roles`, `change_animals`, `change_domain`,
  `change_value`, `change_level_from` → `change_level`, `block_index`, `presentation_pos`, `counterbalance_group`,
  and the ground truth (`true_values`, `true_order`)

That is enough to score a revised ranking against the participant's own baseline (for example, movement toward the
correct update), which separates successful updating from keeping a baseline that was already accurate.
