"""
run.py
------
Runs one assessment-level confidence rating and saves it to confidence.csv.

    ConfidenceSpec        which rating (assessment, block, checkpoint) and what it is about
    ConfidenceResponse    what happened on the rating screen
    run_confidence        show the scale (over an optional background) until confirm / timeout / Esc
    build_confidence_row  spec + response → one confidence.csv row
    skipped_response      response for a rating that was not shown (baseline timeout)

Callers: task/block.py (after the middle / end estimate) and
task/ranking/assessments.py (after the baseline ranking, before probe 1).

One rating, step by step (same as one estimate question)
    1. the scale appears; nothing is highlighted
    2. ← / → moves the highlight (the first press lands on 2 or 3: CONFIDENCE_START)
    3. Space confirms the highlighted point (ignored while nothing is highlighted)
    4. the confirmed point stays on screen for CONFIRM_FEEDBACK_S
    5. the caller saves the row and moves on

Timing (same as task/estimate/run.py)
    rt     : seconds since the rating's first flip, measured by the key source.
             That flip also resets the key clock, drops every key pressed before it,
             stamps onset_global and sends the onset TTL + Neon event.
    global : session clock time = onset_global + rt

LabJack / Neon events: hardware/events.py (callonflip_confidence_onset, on_confidence_*).
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from psychopy import core, event

from config import confidence as C
from config.strings import _lang
from hardware.events import callonflip_confidence_onset, on_confidence_confirm, on_confidence_no_response
from task.forced_first import BLOCK_TYPE
from task.timer_bar import TimerBar
from task.trials.common import stamp_on_flip

# Values of the 'status' column
COMPLETE, TIMEOUT, ABORTED, SKIPPED = 'complete', 'timeout', 'aborted', 'skipped'

# Position of each rating within its block (seq_in_block)
SEQ_IN_BLOCK = {'middle': 1, 'end': 2, 'baseline': 3}


@dataclass
class ConfidenceSpec:
    """Which rating, and the assessment it is about. Nothing here is shown to the participant.

    assessment    : 'estimate' | 'ranking'
    assessment_id : estimates.csv estimate_id, or rankings.csv ranking_id (join key)
    block_idx     : original block ID (0–5)
    phase_number  : the original block's phase as an int (1 or 2), for the TTL codes
    checkpoint    : 'middle' | 'end' (estimate) or 'baseline' (ranking)
    """
    assessment:       str
    assessment_id:    str
    block_idx:        int
    phase:            str
    phase_number:     int
    checkpoint:       str
    presentation_pos: Optional[int] = None
    trial_after:      Optional[int] = None
    estimate_type:    Optional[str] = None
    n_items:          Optional[int] = None
    n_items_complete: Optional[int] = None
    ranking_domain:   Optional[str] = None
    ranking_shown:    Optional[str] = None           # 'A+B|C+D|...' as on screen, 1st first
    ranking_shown_animals: Optional[str] = None

    @property
    def confidence_id(self) -> str:
        """e.g. 'b3_middle_confidence', 'b3_baseline_confidence'."""
        return f"b{self.block_idx}_{self.checkpoint}_confidence"


@dataclass
class ConfidenceResponse:
    """What happened on one rating.

    status            : 'complete', 'timeout', 'aborted' (Esc) or 'skipped' (not shown)
    response          : confirmed point '1' … '4' (None unless complete)
    response_rt       : rt of the confirm key press (None unless complete)
    first_press_rt    : rt of the first ← / → press (None if none was pressed)
    selection_history : every highlight in order, e.g. ['2@1.2034', '3@1.8521']
    onset_global      : session-clock time the rating appeared
    end_rt            : rt at which the rating ended (confirm, timeout or Esc)
    """
    status:            str
    response:          Optional[str] = None
    response_rt:       Optional[float] = None
    first_press_rt:    Optional[float] = None
    selection_history: List[str] = field(default_factory=list)
    onset_global:      Optional[float] = None
    end_rt:            Optional[float] = None
    key_backend:       Optional[str] = None
    skip_reason:       Optional[str] = None

    @property
    def aborted(self) -> bool:
        return self.status == ABORTED


def skipped_response(reason: str) -> ConfidenceResponse:
    """A rating that was never shown, e.g. reason='baseline_timeout'."""
    return ConfidenceResponse(SKIPPED, skip_reason=reason)


# ── the rating screen ─────────────────────────────────────────────────────────

def run_confidence(win, global_clock, source, view, spec: ConfidenceSpec, neon, lj_handle=None,
                   background: Optional[Callable[[], None]] = None) -> ConfidenceResponse:
    """Show the scale and wait until a point is confirmed, the time runs out, or Esc.

    source     : key input built with CONFIDENCE_KEYS (KeySource, or ScriptedSource in tests)
    view       : task.confidence.view.ConfidenceView, built in advance so the rating follows
                 the assessment without a gap
    background : drawn under the scale every frame (the confirmed ranking); None = empty screen
    Saves nothing; the caller writes the row.
    """
    onsets = {'onset': None}
    selected = None
    first_press_rt = None
    history = []
    timer_bar = TimerBar(win, C.CONFIDENCE_MAX_TIME)

    def draw(confirmed=False):
        if background:
            background()
        view.draw(selected, confirmed)

    # First frame: drop keys pressed earlier, then on this one flip start the rt clock,
    # stamp onset_global and send the onset TTL + Neon event.
    event.clearEvents()
    source.start(win)
    stamp_on_flip(win, global_clock, onsets, 'onset')
    callonflip_confidence_onset(win, neon, lj_handle, spec.assessment, spec.phase_number, spec.block_idx,
                                spec.checkpoint)
    draw()
    timer_bar.draw(0.0)
    win.flip()

    def ended(status, **fields):
        return ConfidenceResponse(status, first_press_rt=first_press_rt, selection_history=history,
                                  onset_global=onsets['onset'], key_backend=source.backend, **fields)

    while True:
        for press in source.poll():
            if press.action == 'quit':
                on_confidence_no_response(neon, spec.assessment, spec.phase_number, spec.block_idx,
                                          spec.checkpoint, ABORTED)
                event.clearEvents()
                return ended(ABORTED, end_rt=press.rt)

            if press.action in ('left', 'right'):
                selected = _move(view.levels, selected, press.action)
                if first_press_rt is None:
                    first_press_rt = press.rt
                history.append(f"{selected}@{press.rt:.4f}")

            elif press.action == 'confirm' and selected is not None:
                # Events first, so they are as close to the key press as possible.
                on_confidence_confirm(neon, lj_handle, spec.assessment, spec.phase_number, spec.block_idx,
                                      spec.checkpoint, selected)
                _show_confirmed(win, draw)
                event.clearEvents()
                return ended(COMPLETE, response=selected, response_rt=press.rt, end_rt=press.rt)

            # Anything else (an unmapped key, or confirm with nothing highlighted) is ignored.

        # Read from the module each time so tests can change the limit.
        if C.CONFIDENCE_MAX_TIME and source.time() > C.CONFIDENCE_MAX_TIME:
            on_confidence_no_response(neon, spec.assessment, spec.phase_number, spec.block_idx,
                                      spec.checkpoint, TIMEOUT)
            event.clearEvents()
            return ended(TIMEOUT, end_rt=source.time())

        draw()
        timer_bar.draw(source.time())
        win.flip()


def _move(levels, selected: Optional[str], direction: str) -> str:
    """The point highlighted after one ← / → press (stays at the end of the scale)."""
    if selected is None:
        return C.CONFIDENCE_START[direction]
    index = levels.index(selected) + (1 if direction == 'right' else -1)
    return levels[min(max(index, 0), len(levels) - 1)]


def _show_confirmed(win, draw: Callable[[bool], None]) -> None:
    """Keep the confirmed point on screen briefly (key presses during this time are dropped)."""
    clock = core.Clock()
    while clock.getTime() < C.CONFIRM_FEEDBACK_S:
        draw(True)
        win.flip()


# ── saving ────────────────────────────────────────────────────────────────────

def _rounded(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(value, 5)


def build_confidence_row(spec: ConfidenceSpec, response: ConfidenceResponse, subject_id: str,
                         session_id: Optional[str] = None,
                         counterbalance_group: Optional[str] = None) -> Dict[str, Any]:
    """One confidence.csv row. Column order: recording/confidence_writers.py."""
    if response.status == COMPLETE and response.onset_global is not None:
        confirm_global = _rounded(response.onset_global + response.response_rt)
    else:
        confirm_global = None

    if response.response is None:
        response_value = None
    else:
        response_value = int(response.response)

    return {
        "subject_id":            subject_id,
        "session_id":            session_id,
        "counterbalance_group":  counterbalance_group,
        "confidence_id":         spec.confidence_id,
        "assessment_kind":       spec.assessment,
        "assessment_id":         spec.assessment_id,
        "block_idx":             spec.block_idx,
        "presentation_pos":      spec.presentation_pos,
        "phase":                 spec.phase,
        "block_type":            BLOCK_TYPE.get(spec.phase, spec.phase),
        "checkpoint":            spec.checkpoint,
        "seq_in_block":          SEQ_IN_BLOCK.get(spec.checkpoint),
        "trial_after":           spec.trial_after,
        "estimate_type":         spec.estimate_type,
        "n_items":               spec.n_items,
        "n_items_complete":      spec.n_items_complete,
        "ranking_domain":        spec.ranking_domain,
        "ranking_shown":         spec.ranking_shown,
        "ranking_shown_animals": spec.ranking_shown_animals,
        "status":                response.status,
        "skip_reason":           response.skip_reason,
        "response":              response_value,
        "response_label":        C.CONFIDENCE_LABELS.get(response.response),
        "response_rt":           _rounded(response.response_rt),
        "first_press_rt":        _rounded(response.first_press_rt),
        "n_presses":             len(response.selection_history),
        "selection_history":     ';'.join(response.selection_history) or None,
        "onset_global":          _rounded(response.onset_global),
        "confirm_global":        confirm_global,
        "end_rt":                _rounded(response.end_rt),
        "time_limit":            C.CONFIDENCE_MAX_TIME,
        "key_backend":           response.key_backend,
        "language":              _lang(),
        "timestamp":             datetime.now().isoformat(timespec='seconds'),
    }
