"""
Practice session (practice/): tables, schedule, probes and config, checked without a window.

    python -m unittest tests.test_practice -v

The whole practice flow (real screens, saved files) is tests/test_practice_flow.py.
"""

import itertools
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from config import paths
from config import settings as S
from config.ranking import PROBE_KIND_BY_PHASE
from hardware.events import choice_trigger_code, on_choice_lj
import hardware.events as hw_events
from practice import setting as P
from practice.instructions import practice_done, practice_intro
from practice.main import block_numbers, parse_args
from practice.run import new_session_dir, probe_conditions
from practice.trials import load_schedule, schedule_problems
from recording.stimuli_loader import load_stimuli
from task.estimate.items import build_estimate_items, estimate_type_for_phase
from task.ranking.assessments import block_probes, change_level, original_level
from task.ranking.items import load_attributes, pair_items, role_map
from task.ranking.schedule import probe_condition_problems

STIM = load_stimuli(P.COMPETENCE_CSV, P.SYNERGY_CSV)
ATTRS = load_attributes(STIM.synergy, STIM.competence_csv)
SCHEDULES = load_schedule(P.TRIAL_SCHEDULE_CSV)
MAIN_STIM = load_stimuli()

ANIMAL_SETS = {
    0: {'A': 'practice_bear', 'B': 'practice_fox', 'C': 'practice_rabbit', 'D': 'practice_cat'},
    1: {'A': 'practice_siba', 'B': 'practice_panda', 'C': 'practice_penguin', 'D': 'practice_dog'},
}
LEVELS = {   # role → (cooking, repairing, tennis) level, the agreed practice table
    'A': ('low', 'high', 'mid'), 'B': ('mid', 'low', 'high'),
    'C': ('high', 'mid', 'low'), 'D': ('low', 'mid', 'high'),
}
SYNERGY = {('A', 'B'): 0.8, ('A', 'C'): 1.4, ('A', 'D'): 1.0, ('B', 'C'): 1.0, ('B', 'D'): 1.4, ('C', 'D'): 0.8}


def _ranking(attrs, block, domain):
    """[(team label, performance)] best first."""
    items = pair_items(STIM.animal_groups[block.block_index], STIM.char_code)
    scored = [(item.label, attrs.performance(item.roles, domain)) for item in items]
    return sorted(scored, key=lambda pair: -pair[1])


def _labels(ranking):
    return [label.replace('practice_', '') for label, _ in ranking]


class TestTables(unittest.TestCase):
    def test_two_disjoint_animal_sets(self):
        self.assertEqual(len(STIM.animal_groups), 2)
        for number, block in P.PRACTICE_BLOCKS.items():
            group = STIM.animal_groups[block.block_index]
            self.assertEqual(role_map(group, STIM.char_code), ANIMAL_SETS[number])
        self.assertFalse(set(STIM.animal_groups[0]) & set(STIM.animal_groups[1]))

    def test_no_animal_shared_with_the_experiment(self):
        main_animals = {a for group in MAIN_STIM.animal_groups for a in group}
        practice_animals = {a for group in STIM.animal_groups for a in group}
        self.assertFalse(practice_animals & main_animals)

    def test_every_image_is_in_practice_img(self):
        for animal in itertools.chain(*STIM.animal_groups):
            self.assertTrue((P.IMG_DIR / f"{animal}.png").is_file(), animal)

    def test_levels(self):
        for role, levels in LEVELS.items():
            for domain, level in zip(S.DOMAINS, levels):
                value = ATTRS.competence[role][domain]
                self.assertEqual(STIM.competence_level(value), level, (role, domain))
                # the trial border colour uses the integer table; same level
                self.assertEqual(STIM.competence_level(STIM.competence[role][domain]), level, (role, domain))
        self.assertEqual(dict(ATTRS.synergy), SYNERGY)
        self.assertEqual([STIM.synergy_level(v) for v in (0.8, 1.0, 1.4)], ['low', 'mid', 'high'])

    def test_displayed_scores_10_to_60(self):
        for domain in S.DOMAINS:
            self.assertEqual(sorted(s[domain] for s in STIM.scores.values()), [10.0, 20.0, 30.0, 40.0, 50.0, 60.0])

    def test_ground_truth_is_the_practice_table(self):
        # Role A repairing: 8.0 in the practice table, 4.6 in the experiment's.
        self.assertEqual(STIM.competence_csv, P.COMPETENCE_CSV)
        self.assertEqual(ATTRS.competence['A']['repairing'], 8.0)


class TestSchedule(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(schedule_problems(SCHEDULES, P.PRACTICE_BLOCKS, STIM.animal_groups), [])

    def test_three_trials_per_block(self):
        self.assertEqual({n: len(trials) for n, trials in SCHEDULES.items()}, {0: 3, 1: 3})

    def test_design(self):
        for number, block in P.PRACTICE_BLOCKS.items():
            trials = SCHEDULES[number]
            self.assertEqual(sorted(t['domain'] for t in trials), sorted(S.DOMAINS), number)
            self.assertEqual(trials[-1]['domain'], block.ranking_domain, number)
            self.assertEqual(len({t['forced_first'] for t in trials}), 3, number)

    def test_problems_are_reported(self):
        bad = {0: SCHEDULES[0][:2], 1: [dict(SCHEDULES[1][0], forced_first='practice_bear')] + SCHEDULES[1][1:]}
        problems = schedule_problems(bad, P.PRACTICE_BLOCKS, STIM.animal_groups)
        self.assertTrue(any('2 trials' in p for p in problems), problems)
        self.assertTrue(any('forced first' in p for p in problems), problems)

    def test_block_phase_matches_shared_code(self):
        for block in P.PRACTICE_BLOCKS.values():
            self.assertEqual(S.BLOCK_PHASES[block.block_index], block.phase)


class TestRankingsAndProbes(unittest.TestCase):
    BASELINES = {
        0: ['bear+rabbit', 'fox+rabbit', 'fox+cat', 'rabbit+cat', 'bear+fox', 'bear+cat'],
        1: ['siba+penguin', 'siba+dog', 'panda+dog', 'penguin+dog', 'siba+panda', 'panda+penguin'],
    }
    REVISED = {
        0: ['rabbit+cat', 'bear+rabbit', 'fox+rabbit', 'fox+cat', 'bear+fox', 'bear+cat'],
        1: ['panda+dog', 'siba+penguin', 'penguin+dog', 'siba+dog', 'panda+penguin', 'siba+panda'],
    }
    LEVEL_CHANGE = {0: ('low', 'high'), 1: ('high', 'low')}

    def test_baseline_rankings(self):
        for number, block in P.PRACTICE_BLOCKS.items():
            ranking = _ranking(ATTRS, block, block.ranking_domain)
            self.assertEqual(_labels(ranking), self.BASELINES[number])
            self.assertEqual(len({value for _, value in ranking}), 6, "exact tie")

    def test_probe_rules(self):
        for number, block in P.PRACTICE_BLOCKS.items():
            self.assertEqual(block.probe[0], PROBE_KIND_BY_PHASE[block.phase])   # the hidden attribute
            self.assertEqual(probe_condition_problems([[block.probe]], [block.phase], n_probes=1), [])

    def test_probe_changes_level_and_ranking(self):
        for number, block in P.PRACTICE_BLOCKS.items():
            [probe] = block_probes(block.block_index, probe_conditions(block), block.ranking_domain)
            self.assertEqual(probe.domain, block.ranking_domain)
            level_from, _ = original_level(STIM, ATTRS, probe.change)
            level_to, _ = change_level(STIM, probe.change)
            self.assertEqual((level_from, level_to), self.LEVEL_CHANGE[number])
            revised = _ranking(ATTRS.with_change(probe.change), block, block.ranking_domain)
            self.assertEqual(_labels(revised), self.REVISED[number])
            self.assertEqual(len({value for _, value in revised}), 6, "exact tie")


class TestEstimateItems(unittest.TestCase):
    def test_synergy_block(self):
        block = P.PRACTICE_BLOCKS[0]
        self.assertEqual(estimate_type_for_phase(block.phase), 'synergy')
        items = build_estimate_items('synergy', block.block_index, STIM, ATTRS, seed='x',
                                     domain_map=P.COMPETENCE_ESTIMATE_MAP)
        self.assertEqual({item.roles: item.true_value for item in items}, SYNERGY)

    def test_competence_block(self):
        block = P.PRACTICE_BLOCKS[1]
        self.assertEqual(estimate_type_for_phase(block.phase), 'competence')
        items = build_estimate_items('competence', block.block_index, STIM, ATTRS, seed='x',
                                     domain_map=P.COMPETENCE_ESTIMATE_MAP)
        got = {item.animals[0]: (item.domain, item.true_value, item.true_level) for item in items}
        self.assertEqual(got, {
            'practice_siba':    ('cooking', 2.0, 'low'),
            'practice_panda':   ('tennis', 8.0, 'high'),
            'practice_penguin': ('repairing', 5.0, 'mid'),
            'practice_dog':     ('repairing', 5.5, 'mid'),
        })


class TestCommandLineAndFolders(unittest.TestCase):
    def test_block_choices(self):
        self.assertEqual(block_numbers(parse_args(['--block', '0']).block), [0])
        self.assertEqual(block_numbers(parse_args(['--block', '1']).block), [1])
        self.assertEqual(block_numbers(parse_args(['--block', 'all']).block), [0, 1])
        with self.assertRaises(SystemExit), mock.patch('sys.stderr'):
            parse_args(['--block', '2'])

    def test_sessions_never_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = new_session_dir('007', 0, root)
            (first / 'keep.txt').write_text('x')
            second = new_session_dir('007', 0, root)
            other_block = new_session_dir('007', 1, root)
            self.assertEqual(first, root / 'sub-007' / 'block-00' / 'ses-001')
            self.assertEqual(second, root / 'sub-007' / 'block-00' / 'ses-002')
            self.assertEqual(other_block, root / 'sub-007' / 'block-01' / 'ses-001')
            self.assertEqual((first / 'keep.txt').read_text(), 'x')

    def test_practice_data_is_inside_practice(self):
        self.assertEqual(P.DATA_DIR, Path(paths.ROOT_DIR) / 'practice' / 'data')
        self.assertNotEqual(P.DATA_DIR, paths.DATA_DIR)


class TestInstructions(unittest.TestCase):
    def test_unrelated_note_and_label(self):
        for eng, note, label in ((False, '본 실험에 나오는 동물들과 관계가 없어요', '[연습 라운드 2]'),
                                 (True, 'unrelated to those in the main task', '[Practice block 2]')):
            with self.subTest(eng=eng), mock.patch.object(S, 'MODE_ENG', eng):
                for phase in ('phase_1', 'phase_2'):
                    text = practice_intro(phase, 1)   # block 1 is shown as 2
                    self.assertIn(note, text)
                    self.assertIn(label, text)
                self.assertIn(label, practice_done(1))

    def test_forced_note_follows_first_choice_mode(self):
        with mock.patch.object(S, 'MODE_ENG', True):
            with mock.patch.object(S, 'FIRST_CHOICE_MODE', 'forced'):
                self.assertIn('already assigned', practice_intro('phase_1', 1))
            with mock.patch.object(S, 'FIRST_CHOICE_MODE', 'free'):
                self.assertNotIn('already assigned', practice_intro('phase_1', 1))


class TestSharedDefaultsUnchanged(unittest.TestCase):
    """The shared-module changes keep the experiment's behaviour."""

    def test_default_tables_and_images(self):
        self.assertEqual(MAIN_STIM.competence_csv, paths.COMPETENCE_CSV)
        self.assertEqual(paths.ANIMAL_IMAGE_DIR, paths.IMAGE_DIR / 'objectives')
        self.assertEqual(Path(paths.animal_image('duck')), paths.IMAGE_DIR / 'objectives' / 'duck.png')
        self.assertEqual(load_attributes(MAIN_STIM.synergy, MAIN_STIM.competence_csv),
                         load_attributes(MAIN_STIM.synergy))

    def test_choice_trigger_codes(self):
        sent = []
        with mock.patch.object(hw_events, 'send_trigger', lambda handle, code, *a, **k: sent.append(code)):
            on_choice_lj(None, 1, 2, 'duck')
            on_choice_lj(None, 2, 1, 'sheep')
            on_choice_lj(None, 1, 2, 'practice_bear')     # no code → nothing sent, no KeyError
        self.assertEqual(sent, [choice_trigger_code(1, 2, 'duck'), choice_trigger_code(2, 1, 'sheep')])
        self.assertNotIn(None, sent)


if __name__ == '__main__':
    unittest.main()
