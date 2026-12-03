"""
Time-left bar tests (task/timer_bar.py).

    python -m unittest tests.test_timer_bar -v

Opens a small PsychoPy window for a few seconds.
"""

import unittest

from psychopy import visual

from config import settings as S
from task.timer_bar import TimerBar


class TestTimerBar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = visual.Window(size=(1000, 700), fullscr=False, units='pix', color=S.BACKGROUND_COLOR,
                                colorSpace='hex', screen=0, winType='pyglet', allowGUI=True)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def bar(self, limit=10.0):
        return TimerBar(self.win, limit)

    def test_no_limit_creates_and_draws_nothing(self):
        for limit in (None, 0):
            bar = TimerBar(object(), limit)        # no window needed: nothing is built
            bar.draw(5.0)
            self.assertFalse(hasattr(bar, '_fill'))

    def test_full_width_at_start(self):
        bar = self.bar()
        bar.draw(0.0)
        self.assertAlmostEqual(bar._fill.width, 1000 * S.TIMER_BAR_WIDTH)
        self.assertAlmostEqual(bar._fill.pos[0], 0.0)

    def test_shrinks_toward_the_left_edge(self):
        bar = self.bar()
        full = 1000 * S.TIMER_BAR_WIDTH
        bar.draw(2.5)
        self.assertAlmostEqual(bar._fill.width, full * 0.75)
        self.assertAlmostEqual(bar._fill.pos[0] - bar._fill.width / 2, -full / 2)   # left edge fixed

    def test_sits_at_the_bottom(self):
        bar = self.bar()
        self.assertAlmostEqual(bar._track.pos[1],
                               -350 + S.TIMER_BAR_BOTTOM_MARGIN + S.TIMER_BAR_HEIGHT / 2)

    def test_warn_color_in_the_last_fraction(self):
        bar = self.bar()
        normal = visual.Rect(self.win, fillColor=S.TIMER_BAR_COLOR).fillColor
        warn = visual.Rect(self.win, fillColor=S.TIMER_BAR_WARN_COLOR).fillColor
        bar.draw(10.0 * (1 - S.TIMER_BAR_WARN_FRACTION) - 0.1)
        self.assertEqual(list(bar._fill.fillColor), list(normal))
        bar.draw(10.0 * (1 - S.TIMER_BAR_WARN_FRACTION) + 0.1)
        self.assertEqual(list(bar._fill.fillColor), list(warn))

    def test_past_the_limit_only_the_track_is_left(self):
        bar = self.bar()
        bar.draw(9.0)
        width = bar._fill.width
        bar.draw(12.0)                             # fill not drawn, so not updated either
        self.assertAlmostEqual(bar._fill.width, width)


if __name__ == '__main__':
    unittest.main()
