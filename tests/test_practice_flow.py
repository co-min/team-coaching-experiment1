"""
Practice-session flow test: practice.main.main() with --block 0, --block 1 and --block all.

    python -m unittest tests.test_practice_flow -v

Everything runs as in the practice session: practice intro → 3 REAL team-selection
trials with feedback → end estimate → confidence → ranking intro → baseline ranking
→ confidence → one counterfactual probe → timed completion screen.
Key presses are emulated: the trials pick the best partner for the forced animal
(KeyScript from tests/test_trial_flow.py), the estimate / confidence / ranking screens
read ScriptedSource scripts. Instruction and completion screens show one frame; ITIs are skipped;
feedback is shortened.

Checked: the saved files, their row counts and that every ground-truth value, level and
displayed score comes from the practice tables; that every output lands under the
practice data folder (the experiment's data folder stays empty); that reruns never
overwrite; that LabJack and Neon are never used.
Opens a window on screen 0 for ~30 s. Output goes to a temporary folder.
"""

import contextlib
import csv
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psychopy import visual

import hardware.events as hw_events
import hardware.labjack as labjack
import hardware.neon as neon_mod
import practice.main as practice_main
import practice.run as practice_run
import recording.writers as writers
import task.block as block_mod
import task.estimate.run as estimate_run
import task.ranking.assessments as assessments
import task.screens.feedback as feedback
from config import confidence as C
from config import estimate as E
from config import paths
from config import ranking as R
from config import settings as S
from practice import setting as P
from recording.stimuli_loader import load_stimuli, pair_key
from task.ranking.inputs import ScriptedSource
from tests.test_trial_flow import ARROWS, KeyScript

SUBJECT = '901'
STIM = load_stimuli(P.COMPETENCE_CSV, P.SYNERGY_CSV)


def _script(*keys, t0=0.1, dt=0.05):
    return [(round(t0 + i * dt, 3), key) for i, key in enumerate(keys)]


ESTIMATE_ANSWER = _script('down', 'space')
CONFIDENCE_ANSWER = _script('right', 'space')
CONTINUE = _script('space')
# baseline: place top-to-bottom, submit / change screen / probe: move the 2nd team to the top, submit
RANKING_SCRIPTS = [_script(*(['space'] * 6), 'return'), CONTINUE, _script('down', 'space', 'up', 'space', 'return')]

# Best partner for each trial's forced animal → the displayed score (practice tables)
EXPECTED_TRIALS = {
    0: [('tennis', 'practice_cat', 'practice_fox', 60.0),
        ('repairing', 'practice_rabbit', 'practice_bear', 60.0),
        ('cooking', 'practice_fox', 'practice_rabbit', 50.0)],
    1: [('cooking', 'practice_siba', 'practice_penguin', 60.0),
        ('tennis', 'practice_panda', 'practice_dog', 60.0),
        ('repairing', 'practice_dog', 'practice_siba', 50.0)],
}


def _read_csv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _best_partner(stim, domain, forced, char_order):
    return max((a for a in char_order if a != forced),
               key=lambda a: stim.scores[pair_key(stim.char_code[forced], stim.char_code[a])][domain])


@unittest.skipUnless(S.FIRST_CHOICE_MODE == 'forced', "trial scripts assume forced first choice")
class TestPracticeFlow(unittest.TestCase):

    def _run(self, tmp: Path, block_arg: str):
        """practice.main.main(['--block', block_arg]) with emulated keys. Returns the run log."""
        win = visual.Window(size=(1000, 700), fullscr=False, units='pix', color=S.BACKGROUND_COLOR,
                            colorSpace='hex', screen=0, winType='pyglet', allowGUI=True)
        keys = KeyScript(win)
        log = {'texts': [], 'advance_keys': [], 'done': [], 'ttl_handles': [], 'feedback': []}
        real_runners = dict(block_mod.TRIAL_RUNNERS)

        def scripted_runner(phase):
            def run(win, clock, frame_log, factory, stim, domain, char_order, handle,
                    neon_client=None, forced_first=None):
                partner = _best_partner(stim, domain, forced_first, char_order)
                keys.arm(frame_log, [('CHOICE2', 5, [ARROWS[char_order.index(partner)]]),
                                     ('CHOICE2', 10, ['space'])])
                try:
                    return real_runners[phase](win, clock, frame_log, factory, stim, domain, char_order,
                                               handle, neon_client=neon_client, forced_first=forced_first)
                finally:
                    keys.arm(None, [])
            return run

        def one_frame_instructions(win, text, advance_key='space'):
            log['texts'].append(text)
            log['advance_keys'].append(advance_key)
            win.flip()

        def one_frame_message(win, text, duration=2.5):
            log['done'].append((len(log['texts']), duration))   # after how many instruction screens
            win.flip()

        real_feedback = feedback.run_feedback

        def logged_feedback(win, score, domain, **kwargs):
            log['feedback'].append((domain, score, kwargs['animal1'], kwargs['animal2']))
            return real_feedback(win, score, domain, **kwargs)

        real_estimate_env, real_ranking_env = block_mod.make_estimate_env, block_mod.make_ranking_env

        def scripted_estimate_env(*args, **kwargs):
            # the real factory (so attrs come from stim.competence_csv); only the key input is scripted
            env = real_estimate_env(*args, **kwargs)
            log.setdefault('estimate_attrs', []).append(env.attrs)
            return dataclasses.replace(
                env, source=ScriptedSource([ESTIMATE_ANSWER] * 6, key_map=E.ESTIMATE_KEYS),
                confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

        def scripted_ranking_env(*args, **kwargs):
            env = real_ranking_env(*args, **kwargs)
            return dataclasses.replace(
                env, source=ScriptedSource(RANKING_SCRIPTS),
                confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

        def never(name):
            def fail(*args, **kwargs):
                raise AssertionError(f"practice must not call {name}")
            return fail

        main_data = tmp / 'main_data'          # stands in for the experiment's data/ folder
        patches = [
            mock.patch.object(P, 'DATA_DIR', tmp / 'practice' / 'data'),
            mock.patch.object(writers, 'DATA_DIR', main_data),
            mock.patch.object(paths, 'DATA_DIR', main_data),
            mock.patch.object(paths, 'ANIMAL_IMAGE_DIR', paths.ANIMAL_IMAGE_DIR),   # restored afterwards
            mock.patch.object(practice_run, 'create_window', lambda: win),
            mock.patch.object(practice_run, 'get_subject_info', never('the subject dialog')),
            mock.patch.object(labjack, 'init_labjack', never('init_labjack')),
            mock.patch.object(neon_mod, 'NeonEventClient', never('NeonEventClient')),
            mock.patch.object(hw_events, 'send_trigger',
                              lambda handle, code, *a, **k: log['ttl_handles'].append(handle)),
            mock.patch.object(practice_run, 'show_instructions', one_frame_instructions),
            mock.patch.object(practice_run, 'show_message', one_frame_message),
            mock.patch.object(estimate_run, 'show_instructions', one_frame_instructions),
            mock.patch.object(assessments, 'show_instructions', one_frame_instructions),
            mock.patch.dict(block_mod.TRIAL_RUNNERS, {p: scripted_runner(p) for p in real_runners}),
            mock.patch.object(block_mod, 'run_gaussian_iti', lambda *a, **k: None),
            mock.patch.object(block_mod, 'run_feedback', logged_feedback),
            mock.patch.object(feedback, 'FB_TIME', 0.05),
            mock.patch.object(block_mod, 'make_estimate_env', scripted_estimate_env),
            mock.patch.object(block_mod, 'make_ranking_env', scripted_ranking_env),
            mock.patch.object(E, 'CONFIRM_FEEDBACK_S', 0.0),
            mock.patch.object(R, 'CONFIRM_FEEDBACK_S', 0.0),
            mock.patch.object(C, 'CONFIRM_FEEDBACK_S', 0.0),
            mock.patch.object(C, 'CONFIDENCE_ENABLED', True),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            quit_mock = stack.enter_context(mock.patch.object(practice_run.core, 'quit'))
            practice_main.main(['--block', block_arg, '--subject', SUBJECT])
        keys.restore()
        quit_mock.assert_called_once()                          # normal end, not an Esc quit
        self.assertFalse(main_data.exists(), "practice wrote into the experiment's data folder")
        self.assertTrue(all(handle is None for handle in log['ttl_handles']), "LabJack handle used")
        return log

    def _subject_dir(self, tmp: Path, number: int, session: int = 1) -> Path:
        return (tmp / 'practice' / 'data' / f'sub-{SUBJECT}' / f'block-{number:02d}'
                / f'ses-{session:03d}' / f'sub-{SUBJECT}')

    def _check_block(self, subject_dir: Path, number: int):
        block = P.PRACTICE_BLOCKS[number]
        idx = block.block_index
        for name in ('practice_run.json', 'session_metadata.json', 'summary.json', 'trials.csv', 'frames.csv',
                     'estimates.csv', 'confidence.csv', 'rankings.csv', 'ranking_events.csv'):
            self.assertTrue((subject_dir / name).is_file(), f"block {number}: missing {name}")
        self.assertEqual(len(list((subject_dir / 'rankings').glob('*.json'))), 2)
        self.assertTrue((subject_dir / f'block_{idx}' / block.phase).is_dir())

        note = json.loads((subject_dir / 'practice_run.json').read_text(encoding='utf-8'))
        self.assertEqual((note['practice_block'], note['phase'], note['labjack'], note['neon']),
                         (number, block.phase, False, False))

        # trials: 3, real choices of the best partner, displayed scores from the practice table
        trials = _read_csv(subject_dir / 'trials.csv')
        self.assertEqual(len(trials), 3)
        for row, (domain, forced, partner, score) in zip(trials, EXPECTED_TRIALS[number]):
            self.assertEqual((row['block'], row['phase'], row['domain']), (f'block_{idx}', block.phase, domain))
            self.assertEqual((row['forced_first_animal'], float(row['feedback_score'])), (forced, score))
            self.assertIn(partner, row['selected_team'])

        # estimate: 6 synergy pairs / 4 competence animals, truth from the practice table
        estimates = _read_csv(subject_dir / 'estimates.csv')
        self.assertTrue(all(r['checkpoint'] == 'end' and r['trial_after'] == '3' for r in estimates))
        if block.phase == 'phase_1':
            truth = {r['pair_id']: float(r['true_attribute_value']) for r in estimates}
            self.assertEqual(truth, {'A+B': 0.8, 'A+C': 1.4, 'A+D': 1.0, 'B+C': 1.0, 'B+D': 1.4, 'C+D': 0.8})
        else:
            truth = {r['animal_name']: (r['domain'], float(r['true_attribute_value'])) for r in estimates}
            self.assertEqual(truth, {'practice_siba': ('cooking', 2.0), 'practice_panda': ('tennis', 8.0),
                                     'practice_penguin': ('repairing', 5.0), 'practice_dog': ('repairing', 5.5)})

        # confidence: after the estimate and after the baseline ranking
        confidence = _read_csv(subject_dir / 'confidence.csv')
        self.assertEqual([r['assessment_kind'] for r in confidence], ['estimate', 'ranking'])
        self.assertTrue(all(r['status'] == 'complete' for r in confidence))

        # rankings: baseline + exactly one revised ranking, practice domain and probe
        rankings = _read_csv(subject_dir / 'rankings.csv')
        self.assertEqual(len(rankings), 2)
        baseline, revised = rankings
        self.assertTrue(all(r['domain'] == block.ranking_domain and r['status'] == 'complete' for r in rankings))
        kind, roles, value = block.probe
        self.assertEqual((revised['change_kind'], revised['change_roles'], float(revised['change_value'])),
                         (kind, '+'.join(roles), value))
        expected_levels = {0: ('low', 'high'), 1: ('high', 'low')}[number]
        self.assertEqual((revised['change_level_from'], revised['change_level']), expected_levels)
        self.assertNotEqual(baseline['true_order'], revised['true_order'])
        top_true = {0: 'C+D', 1: 'B+D'}[number]                 # the team the probe puts first
        self.assertTrue(revised['true_order'].startswith(top_true), revised['true_order'])

    def test_block_0_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = self._run(tmp, '0')
            self._check_block(self._subject_dir(tmp, 0), 0)
            self.assertFalse((tmp / 'practice' / 'data' / f'sub-{SUBJECT}' / 'block-01').exists())
            self.assertEqual(log['done'], [(len(log['texts']), P.DONE_DURATION_S)])   # completion screen last
            self.assertIn('본 실험' if not S.MODE_ENG else 'main task', log['texts'][0])
            self.assertEqual(len(log['feedback']), 3)
            self.assertEqual(log['estimate_attrs'][0].competence['A']['repairing'], 8.0)   # practice table

    def test_block_1_only_and_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            self._run(tmp, '1')
            self._run(tmp, '1')
            first, second = self._subject_dir(tmp, 1, 1), self._subject_dir(tmp, 1, 2)
            self._check_block(first, 1)
            self._check_block(second, 1)                           # the rerun did not touch ses-001
            self.assertFalse((tmp / 'practice' / 'data' / f'sub-{SUBJECT}' / 'block-00').exists())

    def test_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = self._run(tmp, 'all')
            self._check_block(self._subject_dir(tmp, 0), 0)
            self._check_block(self._subject_dir(tmp, 1), 1)
            self.assertEqual(len(log['done']), 2)                  # one completion screen per block
            self.assertEqual(log['done'][-1][0], len(log['texts']))   # the last screen of the run
            self.assertEqual(len(log['feedback']), 6)


if __name__ == '__main__':
    unittest.main()
