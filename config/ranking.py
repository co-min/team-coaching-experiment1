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

# ─── Counterfactual probe order ──────────────────────────────────────────────
# Attribute changed by probe 1 and probe 2 of each block, block 0 first.
# Attached to the original block ID (not the presentation position), fixed for
# every participant. 3 competence-first / 3 synergy-first blocks; both orders
# occur in each phase and for each ranking domain.
# Checked by task.ranking.schedule.probe_order_problems.
PROBE_ORDERS = (
    ('competence', 'synergy'),      # block 0  phase_1  cooking
    ('competence', 'synergy'),      # block 1  phase_2  repairing
    ('synergy', 'competence'),      # block 2  phase_1  tennis
    ('synergy', 'competence'),      # block 3  phase_2  cooking
    ('synergy', 'competence'),      # block 4  phase_1  repairing
    ('competence', 'synergy'),      # block 5  phase_2  tennis
)
PROBE_KINDS = ('competence', 'synergy')

# ─── Counterfactual probe conditions (Overall-balanced, selected 2026-12-01) ─
# Hypothetical change of each probe, block 0 first: {kind: (role codes, new value)}.
# Values are on the original stimulus-table scale and all occur in the tables
# (synergy table with B+C = 1.4, B+D = 0.8). A competence change applies to the
# block's ranking domain (above); a synergy change has no domain. Each change is
# applied on its own to the original attributes. Participants see only the old
# and new level (low / high), never the value. Roles A–D are mapped to the
# block's animals at run time.
# Looked up by original block ID (task.ranking.assessments.block_conditions).
#
# Why Overall-balanced (replaces configuration P1 of 2026-11-25, which was chosen
# for the previous synergy table):
#   - every revised ranking holds over ≥ 80% of its target level (10 of 12 over
#     100%), so the correct answer barely depends on the hidden value a
#     participant imagines (only repairing B→Low has a breakpoint, at 2.6)
#   - no new near-ties (< 0.5), no exact ties, no first↔last reversals
#   - each block pairs one High→Low with one Low→High change; 6 / 12 High→Low,
#     3 / 6 in each phase
#   - Kendall distance competence 14 vs synergy 12 in total, competence larger in
#     2 blocks and smaller in 2, so there is no one-sided difference
# Known limitations (details: analysis/counterfactual/results/overall_balanced/README.md):
#   Kendall mismatch of 2 in both repairing blocks; direction within type is
#   4 / 2 (competence) and 2 / 4 (synergy), so direction is tied to probe type
#   and domain; the same competence change repeats in the two blocks of each
#   domain (once visible, once hidden); repairing B→Low is value-dependent.
#
#   block  domain     probe 1 (PROBE_ORDERS)               probe 2                              K comp / syn
PROBE_CONDITIONS = (
    {'competence': (('D',), 1.9),        # b0  cooking    D 7.5→1.9 (H→L)          A+D 0.8→1.4 (L→H)    2 / 2
     'synergy':    (('A', 'D'), 1.4)},
    {'competence': (('B',), 1.9),        # b1  repairing  B 8.2→1.9 (H→L)          A+D 0.8→1.4 (L→H)    4 / 2
     'synergy':    (('A', 'D'), 1.4)},
    {'competence': (('B',), 8.5),        # b2  tennis     A+C 1.4→0.8 (H→L)        B 2.0→8.5 (L→H)      1 / 1
     'synergy':    (('A', 'C'), 0.8)},
    {'competence': (('D',), 1.9),        # b3  cooking    B+D 0.8→1.4 (L→H)        D 7.5→1.9 (H→L)      2 / 3
     'synergy':    (('B', 'D'), 1.4)},
    {'competence': (('B',), 1.9),        # b4  repairing  B+D 0.8→1.4 (L→H)        B 8.2→1.9 (H→L)      4 / 2
     'synergy':    (('B', 'D'), 1.4)},
    {'competence': (('B',), 8.5),        # b5  tennis     B 2.0→8.5 (L→H)          B+C 1.4→0.8 (H→L)    1 / 2
     'synergy':    (('B', 'C'), 0.8)},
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
