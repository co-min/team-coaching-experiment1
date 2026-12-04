"""
Task-design figures: every screen of the task as PNG, in presentation order.

The screens are the real ones (main.run_block for the first two blocks of group A),
driven by emulated key presses; each distinct screen state is saved once.

    block1_phase1/   original block 0 (competence visible → synergy estimate)
    block2_phase2/   original block 1 (synergy visible → competence estimate)
        phase instruction → trial 1 (ITI → domain onset → choice 2 with the forced first animal
        → hover → confirm → feedback) → middle estimate (intro + first question) → confidence
        → end estimate intro → confidence → ranking intro → baseline → baseline confidence
        → probe 1 change → revised ranking → reset → probe 2 change → revised ranking
    extras/          break screen, ending (leaderboard with placeholder entries)

Trials 2–15 run without a response and are not captured; only the first estimate
question is captured (the others look the same). The photodiode marker is not drawn.

Usage (from the project root)
-----------------------------
    python -m tools.capture_task_figures            # Korean
    python -m tools.capture_task_figures --eng      # English

Output: data/figures/task_design/{ko|en}/  (nothing is written to data/sub-*)
"""

import argparse
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
from psychopy import core, event, visual

from config import settings as S
from config.paths import DATA_DIR

OUT_DIR = DATA_DIR / "figures" / "task_design"
SUBJECT_ID = '901'                     # odd → group A; also seeds the option shuffles
ARROWS = ['up', 'down', 'right', 'left']   # slot index → key (task.keyboard.ArrowKeyboard)


def _script(*keys, t0=0.8, dt=0.8):
    """[(rt, key), ...] at t0, t0+dt, ... — slow enough that every state is drawn."""
    return [(round(t0 + i * dt, 3), key) for i, key in enumerate(keys)]


ESTIMATE_ANSWER = _script('down', 'space')
CONFIDENCE_ANSWER = _script('right', 'space')         # → highlights 3
CONTINUE = _script('space')
# baseline: place top-to-bottom, submit / probe 1: move the 2nd team to the top / probe 2: submit unchanged
RANKING_SCRIPTS = [_script(*(['space'] * 6), 'return'), CONTINUE,
                   _script('down', 'space', 'up', 'space', 'return'),
                   CONTINUE, CONTINUE, _script('return')]


class Capture:
    """Wraps win.flip: saves the back buffer whenever it differs from the last saved frame.

    context : name used in the file names, set by the wrappers below
    enabled : False → flips are not captured (trials 2–15, later estimate questions)
    plan    : [(label, n, keys)] — inject keys after the n-th flip of that label
    """

    def __init__(self, win):
        self.win, self._flip = win, win.flip
        self.out_dir = None
        self.context, self.enabled = '', False
        self.plan, self.count = [], {}
        self._last, self._n = None, 0
        win.flip = self.flip

    def start_folder(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        self._last, self._n = None, 0

    def label(self, segment: str = '') -> str:
        return f"{self.context}_{segment}" if segment else self.context

    def flip(self, *args, segment: str = '', **kwargs):
        label = self.label(segment)
        if self.enabled:
            self._save(label)
        t = self._flip(*args, **kwargs)
        self.count[label] = self.count.get(label, 0) + 1
        for p_label, n, keys in self.plan:
            if p_label == label and n == self.count[label]:
                for key in keys:
                    event._onPygletKey(key, 0, emulated=True)
        return t

    def _save(self, label: str) -> None:
        image = self.win.getMovieFrame(buffer='back')
        self.win.movieFrames = []
        pixels = np.asarray(image)
        if self._last is not None and np.array_equal(pixels, self._last):
            return
        self._last = pixels
        self._n += 1
        image.save(self.out_dir / f"{self._n:02d}_{label}.png")


def _install(cap: Capture, stim):
    """Patches that route the real block flow through the capture. Returns the patch list."""
    import main as main_mod
    import recording.writers as writers
    import task.block as block_mod
    import task.estimate.run as estimate_run
    import task.ranking.assessments as assessments
    import task.screens.ending as ending_mod
    from config import confidence as C
    from config import estimate as E
    from recording.stimuli_loader import pair_key
    from task.estimate.run import EstimateEnv
    from task.ranking.assessments import RankingEnv
    from task.ranking.inputs import ScriptedSource
    from task.ranking.items import load_attributes

    attrs = load_attributes(stim.synergy)
    real_instructions = main_mod.show_instructions
    real_trials = dict(block_mod.TRIAL_RUNNERS)
    real_iti, real_feedback = block_mod.run_gaussian_iti, block_mod.run_feedback
    real_question = estimate_run._run_question

    def scoped(context, fn, enabled=True):
        def run(*args, **kwargs):
            cap.context, cap.enabled = context, enabled
            try:
                return fn(*args, **kwargs)
            finally:
                cap.enabled = False
        return run

    def instructions(name):
        # waitKeys clears the key buffer before listening, so an injected key would be lost:
        # the real screen is drawn and flipped, then the wait returns at once.
        def show(win, text, advance_key='space'):
            with mock.patch.object(event, 'waitKeys', lambda *a, **k: [advance_key]):
                scoped(name, real_instructions)(win, text, advance_key=advance_key)
        return show

    def trial_runner(phase):
        def run(win, clock, frame_log, factory, stim, domain, char_order, handle,
                neon_client=None, forced_first=None):
            if frame_log['trial_id'] != 0:
                return None                         # no response → no feedback, nothing to capture
            # forced first animal + its best partner (a perfect-score trial)
            first = stim.char_code[forced_first]
            partner = max((a for a in char_order if a != forced_first),
                          key=lambda a: stim.scores[pair_key(first, stim.char_code[a])][domain])
            key = ARROWS[char_order.index(partner)]
            cap.context = 'trial'
            cap.plan = [('trial_CHOICE2', 40, [key]), ('trial_CHOICE2', 90, ['space'])]
            cap.count = {}
            real_flip = cap.flip
            win.flip = lambda *a, **k: real_flip(*a, segment=frame_log['segment'], **k)
            try:
                return scoped('trial', real_trials[phase])(win, clock, frame_log, factory, stim, domain,
                                                           char_order, handle, neon_client=neon_client,
                                                           forced_first=forced_first)
            finally:
                win.flip = real_flip
        return run

    def iti(win, global_clock, frame_log, **kwargs):
        if frame_log['trial_id'] == 0:
            scoped('trial_ITI', real_iti)(win, global_clock, frame_log, **kwargs)

    def question(env, view, phase_number, block_index, checkpoint, question_number):
        enabled = checkpoint == 'middle' and question_number == 1
        return scoped(f'estimate_{checkpoint}_q{question_number}', real_question, enabled)(
            env, view, phase_number, block_index, checkpoint, question_number)

    def estimate_env(win, global_clock, stim, subject_id, subject_dir, session_id=None,
                     lj_handle=None, neon=None, counterbalance_group=None):
        return EstimateEnv(win=win, global_clock=global_clock,
                           source=ScriptedSource([ESTIMATE_ANSWER] * 12, key_map=E.ESTIMATE_KEYS),
                           stim=stim, attrs=attrs, subject_id=subject_id, subject_dir=subject_dir,
                           session_id=session_id, lj_handle=lj_handle, neon=neon,
                           counterbalance_group=counterbalance_group,
                           confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

    def ranking_env(win, global_clock, stim, subject_id, subject_dir, session_id=None,
                    lj_handle=None, neon=None, counterbalance_group=None):
        return RankingEnv(win=win, global_clock=global_clock, source=ScriptedSource(RANKING_SCRIPTS),
                          stim=stim, attrs=attrs, subject_id=subject_id, subject_dir=subject_dir,
                          session_id=session_id, counterbalance_group=counterbalance_group,
                          lj_handle=lj_handle, neon=neon,
                          confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

    probe = {'change': 0, 'revised': 0}

    def numbered(kind, fn):
        def run(*args, **kwargs):
            probe[kind] += 1
            return scoped(f'ranking_probe{probe[kind]}_{kind}', fn)(*args, **kwargs)
        return run

    def reset_probe_count(fn):
        def run(*args, **kwargs):
            probe.update(change=0, revised=0)
            return fn(*args, **kwargs)
        return run

    tmp = Path(tempfile.mkdtemp())
    return tmp, [
        mock.patch.object(writers, 'DATA_DIR', tmp),
        mock.patch.object(ending_mod, 'DATA_DIR', tmp),
        mock.patch('hardware.events.send_trigger', lambda *a, **k: None),
        mock.patch.object(main_mod, 'show_instructions', instructions('instruction')),
        mock.patch.object(estimate_run, 'show_instructions', instructions('estimate_intro')),
        mock.patch.object(assessments, 'show_instructions', instructions('ranking_intro')),
        mock.patch.dict(block_mod.TRIAL_RUNNERS, {p: trial_runner(p) for p in real_trials}),
        mock.patch.object(block_mod, 'run_gaussian_iti', iti),
        mock.patch.object(block_mod, 'run_feedback', scoped('trial_FEEDBACK', real_feedback)),
        mock.patch.object(block_mod, 'make_estimate_env', estimate_env),
        mock.patch.object(block_mod, 'make_ranking_env', ranking_env),
        mock.patch.object(block_mod, 'run_block_rankings', reset_probe_count(assessments.run_block_rankings)),
        mock.patch.object(estimate_run, '_run_question', question),
        mock.patch.object(estimate_run, 'run_confidence', scoped('estimate_confidence', estimate_run.run_confidence)),
        mock.patch.object(assessments, 'run_confidence', scoped('ranking_confidence', assessments.run_confidence)),
        mock.patch.object(assessments, 'run_sequential_ranking',
                          scoped('ranking_baseline', assessments.run_sequential_ranking)),
        mock.patch.object(assessments, 'show_change_screen', numbered('change', assessments.show_change_screen)),
        mock.patch.object(assessments, 'run_revised_ranking', numbered('revised', assessments.run_revised_ranking)),
        mock.patch.object(assessments, 'show_reset_screen',
                          scoped('ranking_reset', assessments.show_reset_screen)),
    ]


# Placeholder leaderboard for the ending figure (the run itself has only one trial with a response).
_LEADERBOARD = [{'subject_id': '101', 'accuracy': 0.82}, {'subject_id': '102', 'accuracy': 0.74},
                {'subject_id': '103', 'accuracy': 0.69}, {'subject_id': '104', 'accuracy': 0.61},
                {'subject_id': '105', 'accuracy': 0.55}]


def _extras(cap: Capture, win, stim, tmp: Path) -> None:
    """Break screen and ending screen, outside the block flow."""
    import main as main_mod
    import task.screens.ending as ending_mod
    from config.strings import t

    cap.start_folder(cap.out_dir.parent / "extras")
    main_mod.show_instructions(win, t("inst_break"), advance_key="t")

    cap.plan, cap.count = [('ending', 30, ['space'])], {}
    with mock.patch.object(ending_mod, '_load_all_accuracies', lambda *a: [dict(e) for e in _LEADERBOARD]), \
         mock.patch.object(ending_mod, '_accuracy_from_csv', lambda *a: 0.71):
        cap.context, cap.enabled = 'ending', True
        ending_mod.run_ending(win, SUBJECT_ID, 4260, max_trial_score=stim.max_trial_score, elapsed_seconds=1830)
        cap.enabled = False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eng", action="store_true", help="English text")
    args = ap.parse_args()
    S.MODE_ENG = args.eng
    S.USE_NEON = False

    import main as main_mod
    from contextlib import ExitStack
    from hardware.frame_marker import init_marker
    from hardware.neon import NullNeonClient
    from recording.stimuli_loader import load_stimuli
    from task.block import BlockEnv
    from task.forced_first import attach_forced_first
    from task.schedule import block_order, generate_block_schedules
    from task.visuals import VisualObjectFactory

    out = OUT_DIR / ("en" if args.eng else "ko")
    if out.exists():
        shutil.rmtree(out)

    stim = load_stimuli()
    schedules = generate_block_schedules(stim.animal_groups)
    if S.FIRST_CHOICE_MODE == 'forced':
        attach_forced_first(schedules, stim.animal_groups, stim.char_code)

    win = visual.Window(size=S.WINDOW_SIZE, fullscr=False, units='pix', color=S.BACKGROUND_COLOR,
                        colorSpace='hex', screen=0, winType='pyglet', allowGUI=True)
    cap = Capture(win)
    # The marker stays (its extra flip after a response is part of the flow) but is never drawn.
    init_marker(win).draw = lambda: None
    factory = VisualObjectFactory(win, stim.animal_groups, S.DOMAINS)
    tmp, patches = _install(cap, stim)
    order = block_order('A')
    try:
        with ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            env = BlockEnv(win=win, global_clock=core.Clock(), factory=factory, stim=stim,
                           subject_id=SUBJECT_ID, handle=None, neon_client=NullNeonClient(),
                           session_id='figures', counterbalance_group='A')
            cumulative = {'total': 0, 'phase': 0, **{d: 0 for d in S.DOMAINS}}
            for presentation_pos in (0, 1):
                block_id = order[presentation_pos]
                phase = S.BLOCK_PHASES[block_id]
                cap.start_folder(out / f"block{presentation_pos + 1}_{phase.replace('_', '')}")
                main_mod.run_block(env, block_id, presentation_pos, len(order), schedules[block_id], cumulative)
            _extras(cap, win, stim, tmp)
    finally:
        win.close()
        shutil.rmtree(tmp, ignore_errors=True)

    for folder in sorted(p for p in out.iterdir() if p.is_dir()):
        print(f"{folder}: {len(list(folder.glob('*.png')))} PNG")


if __name__ == "__main__":
    main()
