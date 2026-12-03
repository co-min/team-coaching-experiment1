"""
view.py
-------
Draws the four-point confidence scale with PsychoPy. Holds no experiment state:
run.py tells it what is highlighted (draw).

Two placements, same buttons:

    estimate (centred, question above, nothing else on screen)

          How confident are you in your estimates overall?
          [ 1 ]        [ 2 ]        [ 3 ]        [ 4 ]
        Not at all   Slightly    Moderately      Very
              Choose with 1–4   ·   [Space] Confirm

    ranking (question=None: the ranking screen's prompt line carries the question;
             the scale sits in the right column, the confirmed ranking stays on the left)

                     How confident are you in your ranking?
        Your ranking
     #1 [ card ]          [1] [2] [3] [4]
     ...                  labels
              Choose with 1–4   ·   [Space] Confirm
"""

from typing import Optional, Sequence

from psychopy import visual

from config import confidence as C
from config import settings as S
from config.strings import t
from task.ranking.view import key_names


class ConfidenceView:
    """All stimuli of the confidence scale, created once (creating them every frame is slow).

    win      : PsychoPy window
    question : drawn above the buttons; None when another view draws it (ranking)
    center   : (x, y) of the button row, pix
    scale    : 1.0 = full width (estimate); smaller to fit a column (ranking)
    """

    def __init__(self, win, question: Optional[str] = None, center=(0, 0), scale: float = 1.0,
                 levels: Sequence[str] = C.CONFIDENCE_LEVELS, key_map=C.CONFIDENCE_KEYS):
        W, H = (int(v) for v in win.size)
        self.levels = tuple(levels)
        keys = key_names(key_map)              # e.g. {'1': '1', 'confirm': 'Space', ...}
        text_height = max(int(H * 0.030), 16)
        label_height = max(int(text_height * (0.75 + 0.25 * scale)), 14)
        center_x, center_y = center

        spacing = W * 0.15 * scale
        button_w, button_h = int(W * 0.12 * scale), int(H * 0.085)
        ring_offset = 2 * C.CONFIRM_RING_GAP + C.OUTLINE_WIDTH

        self.question = None
        if question:
            self.question = visual.TextStim(win, text=question, font=S.FONT, height=int(text_height * 1.15),
                                            color='white', pos=(0, center_y + H * 0.16), wrapWidth=W * 0.75,
                                            alignText='center', units='pix', bold=True)

        # ── buttons 1 … 4 (left → right): number on the button, label below ──
        first_x = center_x - spacing * (len(self.levels) - 1) / 2
        self.buttons = {}
        self.confirm_rings = {}
        self.numbers = {}
        self.labels = {}
        for index, level in enumerate(self.levels):
            x = first_x + index * spacing
            self.buttons[level] = visual.Rect(win, width=button_w, height=button_h, pos=(x, center_y), units='pix',
                                              fillColor=C.BUTTON_COLOR, lineColor=C.OUTLINE_COLOR, lineWidth=0)
            self.confirm_rings[level] = visual.Rect(win, width=button_w + ring_offset, height=button_h + ring_offset,
                                                    pos=(x, center_y), units='pix', fillColor=None,
                                                    lineColor=C.OUTLINE_COLOR, lineWidth=C.CONFIRM_RING_WIDTH)
            self.numbers[level] = visual.TextStim(win, text=keys[level], font=S.FONT, height=int(button_h * 0.5),
                                                  color=C.NUMBER_COLOR, pos=(x, center_y), units='pix', bold=True)
            self.labels[level] = visual.TextStim(win, text=t(f"confidence_level_{level}"), font=S.FONT,
                                                 height=label_height, color=C.LABEL_COLOR,
                                                 pos=(x, center_y - button_h * 0.5 - label_height * 0.6),
                                                 wrapWidth=spacing * 0.95, alignText='center', anchorVert='top',
                                                 units='pix')

        # ── bottom: how to answer, and the confirm key (dim until a point is highlighted) ──
        hint_y = -H * 0.5 + H * 0.055
        hint_height = int(text_height * 0.85)
        self.choose_hint = visual.TextStim(
            win, text=t("confidence_hint_choose", first=keys[self.levels[0]], last=keys[self.levels[-1]]),
            font=S.FONT, height=hint_height, color=C.DIM_TEXT_COLOR, pos=(-W * 0.12, hint_y), units='pix')
        self.confirm_hint = visual.TextStim(win, text=t("confidence_hint_confirm", confirm=keys['confirm']),
                                            font=S.FONT, height=hint_height, color=C.DIM_TEXT_COLOR,
                                            pos=(W * 0.12, hint_y), units='pix', bold=True)

    def draw(self, selected: Optional[str], confirmed: bool = False) -> None:
        """Draw the scale.

        selected  : highlighted point '1' … '4', or None
        confirmed : True right after the confirm key. The chosen button gets a second white ring.
        """
        if self.question:
            self.question.draw()
        for level in self.levels:
            button = self.buttons[level]
            if level == selected:
                button.lineWidth = C.OUTLINE_WIDTH
            else:
                button.lineWidth = 0
            if level == selected and confirmed:
                self.confirm_rings[level].draw()
            button.draw()
            self.numbers[level].draw()
            self.labels[level].draw()

        if not confirmed:
            self.choose_hint.draw()
            if selected is None:
                self.confirm_hint.color = C.DIM_TEXT_COLOR
            else:
                self.confirm_hint.color = 'white'
            self.confirm_hint.draw()
