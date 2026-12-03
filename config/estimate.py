"""
estimate.py
-----------
Constants for the attribute estimate (High / Medium / Low judgments of the
hidden attribute, asked in the middle and at the end of each block's learning trials).

    competence-visible block (phase_1) → Synergy estimate:    S(i, j) of every pair
    synergy-visible block    (phase_2) → Competence estimate: C_i(d) of every animal, one at a time,
                                         in one domain per animal (COMPETENCE_ESTIMATE_MAP)

Participant-facing text lives in config/strings.py ("estimate_*").
"""

from config.settings import COMPETENCE_COLOR, N_TRIALS_PER_BLOCK

# ─── When ────────────────────────────────────────────────────────────────────
# Learning-trial number (1-based) after which an estimate runs → checkpoint name.
# The end estimate is tied to the block length so it is always after the last trial.
# An empty dict switches the estimate off.
ESTIMATE_CHECKPOINTS = {
    7:                  'middle',
    N_TRIALS_PER_BLOCK: 'end',
}

# ─── What ────────────────────────────────────────────────────────────────────
# Competence estimate: each animal is asked about ONE domain = 4 questions per checkpoint.
# Keyed by ORIGINAL block ID (0-based, the competence-hidden phase_2 blocks), then by
# role code A–D, so the mapping does not depend on the block presentation order (BLOCK_ORDERS).
# Middle and end of a block use the same entry, so answers can be compared directly.
# Counterbalanced: every block covers all three domains, each role gets each domain
# once across the three blocks, and each domain is asked 4 times in total.
# The true levels (competence_d3.csv) are counterbalanced too: every block covers
# all three levels and each level is asked 4 times in total.
#   block 1: A H, B L, C M, D H → 2 High, 1 Medium, 1 Low
#   block 3: A M, B M, C H, D L → 1 High, 2 Medium, 1 Low
#   block 5: A L, B H, C L, D M → 1 High, 1 Medium, 2 Low
COMPETENCE_ESTIMATE_MAP = {
    1: {'A': 'cooking',   'B': 'tennis',    'C': 'repairing', 'D': 'cooking'},
    3: {'A': 'repairing', 'B': 'cooking',   'C': 'tennis',    'D': 'repairing'},
    5: {'A': 'tennis',    'B': 'repairing', 'C': 'cooking',   'D': 'tennis'},
}

# ─── Input ───────────────────────────────────────────────────────────────────
# Same convention as the learning trials: an arrow key picks an option directly,
# Space confirms. Keys are read through task.ranking.inputs.KeySource (precise RTs).
#   low / mid / high : highlight that response (can be changed freely before confirming)
#   confirm          : accepted only once a response is highlighted
#   quit             : abort the session (the current question is saved with status 'aborted')
ESTIMATE_KEYS = {
    'low':     ['left'],
    'mid':     ['down'],
    'high':    ['right'],
    'confirm': ['space'],
    'quit':    ['escape'],
}

# ─── Timing ──────────────────────────────────────────────────────────────────
ESTIMATE_MAX_TIME  = None   # seconds per question; None = no deadline. A timeout is saved and skipped.
CONFIRM_FEEDBACK_S = 0.4    # the confirmed response stays on screen this long (no input)

# ─── Colours ─────────────────────────────────────────────────────────────────
# Each button is always filled with its level's colour, the same red / yellow / green
# as the trial border cues (settings.COMPETENCE_COLOR), on both estimate screens.
# The colours name the response level only. The state is shown by a white outline,
# never by the fill, and confirming looks the same whether the answer is right or wrong:
#   plain       : no outline
#   highlighted : thick white outline
#   confirmed   : thick white outline + a second white ring around it
BUTTON_LEVEL_COLOR = {'low': COMPETENCE_COLOR[1], 'mid': COMPETENCE_COLOR[2], 'high': COMPETENCE_COLOR[3]}
BUTTON_TEXT_COLOR  = '#1a1a1a'   # dark labels stay readable on all three fills (incl. yellow)
OUTLINE_COLOR      = 'white'
OUTLINE_WIDTH      = 7           # pix, highlighted and confirmed
CONFIRM_RING_GAP   = 7           # pix between the button edge and the confirm ring
CONFIRM_RING_WIDTH = 4           # pix
DIM_TEXT_COLOR     = '#9e9e9e'
