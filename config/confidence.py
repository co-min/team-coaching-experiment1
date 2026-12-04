"""
confidence.py
-------------
Constants for the assessment-level confidence rating (task/confidence).

One rating right after each completed assessment, three per block:
    middle estimate (after trial 7)  → "How confident are you in your estimates overall?"
    end estimate    (after trial 15) → same question
    baseline performance ranking     → "How confident are you in your ranking?" (ranking stays visible),
                                       before counterfactual probe 1
No rating after single estimate items or after the counterfactual probes.
Results go to {subject_dir}/confidence.csv (recording/confidence_writers.py).

Participant-facing text lives in config/strings.py ("confidence_*").
"""

from config.estimate import CONFIRM_RING_GAP, CONFIRM_RING_WIDTH, DIM_TEXT_COLOR, OUTLINE_COLOR, OUTLINE_WIDTH

# ─── On / off ────────────────────────────────────────────────────────────────
# False: no rating screens, no confidence.csv rows (estimates and rankings run as before).
CONFIDENCE_ENABLED = True

# ─── Scale ───────────────────────────────────────────────────────────────────
# Four points, 1 (left) → 4 (right), chosen with the arrow keys (CONFIDENCE_KEYS);
# the label code goes to confidence.csv (response_label), the text to the screen
# (config/strings.py "confidence_level_{n}").
CONFIDENCE_LEVELS = ('1', '2', '3', '4')
CONFIDENCE_LABELS = {'1': 'not_at_all', '2': 'slightly', '3': 'moderately', '4': 'very'}

# ─── Input ───────────────────────────────────────────────────────────────────
# Read through task.ranking.inputs.KeySource (precise RTs).
#   left / right : move the highlight one point (stops at 1 and 4; can be moved freely before confirming)
#   confirm      : accepted only once a point is highlighted
#   quit         : abort the session (the rating is saved with status 'aborted')
CONFIDENCE_KEYS = {
    'left':    ['left'],
    'right':   ['right'],
    'confirm': ['space'],
    'quit':    ['escape'],
}
# The first arrow press (nothing highlighted yet) lands on the middle point on that side,
# so neither end of the scale is the starting point.
CONFIDENCE_START = {'left': '2', 'right': '3'}

# ─── Timing ──────────────────────────────────────────────────────────────────
CONFIDENCE_MAX_TIME = None   # seconds per rating; None = no deadline. A timeout is saved and the task goes on.
CONFIRM_FEEDBACK_S  = 0.4    # the confirmed point stays on screen this long (no input)

# ─── Colours ─────────────────────────────────────────────────────────────────
# Neutral grey buttons: red / yellow / green stay reserved for attribute levels.
# The state is shown with the same white outlines as the estimate buttons (config/estimate.py):
#   plain       : no outline
#   highlighted : thick white outline
#   confirmed   : thick white outline + a second white ring around it
BUTTON_COLOR = '#555555'
NUMBER_COLOR = 'white'
LABEL_COLOR  = 'white'
# OUTLINE_COLOR, OUTLINE_WIDTH, CONFIRM_RING_GAP, CONFIRM_RING_WIDTH, DIM_TEXT_COLOR: imported above
