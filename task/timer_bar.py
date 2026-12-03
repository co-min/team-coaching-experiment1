"""
timer_bar.py
------------
Shrinking bar at the bottom of the screen that shows the time left on a
response screen. With no time limit (None / 0) nothing is created or drawn,
so screens without a deadline look exactly as before.
"""

from typing import Optional

from psychopy import visual

import config.settings as cfg


class TimerBar:
    """Full bar at elapsed = 0, empty at elapsed = limit; shrinks toward the left edge."""

    def __init__(self, win: visual.Window, limit: Optional[float]):
        self.limit = limit
        if not limit:
            return
        W, H = win.size
        self._width = W * cfg.TIMER_BAR_WIDTH
        self._left = -self._width / 2
        y = -H / 2 + cfg.TIMER_BAR_BOTTOM_MARGIN + cfg.TIMER_BAR_HEIGHT / 2
        self._track = visual.Rect(win, width=self._width, height=cfg.TIMER_BAR_HEIGHT, pos=(0, y),
                                  units='pix', fillColor=cfg.TIMER_BAR_TRACK_COLOR, lineColor=None)
        self._fill = visual.Rect(win, width=self._width, height=cfg.TIMER_BAR_HEIGHT, pos=(0, y),
                                 units='pix', fillColor=cfg.TIMER_BAR_COLOR, lineColor=None)

    def draw(self, elapsed: float) -> None:
        if not self.limit:
            return
        left = max(0.0, 1.0 - elapsed / self.limit)
        self._track.draw()
        if left <= 0:
            return
        width = self._width * left
        self._fill.width = width
        self._fill.pos = (self._left + width / 2, self._fill.pos[1])
        self._fill.fillColor = cfg.TIMER_BAR_WARN_COLOR if left <= cfg.TIMER_BAR_WARN_FRACTION else cfg.TIMER_BAR_COLOR
        self._fill.draw()
