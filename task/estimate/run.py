"""
run.py
------
Runs one estimate (the middle or end estimate of one block) and saves every answer.

    EstimateEnv         what an estimate needs from the session (window, clock, keys, output folder)
    make_estimate_env   builds an EstimateEnv with the real keyboard and the original attribute tables
    ItemResponse        what happened on one question
    EstimateResult      all questions of one estimate
    run_estimate        intro screen → each question → its row is saved right away
    build_estimate_row  ItemResponse → one estimates.csv row
    make_estimate_confidence_view / run_estimate_confidence
                        the confidence rating that follows a completed estimate
                        (called by task/block.py AFTER run_estimate, so the estimate's
                        START–END window below is unchanged; config/confidence.py)

One question, step by step (_run_question)
    1. show the stimulus and the question; nothing is highlighted yet
    2. an arrow key highlights LOW / MEDIUM / HIGH (can be changed any number of times)
    3. Space confirms the highlighted response (ignored while nothing is highlighted)
    4. the confirmed button stays filled in for CONFIRM_FEEDBACK_S, the same for right and wrong answers
    5. the row is saved and the next question starts. There is no way back.

Timing (same as task/ranking/flow.py)
    rt     : seconds since the question first appeared on screen (its first flip),
             measured by the key source (PsychoPy Keyboard, PTB backend when available)
    global : session clock time = onset_global + rt

LabJack / Neon events (hardware/events.py, codes P1 / P2 from the ORIGINAL block's phase)
    intro screen flip        151 / 152   ..._ESTIMATE_{CHECKPOINT}_START
    question's first flip    161 / 162   ..._Q{nn}_ONSET          (same flip as onset_global)
    Space confirms           171 / 172   ..._Q{nn}_{LOW|MID|HIGH}_CONFIRM
    timeout / Esc            Neon only   ..._Q{nn}_TIMEOUT / ..._Q{nn}_ABORTED
    estimate over            181 / 182   ..._END_COMPLETE / ..._END_ABORTED
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from psychopy import core, event

from config import estimate as E
from config import settings as S
from config.confidence import CONFIDENCE_KEYS
from config.strings import domain_name, t
from hardware.events import (
    PHASE_INT, callonflip_estimate_question, callonflip_estimate_start, on_estimate_confirm, on_estimate_end,
    on_estimate_no_response,
)
from hardware.neon import NullNeonClient
from recording.confidence_writers import append_confidence_row
from recording.estimate_writers import append_estimate_row
from recording.stimuli_loader import LEVELS, StimulusSet
from task.confidence.run import ConfidenceResponse, ConfidenceSpec, build_confidence_row, run_confidence
from task.confidence.view import ConfidenceView
from task.estimate.items import (
    SYNERGY, EstimateItem, estimate_id, estimate_type_for_phase, build_estimate_items, is_correct, item_counter,
)
from task.estimate.view import EstimateView
from task.forced_first import BLOCK_TYPE
from task.ranking.items import Attributes, load_attributes
from task.ranking.view import key_names
from task.screens.instructions import show_instructions
from task.timer_bar import TimerBar
from task.trials.common import stamp_on_flip

# Values of the 'status' column
COMPLETE, TIMEOUT, ABORTED = 'complete', 'timeout', 'aborted'


@dataclass
class EstimateEnv:
    """Everything an estimate needs from the running session. Not changed by the estimate.

    source    : key input, task.ranking.inputs.KeySource (or ScriptedSource in tests),
                built with config.estimate.ESTIMATE_KEYS
    attrs     : original attribute values (decimals kept), the ground truth
    lj_handle : LabJack handle; None sends no TTL (hardware.labjack.send_trigger)
    neon      : NeonEventClient, or NullNeonClient (the default) to send no Neon events
    confidence_source : key input for the confidence rating, built with config.confidence.CONFIDENCE_KEYS;
                        None = the real keyboard, created when the rating starts
    """
    win:          Any
    global_clock: Any
    source:       Any
    stim:         StimulusSet
    attrs:        Attributes
    subject_id:   str
    subject_dir:  Path                      # estimates.csv is written here
    session_id:   Optional[str] = None
    lj_handle:    Any = None
    neon:         Any = field(default_factory=NullNeonClient)
    counterbalance_group: Optional[str] = None   # 'A' | 'B' (task.schedule.counterbalance_group)
    confidence_source: Any = None


def make_estimate_env(win, global_clock, stim: StimulusSet, subject_id: str, subject_dir: Path,
                       session_id: Optional[str] = None, lj_handle=None, neon=None,
                       counterbalance_group: Optional[str] = None) -> EstimateEnv:
    """EstimateEnv with the real keyboard and the ground truth read from the original tables."""
    from task.ranking.inputs import KeySource
    if neon is None:
        neon = NullNeonClient()
    return EstimateEnv(win=win, global_clock=global_clock, source=KeySource(E.ESTIMATE_KEYS), stim=stim,
                        attrs=load_attributes(stim.synergy, stim.competence_csv),
                        subject_id=subject_id, subject_dir=subject_dir,
                        session_id=session_id, lj_handle=lj_handle, neon=neon,
                        counterbalance_group=counterbalance_group,
                        confidence_source=KeySource(CONFIDENCE_KEYS))


@dataclass
class ItemResponse:
    """What happened on one question.

    status            : 'complete' (confirmed), 'timeout', or 'aborted' (Esc)
    response          : confirmed 'low' / 'mid' / 'high' (None unless complete)
    response_rt       : rt of the confirm key press (None unless complete)
    first_press_rt    : rt of the first arrow key press (None if no arrow was pressed)
    selection_history : every highlight in order, e.g. ['low@1.2034', 'mid@1.8521']
    onset_global      : session-clock time the question appeared
    end_rt            : rt at which the question ended (confirm, timeout or Esc)
    """
    status:            str
    response:          Optional[str] = None
    response_rt:       Optional[float] = None
    first_press_rt:    Optional[float] = None
    selection_history: List[str] = field(default_factory=list)
    onset_global:      Optional[float] = None
    end_rt:            Optional[float] = None


@dataclass
class EstimateResult:
    """All questions of one estimate. responses[i] belongs to items[i].

    responses is shorter than items if the participant aborted (Esc).
    """
    estimate_id:    str
    estimate_type: str
    checkpoint:     str
    items:          List[EstimateItem]
    responses:      List[ItemResponse] = field(default_factory=list)
    aborted:        bool = False


# ── one question ──────────────────────────────────────────────────────────────

def _run_question(env: EstimateEnv, view: EstimateView,
                  phase: int, block_index: int, checkpoint: str, question_number: int) -> ItemResponse:
    """Show the question prepared in `view` and wait until it is confirmed, times out or is aborted.

    phase, block_index, checkpoint, question_number only label the LabJack / Neon events
    (phase as an int, 1 or 2; question_number 1-based).
    """
    onsets = {'onset': None}
    selected = None
    first_press_rt = None
    history = []
    timer_bar = TimerBar(env.win, E.ESTIMATE_MAX_TIME)

    # First frame: drop keys pressed earlier, then on this one flip start the rt clock,
    # stamp onset_global and send the question-onset TTL + Neon event.
    event.clearEvents()
    env.source.start(env.win)
    stamp_on_flip(env.win, env.global_clock, onsets, 'onset')
    callonflip_estimate_question(env.win, env.neon, env.lj_handle, phase, block_index, checkpoint,
                                  question_number)
    view.draw(selected)
    timer_bar.draw(0.0)
    env.win.flip()

    while True:
        for press in env.source.poll():
            if press.action == 'quit':
                on_estimate_no_response(env.neon, phase, block_index, checkpoint, question_number, ABORTED)
                return ItemResponse(ABORTED, first_press_rt=first_press_rt, selection_history=history,
                                    onset_global=onsets['onset'], end_rt=press.rt)

            if press.action in LEVELS:
                selected = press.action
                if first_press_rt is None:
                    first_press_rt = press.rt
                history.append(f"{press.action}@{press.rt:.4f}")

            elif press.action == 'confirm' and selected is not None:
                # Events first, so they are as close to the key press as possible.
                on_estimate_confirm(env.neon, env.lj_handle, phase, block_index, checkpoint, question_number,
                                     selected)
                _show_confirmed(env.win, view, selected)
                return ItemResponse(COMPLETE, response=selected, response_rt=press.rt,
                                    first_press_rt=first_press_rt, selection_history=history,
                                    onset_global=onsets['onset'], end_rt=press.rt)

            # Anything else (an unmapped key, or confirm with nothing highlighted) is ignored.

        # Read from the module each time so tests can change the limit.
        if E.ESTIMATE_MAX_TIME and env.source.time() > E.ESTIMATE_MAX_TIME:
            on_estimate_no_response(env.neon, phase, block_index, checkpoint, question_number, TIMEOUT)
            return ItemResponse(TIMEOUT, first_press_rt=first_press_rt, selection_history=history,
                                onset_global=onsets['onset'], end_rt=env.source.time())

        view.draw(selected)
        timer_bar.draw(env.source.time())
        env.win.flip()


def _show_confirmed(win, view: EstimateView, selected: str) -> None:
    """Keep the confirmed response on screen briefly (key presses during this time are dropped)."""
    clock = core.Clock()
    while clock.getTime() < E.CONFIRM_FEEDBACK_S:
        view.draw(selected, confirmed=True)
        win.flip()


def _question_texts(item: EstimateItem, items: List[EstimateItem], position: int) -> Dict[str, str]:
    """Title, progress counter and question for items[position], in the current language."""
    counter = item_counter(items, position)
    if item.estimate_type == SYNERGY:
        return {
            'title':    t("estimate_title_synergy"),
            'counter':  t("estimate_counter_pair", n=counter['n'], total=counter['total']),
            'question': t("estimate_question_synergy"),
        }
    return {
        'title':    t("estimate_title_competence"),
        'counter':  t("estimate_counter_animal", n=counter['n'], total=counter['total']),
        'question': t("estimate_question_competence", domain=domain_name(item.domain)),
    }


def intro_text(estimate_type: str, checkpoint: str, items: List[EstimateItem]) -> str:
    """Text of the instruction screen before the first question.

    A competence intro names the domain only when every question asks about that one
    domain; with several domains (COMPETENCE_ESTIMATE_MAP) it names none, since each
    question shows its own domain at the top. The synergy intro has no domain.
    """
    key = f"estimate_intro_{estimate_type}"
    domain = ""
    if estimate_type != SYNERGY:
        domains = {item.domain for item in items}
        if len(domains) == 1:
            domain = domain_name(domains.pop())
        else:
            key = "estimate_intro_competence_mixed"
    keys = key_names(E.ESTIMATE_KEYS)
    return t(key, checkpoint=t(f"estimate_checkpoint_{checkpoint}"), domain=domain,
             low=keys['low'], mid=keys['mid'], high=keys['high'], confirm=keys['confirm'])


def _show_intro(win, text: str) -> None:
    """Instruction screen before the first question. Advances with the confirm key."""
    show_instructions(win, text, advance_key=E.ESTIMATE_KEYS['confirm'][0])


# ── saving ────────────────────────────────────────────────────────────────────

def _rounded(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(value, 5)


def build_estimate_row(env: EstimateEnv, block_index: int, phase: str, checkpoint: str, trial_after: int,
                        items: List[EstimateItem], position: int, response: ItemResponse,
                        presentation_pos: Optional[int] = None) -> Dict[str, Any]:
    """One estimates.csv row for items[position]. Column order: recording/estimate_writers.py.

    block_idx is the original block ID; presentation_pos is where this participant saw
    the block (0-based, None when run outside the block loop, e.g. the preview).

    Not-applicable cells are None (empty in the CSV):
        synergy    → domain, animal_id, animal_name
        competence → pair_id, pair_animals
    """
    item = items[position]

    if item.estimate_type == SYNERGY:
        animal_name = None
        pair_animals = '+'.join(item.animals)
    else:
        animal_name = item.animals[0]
        pair_animals = None

    if response.status == COMPLETE and response.onset_global is not None:
        confirm_global = _rounded(response.onset_global + response.response_rt)
    else:
        confirm_global = None

    return {
        "subject_id":         env.subject_id,
        "session_id":         env.session_id,
        "counterbalance_group": env.counterbalance_group,
        "estimate_id":        estimate_id(block_index, checkpoint),
        "block_idx":          block_index,
        "presentation_pos":   presentation_pos,
        "phase":              phase,
        "block_type":         BLOCK_TYPE.get(phase, phase),
        "checkpoint":         checkpoint,
        "trial_after":        trial_after,
        "estimate_type":      item.estimate_type,
        "n_items":            len(items),
        "presentation_order": position + 1,
        "domain":             item.domain,
        "animal_id":          item.animal_id,
        "animal_name":        animal_name,
        "pair_id":            item.pair_id,
        "pair_animals":       pair_animals,
        "display_animals":    '|'.join(item.display_animals),
        "status":             response.status,
        "response":           response.response,
        "response_rt":        _rounded(response.response_rt),
        "first_press_rt":     _rounded(response.first_press_rt),
        "n_presses":          len(response.selection_history),
        "selection_history":  ';'.join(response.selection_history) or None,
        "onset_global":       _rounded(response.onset_global),
        "confirm_global":     confirm_global,
        "key_backend":        env.source.backend,
        "true_attribute_value": item.true_value,
        "true_attribute_level": item.true_level,
        "correct":            is_correct(response.response, item.true_level),
        "timestamp":          datetime.now().isoformat(timespec='seconds'),
    }


# ── entry point ───────────────────────────────────────────────────────────────

def run_estimate(env: EstimateEnv, block_index: int, phase: str, checkpoint: str, trial_after: int,
                  show_intro: bool = True, presentation_pos: Optional[int] = None,
                  domain_map: Optional[Mapping[int, Mapping[str, str]]] = None) -> EstimateResult:
    """Run one estimate from the intro screen to the last question.

    block_index      : original block ID (picks the block's animals, labels the events)
    phase            : the original block's phase. It decides the estimate type (the hidden
                       attribute) and the TTL codes (P1 / P2)
    checkpoint       : 'middle' or 'end' (config.estimate.ESTIMATE_CHECKPOINTS)
    trial_after      : learning trial number this estimate follows (7, 15), for the log
    show_intro       : False skips the instruction screen (tests); the start event then
                       goes out on the first question's flip
    presentation_pos : this block's position for this participant (0-based), for the log
    domain_map       : competence domains per block and role; None = config.estimate.COMPETENCE_ESTIMATE_MAP
                       (the practice session passes its own)

    Side effect: each question's row is appended to estimates.csv as soon as the
    question ends, so earlier answers are kept even if the session stops.
    Esc saves the current question as 'aborted' and stops (result.aborted = True);
    the caller decides what to do next.
    """
    estimate_type = estimate_type_for_phase(phase)
    group = env.stim.animal_groups[block_index]
    this_id = estimate_id(block_index, checkpoint)
    if domain_map is None:
        domain_map = E.COMPETENCE_ESTIMATE_MAP
    # Seeded by subject and estimate: reproducible, and different at middle and end.
    items = build_estimate_items(estimate_type, block_index, env.stim, env.attrs, seed=f"{env.subject_id}|{this_id}",
                                  domain_map=domain_map)

    phase_number = PHASE_INT[phase]
    view = EstimateView(env.win, group, S.DOMAINS)

    # Start event on the next flip: the intro screen, or the first question without an intro.
    callonflip_estimate_start(env.win, env.neon, env.lj_handle, phase_number, block_index, checkpoint)
    if show_intro:
        _show_intro(env.win, intro_text(estimate_type, checkpoint, items))

    result = EstimateResult(estimate_id=this_id, estimate_type=estimate_type, checkpoint=checkpoint,
                             items=items)
    for position, item in enumerate(items):
        texts = _question_texts(item, items, position)
        view.set_question(texts['title'], texts['counter'], texts['question'], item.display_animals, item.domain)

        question_number = position + 1
        response = _run_question(env, view, phase_number, block_index, checkpoint, question_number)
        row = build_estimate_row(env, block_index, phase, checkpoint, trial_after, items, position, response,
                                  presentation_pos=presentation_pos)
        append_estimate_row(env.subject_dir, row)
        result.responses.append(response)

        if response.status == ABORTED:
            result.aborted = True
            break

    # A timed-out question does not make the estimate aborted: only Esc does.
    if result.aborted:
        outcome = ABORTED
    else:
        outcome = COMPLETE
    on_estimate_end(env.neon, env.lj_handle, phase_number, block_index, checkpoint, outcome)

    event.clearEvents()
    return result


# ── confidence rating after the estimate ──────────────────────────────────────

def make_estimate_confidence_view(win) -> ConfidenceView:
    """The estimate's confidence screen: question, scale and key hints only (no animals, icons or answers).

    Built before the estimate starts, so the rating appears right after the last answer.
    """
    H = int(win.size[1])
    return ConfidenceView(win, question=t("confidence_question_estimate"), center=(0, -H * 0.02))


def run_estimate_confidence(env: EstimateEnv, result: EstimateResult, block_index: int, phase: str,
                            trial_after: int, presentation_pos: Optional[int] = None,
                            view: Optional[ConfidenceView] = None) -> ConfidenceResponse:
    """One overall confidence rating for a completed estimate, saved to confidence.csv.

    Call only after run_estimate returned without an abort: its END event has gone out
    already, so the rating is a segment of its own (estimate END → rating onset → confirm).
    The estimate's own status is untouched; the returned rating has its own status
    ('aborted' on Esc — the caller decides what to do next).
    """
    if view is None:
        view = make_estimate_confidence_view(env.win)
    source = env.confidence_source
    if source is None:
        from task.ranking.inputs import KeySource
        source = env.confidence_source = KeySource(CONFIDENCE_KEYS)

    n_complete = 0
    for response in result.responses:
        if response.status == COMPLETE:
            n_complete += 1
    spec = ConfidenceSpec(assessment='estimate', assessment_id=result.estimate_id, block_idx=block_index,
                          phase=phase, phase_number=PHASE_INT[phase], checkpoint=result.checkpoint,
                          presentation_pos=presentation_pos, trial_after=trial_after,
                          estimate_type=result.estimate_type, n_items=len(result.items),
                          n_items_complete=n_complete)

    response = run_confidence(env.win, env.global_clock, source, view, spec, env.neon, env.lj_handle)
    append_confidence_row(env.subject_dir, build_confidence_row(spec, response, env.subject_id, env.session_id,
                                                                env.counterbalance_group))
    return response
