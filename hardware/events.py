"""
events.py
---------
Unified event dispatcher — fires LabJack TTL and Neon section events from a
single call site so both timelines stay aligned.

Functions prefixed 'callonflip_' register callbacks for the next win.flip().
Functions prefixed 'on_' fire immediately (key-press responses, boundaries).

Phase integer mapping: 1 = phase_1, 2 = phase_2
"""

from typing import Optional

from hardware.labjack import (
    send_trigger,
    ANIMAL_IDX,
    TRIG_TASK_START,
    TRIG_P1_BLOCK_START, TRIG_P2_BLOCK_START,
    TRIG_P1_TRIAL_START, TRIG_P2_TRIAL_START,
    TRIG_P1_TRIAL_END,   TRIG_P2_TRIAL_END,
    TRIG_P1_CHOICE_ONSET, TRIG_P2_CHOICE_ONSET,
    TRIG_P1_CHOICE1, TRIG_P1_CHOICE2,
    TRIG_P2_CHOICE1, TRIG_P2_CHOICE2,
    TRIG_P1_FEEDBACK, TRIG_P2_FEEDBACK,
    TRIG_P1_ESTIMATE_START,    TRIG_P2_ESTIMATE_START,
    TRIG_P1_ESTIMATE_QUESTION, TRIG_P2_ESTIMATE_QUESTION,
    TRIG_P1_ESTIMATE_RESPONSE, TRIG_P2_ESTIMATE_RESPONSE,
    TRIG_P1_ESTIMATE_END,      TRIG_P2_ESTIMATE_END,
    TRIG_P1_RANKING_START,          TRIG_P2_RANKING_START,
    TRIG_P1_RANKING_BASELINE_ONSET, TRIG_P2_RANKING_BASELINE_ONSET,
    TRIG_P1_RANKING_CHANGE_ONSET,   TRIG_P2_RANKING_CHANGE_ONSET,
    TRIG_P1_RANKING_RESET_ONSET,    TRIG_P2_RANKING_RESET_ONSET,
    TRIG_P1_RANKING_REVISED_ONSET,  TRIG_P2_RANKING_REVISED_ONSET,
    TRIG_P1_RANKING_CONFIRM,        TRIG_P2_RANKING_CONFIRM,
    TRIG_P1_RANKING_END,            TRIG_P2_RANKING_END,
    TRIG_P1_ESTIMATE_CONFIDENCE_ONSET,   TRIG_P2_ESTIMATE_CONFIDENCE_ONSET,
    TRIG_P1_ESTIMATE_CONFIDENCE_CONFIRM, TRIG_P2_ESTIMATE_CONFIDENCE_CONFIRM,
    TRIG_P1_RANKING_CONFIDENCE_ONSET,    TRIG_P2_RANKING_CONFIDENCE_ONSET,
    TRIG_P1_RANKING_CONFIDENCE_CONFIRM,  TRIG_P2_RANKING_CONFIDENCE_CONFIRM,
)
from hardware.neon import section_start_events, section_end_events

# ── Lookup tables ─────────────────────────────────────────────────────────────

PHASE_INT = {'phase_1': 1, 'phase_2': 2}

_BLOCK_START_TRIG = {'phase_1': TRIG_P1_BLOCK_START, 'phase_2': TRIG_P2_BLOCK_START}
_TRIAL_START_TRIG = {1: TRIG_P1_TRIAL_START, 2: TRIG_P2_TRIAL_START}
_TRIAL_END_TRIG   = {1: TRIG_P1_TRIAL_END,   2: TRIG_P2_TRIAL_END}
_FEEDBACK_TRIG    = {1: TRIG_P1_FEEDBACK,    2: TRIG_P2_FEEDBACK}

# (phase, slot) → LJ onset code. Missing keys = no LJ trigger (choice2 onset).
_CHOICE_ONSET_TRIG = {
    (1, 1): TRIG_P1_CHOICE_ONSET,
    (2, 1): TRIG_P2_CHOICE_ONSET,
}
_CHOICE_BASE = {
    (1, 1): TRIG_P1_CHOICE1, (1, 2): TRIG_P1_CHOICE2,
    (2, 1): TRIG_P2_CHOICE1, (2, 2): TRIG_P2_CHOICE2,
}


def choice_trigger_code(phase: int, slot: int, animal: str) -> Optional[int]:
    """Animal-encoded choice trigger code, or None if phase/slot/animal is unknown."""
    base = _CHOICE_BASE.get((phase, slot))
    idx  = ANIMAL_IDX.get(animal)
    if base is None or idx is None:
        return None
    return base + idx


# ── Session / Task ────────────────────────────────────────────────────────────

def on_task_start(neon, lj_handle) -> None:
    send_trigger(lj_handle, TRIG_TASK_START)
    neon.enqueue_events("TASK_START", metadata={"task_type": "experiment"})


# ── Block ─────────────────────────────────────────────────────────────────────

def on_block_start(neon, lj_handle, phase: str, block_index: int) -> None:
    """phase is 'phase_1' or 'phase_2'."""
    send_trigger(lj_handle, _BLOCK_START_TRIG.get(phase, 0))
    neon.enqueue_events(
        f"P{PHASE_INT.get(phase, 0)}_BLOCK_{block_index:02d}_START",
        metadata={"task_type": "block", "phase": phase, "trial_index": block_index},
    )


# ── Trial ─────────────────────────────────────────────────────────────────────

def callonflip_trial_start(win, neon, lj_handle, phase: int, trial_index: int) -> None:
    """Register trial-start events for the next win.flip() (domain-onset frame)."""
    win.callOnFlip(send_trigger, lj_handle, _TRIAL_START_TRIG[phase])
    neon.call_on_flip(
        win,
        section_start_events(trial_index, f"P{phase}_DOMAIN_ONSET", first=True),
        task_type="trial", phase=phase, trial_index=trial_index,
    )


def on_trial_end(neon, lj_handle, phase: int, trial_index: int) -> None:
    """Fire immediately after the last choice (or on timeout)."""
    send_trigger(lj_handle, _TRIAL_END_TRIG[phase])
    neon.enqueue_events(
        f"TRIAL_{trial_index:03d}_P{phase}_END",
        metadata={"task_type": "trial", "phase": phase, "trial_index": trial_index},
    )


# ── Choice onset (stimulus appears on screen) ─────────────────────────────────

def callonflip_choice_onset(win, neon, lj_handle, phase: int, trial_index: int, slot: int) -> None:
    """Register choice-onset events for the next win.flip().

    LabJack trigger is only sent for (phase, slot) entries in _CHOICE_ONSET_TRIG.
    """
    lj_code = _CHOICE_ONSET_TRIG.get((phase, slot))
    if lj_code is not None:
        win.callOnFlip(send_trigger, lj_handle, lj_code)
    neon.call_on_flip(
        win,
        section_start_events(trial_index, f"P{phase}_CHOICE{slot}"),
        task_type="trial", phase=phase, trial_index=trial_index,
    )


# ── Forced first choice (FIRST_CHOICE_MODE='forced') ──────────────────────────

def callonflip_forced_first_onset(win, neon, lj_handle, phase: int, trial_index: int, animal: str) -> None:
    """Register forced-first onset events for the next win.flip().

    In forced mode the animals first appear on the Choice 2 onset frame, with the
    assigned animal already locked, so that frame carries the existing
    choice-onset LJ code (P1 201 / P2 202) exactly as Choice 1 onset does in
    free mode. Neon gets a single assignment marker (no section of its own);
    register this before the Choice 2 onset so the marker precedes it.
    No animal-encoded choice code is ever sent for the assignment —
    it is not a participant response.
    """
    win.callOnFlip(send_trigger, lj_handle, _CHOICE_ONSET_TRIG[(phase, 1)])
    neon.call_on_flip(
        win,
        (f"TRIAL_{trial_index:03d}_P{phase}_FORCED_FIRST_{animal.upper()}_ASSIGNED",),
        task_type="trial", phase=phase, trial_index=trial_index,
    )


# ── Choice response ───────────────────────────────────────────────────────────

def on_choice_lj(lj_handle, phase: int, slot: int, animal: str) -> None:
    """Send LabJack animal-encoded choice trigger. Call immediately on key press.

    An animal without a code (the practice animals, not in ANIMAL_IDX) sends nothing.
    """
    code = choice_trigger_code(phase, slot, animal)
    if code is not None:
        send_trigger(lj_handle, code)


def on_choice_neon(
    neon, phase: int, trial_index: int, slot: int, animal: str,
    outcome: str = "RESPONSE",
) -> None:
    """Enqueue Neon choice+animal event immediately (no flip needed)."""
    label = f"P{phase}_CHOICE{slot}_{animal.upper()}_{outcome}"
    neon.enqueue_events(
        section_end_events(trial_index, label),
        metadata={"task_type": "trial", "phase": phase, "trial_index": trial_index},
    )


# ── Feedback ──────────────────────────────────────────────────────────────────

def callonflip_feedback(win, neon, lj_handle, phase: int, trial_index: int) -> None:
    """Register feedback-onset events for the next win.flip()."""
    win.callOnFlip(send_trigger, lj_handle, _FEEDBACK_TRIG.get(phase, 0))
    neon.call_on_flip(
        win,
        section_start_events(trial_index, f"P{phase}_FEEDBACK", first=True),
        task_type="feedback", phase=phase, trial_index=trial_index,
    )


# ── Attribute estimate (task/estimate) ────────────────────────────────────────
#
# phase is the ORIGINAL block's phase as an int (1 or 2), so the TTL code never
# depends on where the block was presented. Every Neon label starts with
#     P{phase}_BLOCK_{block_id:02d}_ESTIMATE_{CHECKPOINT}
# e.g. P1_BLOCK_00_ESTIMATE_MIDDLE_START, ..._Q03_ONSET, ..._Q03_HIGH_CONFIRM.
# The question number is 1-based (= presentation_order in estimates.csv) and is
# also logged as trial_index in the Neon event log; task_type is "estimate".
#
#   event              LabJack (P1/P2)  when
#   start              151 / 152        flip that shows the intro screen
#   question onset     161 / 162        flip that first shows the question
#   response confirm   171 / 172        Space press that confirms an answer
#   question timeout   — (Neon only)    no answer before ESTIMATE_MAX_TIME
#   question aborted   — (Neon only)    Esc during a question
#   end                181 / 182        after the last question, or right after Esc

_ESTIMATE_START_TRIG    = {1: TRIG_P1_ESTIMATE_START,    2: TRIG_P2_ESTIMATE_START}
_ESTIMATE_QUESTION_TRIG = {1: TRIG_P1_ESTIMATE_QUESTION, 2: TRIG_P2_ESTIMATE_QUESTION}
_ESTIMATE_RESPONSE_TRIG = {1: TRIG_P1_ESTIMATE_RESPONSE, 2: TRIG_P2_ESTIMATE_RESPONSE}
_ESTIMATE_END_TRIG      = {1: TRIG_P1_ESTIMATE_END,      2: TRIG_P2_ESTIMATE_END}


def estimate_label(phase: int, block_id: int, checkpoint: str) -> str:
    """Common start of every Neon label of one estimate, e.g. 'P2_BLOCK_03_ESTIMATE_END'."""
    return f"P{phase}_BLOCK_{block_id:02d}_ESTIMATE_{checkpoint.upper()}"


def question_label(phase: int, block_id: int, checkpoint: str, question_number: int) -> str:
    """Common start of the Neon labels of one question, e.g. 'P1_BLOCK_00_ESTIMATE_MIDDLE_Q01'."""
    return f"{estimate_label(phase, block_id, checkpoint)}_Q{question_number:02d}"


def callonflip_estimate_start(win, neon, lj_handle, phase: int, block_id: int, checkpoint: str) -> None:
    """Register estimate-start events for the next win.flip() (the intro screen)."""
    win.callOnFlip(send_trigger, lj_handle, _ESTIMATE_START_TRIG[phase])
    neon.call_on_flip(
        win,
        f"{estimate_label(phase, block_id, checkpoint)}_START",
        task_type="estimate", phase=phase, trial_index=None,
    )


def callonflip_estimate_question(win, neon, lj_handle, phase: int, block_id: int, checkpoint: str,
                                  question_number: int) -> None:
    """Register question-onset events for the next win.flip() (the question's first frame)."""
    win.callOnFlip(send_trigger, lj_handle, _ESTIMATE_QUESTION_TRIG[phase])
    neon.call_on_flip(
        win,
        f"{question_label(phase, block_id, checkpoint, question_number)}_ONSET",
        task_type="estimate", phase=phase, trial_index=question_number,
    )


def on_estimate_confirm(neon, lj_handle, phase: int, block_id: int, checkpoint: str,
                         question_number: int, response: str) -> None:
    """Fire immediately when Space confirms a response ('low' / 'mid' / 'high')."""
    send_trigger(lj_handle, _ESTIMATE_RESPONSE_TRIG[phase])
    neon.enqueue_events(
        f"{question_label(phase, block_id, checkpoint, question_number)}_{response.upper()}_CONFIRM",
        metadata={"task_type": "estimate", "phase": phase, "trial_index": question_number},
    )


def on_estimate_no_response(neon, phase: int, block_id: int, checkpoint: str,
                             question_number: int, status: str) -> None:
    """Neon only: a question ended without a confirmed answer. status is 'timeout' or 'aborted'."""
    neon.enqueue_events(
        f"{question_label(phase, block_id, checkpoint, question_number)}_{status.upper()}",
        metadata={"task_type": "estimate", "phase": phase, "trial_index": question_number},
    )


def on_estimate_end(neon, lj_handle, phase: int, block_id: int, checkpoint: str, outcome: str) -> None:
    """Fire immediately when the estimate is over. outcome is 'complete' or 'aborted'."""
    send_trigger(lj_handle, _ESTIMATE_END_TRIG[phase])
    neon.enqueue_events(
        f"{estimate_label(phase, block_id, checkpoint)}_END_{outcome.upper()}",
        metadata={"task_type": "estimate", "phase": phase, "trial_index": None},
    )


# ── End-of-block ranking (task/ranking) ───────────────────────────────────────
#
# phase is the ORIGINAL block's phase as an int (1 or 2), as for the estimate.
# Every Neon label starts with
#     P{phase}_BLOCK_{block_id:02d}_RANKING
# and names the screen: BASELINE, RESET, PROBE{n}_{KIND}_CHANGE (the change
# screen) or PROBE{n}_{KIND} (the revised ranking), e.g.
#     P1_BLOCK_00_RANKING_PROBE1_COMPETENCE_CHANGE_ONSET, ..._PROBE1_COMPETENCE_CONFIRM.
# trial_index in the Neon event log is the probe position (None for the baseline,
# start and end; the reset screen counts as probe 2); task_type is "ranking".
# Key presses inside a ranking are not sent: they are in ranking_events.csv.
#
#   event                    LabJack (P1/P2)  when
#   start                    11 / 12          flip that shows the intro screen
#   baseline ranking onset   13 / 14          flip that first shows the baseline ranking
#   change screen onset      15 / 16          flip that first shows a hypothetical change
#   reset screen onset       17 / 18          flip that first shows "back to the original" (before probe 2)
#   revised ranking onset    21 / 22          flip that first shows a revised ranking
#   ranking confirmed        23 / 24          Enter press that submits a ranking (baseline or revised)
#   timeout / Esc            — (Neon only)    ranking or screen ended without a submission
#   end                      31 / 32          after probe 2, or right after a timeout / Esc that ends it

_RANKING_START_TRIG   = {1: TRIG_P1_RANKING_START,   2: TRIG_P2_RANKING_START}
_RANKING_ONSET_TRIG   = {
    'baseline': {1: TRIG_P1_RANKING_BASELINE_ONSET, 2: TRIG_P2_RANKING_BASELINE_ONSET},
    'change':   {1: TRIG_P1_RANKING_CHANGE_ONSET,   2: TRIG_P2_RANKING_CHANGE_ONSET},
    'reset':    {1: TRIG_P1_RANKING_RESET_ONSET,    2: TRIG_P2_RANKING_RESET_ONSET},
    'revised':  {1: TRIG_P1_RANKING_REVISED_ONSET,  2: TRIG_P2_RANKING_REVISED_ONSET},
}
_RANKING_CONFIRM_TRIG = {1: TRIG_P1_RANKING_CONFIRM, 2: TRIG_P2_RANKING_CONFIRM}
_RANKING_END_TRIG     = {1: TRIG_P1_RANKING_END,     2: TRIG_P2_RANKING_END}


def ranking_label(phase: int, block_id: int, screen: Optional[str] = None) -> str:
    """Common start of a ranking's Neon labels, e.g. 'P2_BLOCK_03_RANKING' or
    'P2_BLOCK_03_RANKING_PROBE1_SYNERGY' with screen='PROBE1_SYNERGY'."""
    label = f"P{phase}_BLOCK_{block_id:02d}_RANKING"
    if screen:
        label += f"_{screen}"
    return label


def callonflip_ranking_start(win, neon, lj_handle, phase: int, block_id: int) -> None:
    """Register ranking-start events for the next win.flip() (the intro screen)."""
    win.callOnFlip(send_trigger, lj_handle, _RANKING_START_TRIG[phase])
    neon.call_on_flip(
        win,
        f"{ranking_label(phase, block_id)}_START",
        task_type="ranking", phase=phase, trial_index=None,
    )


def callonflip_ranking_onset(win, neon, lj_handle, phase: int, block_id: int, kind: str, screen: str,
                              probe_pos: Optional[int] = None) -> None:
    """Register screen-onset events for the next win.flip() (the screen's first frame).

    kind   : 'baseline' | 'change' | 'reset' | 'revised' (picks the TTL code)
    screen : label part, e.g. 'BASELINE', 'RESET', 'PROBE1_COMPETENCE_CHANGE', 'PROBE1_COMPETENCE'
    """
    win.callOnFlip(send_trigger, lj_handle, _RANKING_ONSET_TRIG[kind][phase])
    neon.call_on_flip(
        win,
        f"{ranking_label(phase, block_id, screen)}_ONSET",
        task_type="ranking", phase=phase, trial_index=probe_pos,
    )


def on_ranking_confirm(neon, lj_handle, phase: int, block_id: int, screen: str,
                        probe_pos: Optional[int] = None) -> None:
    """Fire immediately when Enter submits a ranking."""
    send_trigger(lj_handle, _RANKING_CONFIRM_TRIG[phase])
    neon.enqueue_events(
        f"{ranking_label(phase, block_id, screen)}_CONFIRM",
        metadata={"task_type": "ranking", "phase": phase, "trial_index": probe_pos},
    )


def on_ranking_no_response(neon, phase: int, block_id: int, screen: str, status: str,
                            probe_pos: Optional[int] = None) -> None:
    """Neon only: a screen ended without a submission. status is 'timeout' or 'aborted'."""
    neon.enqueue_events(
        f"{ranking_label(phase, block_id, screen)}_{status.upper()}",
        metadata={"task_type": "ranking", "phase": phase, "trial_index": probe_pos},
    )


def on_ranking_end(neon, lj_handle, phase: int, block_id: int, outcome: str) -> None:
    """Fire immediately when the block's rankings are over. outcome is 'complete', 'timeout' or 'aborted'."""
    send_trigger(lj_handle, _RANKING_END_TRIG[phase])
    neon.enqueue_events(
        f"{ranking_label(phase, block_id)}_END_{outcome.upper()}",
        metadata={"task_type": "ranking", "phase": phase, "trial_index": None},
    )


# ── Confidence rating (task/confidence) ───────────────────────────────────────
#
# One rating after each completed assessment. phase is the ORIGINAL block's phase
# as an int (1 or 2). assessment is 'estimate' or 'ranking'; checkpoint is
# 'middle' / 'end' (estimate) or 'baseline' (ranking). Neon labels:
#     P{phase}_BLOCK_{block_id:02d}_ESTIMATE_{MIDDLE|END}_CONFIDENCE_...
#     P{phase}_BLOCK_{block_id:02d}_RANKING_BASELINE_CONFIDENCE_...
# e.g. P1_BLOCK_00_ESTIMATE_MIDDLE_CONFIDENCE_ONSET, ..._CONFIDENCE_3_CONFIRM.
# task_type is "confidence", trial_index None.
#
# The estimate rating is its own segment AFTER the estimate END event (181 / 182);
# the ranking rating lies inside the ranking, between the baseline confirm and probe 1.
#
#   event          estimate (P1/P2)   ranking (P1/P2)   when
#   onset          153 / 154          25 / 26           flip that first shows the rating
#   confirm        155 / 156          27 / 28           Space press that confirms a point
#   timeout / Esc  — (Neon only)      — (Neon only)     no confirmed point

_CONFIDENCE_ONSET_TRIG = {
    'estimate': {1: TRIG_P1_ESTIMATE_CONFIDENCE_ONSET, 2: TRIG_P2_ESTIMATE_CONFIDENCE_ONSET},
    'ranking':  {1: TRIG_P1_RANKING_CONFIDENCE_ONSET,  2: TRIG_P2_RANKING_CONFIDENCE_ONSET},
}
_CONFIDENCE_CONFIRM_TRIG = {
    'estimate': {1: TRIG_P1_ESTIMATE_CONFIDENCE_CONFIRM, 2: TRIG_P2_ESTIMATE_CONFIDENCE_CONFIRM},
    'ranking':  {1: TRIG_P1_RANKING_CONFIDENCE_CONFIRM,  2: TRIG_P2_RANKING_CONFIDENCE_CONFIRM},
}


def confidence_label(assessment: str, phase: int, block_id: int, checkpoint: str) -> str:
    """Common start of a rating's Neon labels, e.g. 'P2_BLOCK_03_ESTIMATE_END_CONFIDENCE'
    or 'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE'."""
    if assessment == 'estimate':
        return f"{estimate_label(phase, block_id, checkpoint)}_CONFIDENCE"
    return f"{ranking_label(phase, block_id, checkpoint.upper())}_CONFIDENCE"


def callonflip_confidence_onset(win, neon, lj_handle, assessment: str, phase: int, block_id: int,
                                checkpoint: str) -> None:
    """Register rating-onset events for the next win.flip() (the rating's first frame)."""
    win.callOnFlip(send_trigger, lj_handle, _CONFIDENCE_ONSET_TRIG[assessment][phase])
    neon.call_on_flip(
        win,
        f"{confidence_label(assessment, phase, block_id, checkpoint)}_ONSET",
        task_type="confidence", phase=phase, trial_index=None,
    )


def on_confidence_confirm(neon, lj_handle, assessment: str, phase: int, block_id: int, checkpoint: str,
                          response: str) -> None:
    """Fire immediately when Space confirms a point ('1' … '4')."""
    send_trigger(lj_handle, _CONFIDENCE_CONFIRM_TRIG[assessment][phase])
    neon.enqueue_events(
        f"{confidence_label(assessment, phase, block_id, checkpoint)}_{response}_CONFIRM",
        metadata={"task_type": "confidence", "phase": phase, "trial_index": None},
    )


def on_confidence_no_response(neon, assessment: str, phase: int, block_id: int, checkpoint: str,
                              status: str) -> None:
    """Neon only: a rating ended without a confirmed point. status is 'timeout' or 'aborted'."""
    neon.enqueue_events(
        f"{confidence_label(assessment, phase, block_id, checkpoint)}_{status.upper()}",
        metadata={"task_type": "confidence", "phase": phase, "trial_index": None},
    )
