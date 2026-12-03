"""
ranking.py
----------
Constants for the end-of-block ranking assessments (performance baseline,
counterfactual revision), run by main.run_block after the end estimate
(task.block.run_block_ranking).
"""

# ─── Performance ranking domain schedule ─────────────────────────────────────
# Domain of each block's performance ranking (baseline and revised), block 0 first.
# Fixed for every participant. Each domain appears once in a competence-visible
# (phase_1) block and once in a synergy-visible (phase_2) block, three blocks
# apart. Checked by task.ranking.schedule.ranking_domain_problems.
# Counterfactual probe conditions (PROBE_CONDITIONS below) are bound to these
# domains at run time (task.ranking.assessments.ProbeCondition).
PERFORMANCE_RANKING_DOMAINS = ('cooking', 'repairing', 'tennis', 'cooking', 'repairing', 'tennis')

# ─── Counterfactual probe kind ───────────────────────────────────────────────
# Both probes of a block change the attribute participants had to INFER in it:
# synergy in competence-visible (phase_1) blocks, competence in synergy-visible
# (phase_2) blocks. Checked by task.ranking.schedule.probe_condition_problems.
PROBE_KIND_BY_PHASE = {'phase_1': 'synergy', 'phase_2': 'competence'}

# ─── Counterfactual probe conditions (Inference-matched Balanced, 2026-12-03) ─
# Two probes per block, block 0 first, in presentation order:
#     (kind, role codes, new value)
# Values are on the original stimulus-table scale and all occur in the tables.
# A competence change applies to the block's ranking domain (above); a synergy
# change has no domain. Each change is applied on its own to the original
# attributes, and both revised rankings start from the participant's own
# baseline. Participants see only the old and new level (low / medium / high),
# never the value. Roles A–D are mapped to the block's animals at run time.
# Looked up by original block ID (task.ranking.assessments.block_conditions);
# the probe ID is b{block}_probe{position}_{kind}, so the two probes of a block
# never share an ID even though they share a kind.
#
# Why Inference-matched Balanced (Configuration D; replaces Overall-balanced of
# 2026-12-01, which paired one competence and one synergy probe per block):
#   - two probes of the inferred attribute in every block
#   - Kendall distance synergy 4/4/4 = 12 vs competence 5/5/4 = 14
#     (cooking / repairing / tennis)
#   - 3 upward / 3 downward in each condition; 4 two-level steps in each
#   - 2 Medium-start probes in each condition, one upward and one downward;
#     no Medium targets
#   - no new near-ties (< 0.5), no exact ties, no first↔last reversals
#   - every revised ranking holds over ≥ 80% of its target level (design
#     competence bands / midpoint synergy ranges); latent tables unchanged
# Known limitations (details: analysis/counterfactual/results/inference_matched_balanced/README.md):
#   inherited baseline near-ties (cooking B+D/B+C 0.04, tennis B+D/A+D 0.08);
#   synergy robustness depends on ASSUMED synergy ranges (the task defines only
#   0.8 / 1.0 / 1.4); direction within blocks is mixed in 4 of 6 blocks
#   (b3 both down, b5 both up); synergy b0 A+B→Low holds over 80% of the midpoint
#   range but only 40% of the wide one.
#
#                                                 change                    levels   K
PROBE_CONDITIONS = (
    (('synergy',    ('A', 'B'), 0.8),       # b0  cooking    A+B 1.0→0.8   M→L      1
     ('synergy',    ('B', 'D'), 1.4)),      #                B+D 0.8→1.4   L→H      3
    (('competence', ('B',),     1.9),       # b1  repairing  B 8.2→1.9     H→L      4
     ('competence', ('C',),     8.5)),      #                C 5.1→8.5     M→H      1
    (('synergy',    ('C', 'D'), 1.4),       # b2  tennis     C+D 1.0→1.4   M→H      2
     ('synergy',    ('B', 'C'), 0.8)),      #                B+C 1.4→0.8   H→L      2
    (('competence', ('B',),     2.2),       # b3  cooking    B 4.8→2.2     M→L      3
     ('competence', ('D',),     1.9)),      #                D 7.5→1.9     H→L      2
    (('synergy',    ('B', 'C'), 0.8),       # b4  repairing  B+C 1.4→0.8   H→L      2
     ('synergy',    ('A', 'D'), 1.4)),      #                A+D 0.8→1.4   L→H      2
    (('competence', ('A',),     8.2),       # b5  tennis     A 1.9→8.2     L→H      3
     ('competence', ('B',),     8.2)),      #                B 2.0→8.2     L→H      1
)

# ─── Input ───────────────────────────────────────────────────────────────────
# Logical action → keys. Ranking screens only ever see actions, so an MRI
# response box can be swapped in by editing this map (or replacing KeySource).
#   up / down : move the cursor (revised ranking, while holding: move the item)
#   select    : sequential — place the item at the next rank
#               revised    — pick up / put down the item under the cursor
#   undo      : sequential — take back the last placed item
#               revised    — revert the last one-step move
#   confirm   : submit; only accepted once the ranking is complete (and, in
#               the revised ranking, while nothing is held)
#   quit      : abort the session (ranking is saved with status 'aborted')
# confirm must not share a key with select / undo / up / down.
RANKING_KEYS = {
    'up':      ['up'],
    'down':    ['down'],
    'select':  ['space'],
    'undo':    ['backspace'],
    'confirm': ['return'],
    'quit':    ['escape'],
}

# Participant-facing names for keys in on-screen hints.
KEY_DISPLAY = {
    'up': '↑', 'down': '↓', 'left': '←', 'right': '→',
    'space': 'Space', 'backspace': 'Backspace', 'return': 'Enter', 'escape': 'Esc',
}

# ─── Timing ──────────────────────────────────────────────────────────────────
# RANKING_MAX_TIME: None for the behavioural experiment. If set, a baseline that
# times out is saved as partial with status 'timeout' (never filled in) and the
# block's revised rankings are skipped.
RANKING_MAX_TIME   = None   # seconds per ranking screen; None = no deadline
CONFIRM_FEEDBACK_S = 0.5    # confirmed ranking stays on screen this long (no input)

# ─── Text size ───────────────────────────────────────────────────────────────
# Multiplies every text height on the ranking / change / reset screens
# (task/ranking/view.py). 1.0 = original size.
TEXT_SCALE = 1.2

# ─── Colours ─────────────────────────────────────────────────────────────────
# Red / yellow / green are reserved for the competence & synergy hints
# (low / medium / high), so the ranking UI stays neutral.
CURSOR_COLOR    = '#00d9ff'   # same highlight as the trial arrow keys (task/keyboard.py)
HELD_COLOR      = 'white'
CONFIRMED_COLOR = '#bdbdbd'
TITLE_COLOR     = 'white'
CARD_COLOR      = '#3a3a3a'
SLOT_COLOR      = '#555555'
DIM_TEXT_COLOR  = '#9e9e9e'
