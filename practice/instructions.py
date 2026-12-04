"""
Practice-only participant text (Korean / English): the block intro and the completion screen.

The intro sentences are the experiment's own (config/strings.py inst_phase1 / inst_phase2),
with a practice label and a note that the practice animals are unrelated to the main task.
Every other screen (estimate, confidence, ranking, feedback) uses the experiment's text.
Language is picked from config.settings.MODE_ENG at call time.
"""

from config import settings
from config.strings import t

_UNRELATED_NOTE = {
    "ko": "연습에 나오는 동물들의 개인 실력과 팀워크는\n본 실험에 나오는 동물들과 관계가 없어요.",
    "en": "The characters' individual skills and teamwork in this practice\nare unrelated to those in the main task.",
}

_STRINGS = {
    "practice_intro_phase_1": {
        "ko": "[연습 라운드 {number}]\n\n"
              "이번 라운드에서는 각 동물의 개인 실력이 보여요.\n"
              "팀워크는 숨겨져 있어요.\n"
              "이번 라운드의 총점을 최대한 높여 보세요.{forced_note}\n\n"
              + _UNRELATED_NOTE["ko"] + "\n\n"
              "[Space] 키를 눌러 시작",
        "en": "[Practice block {number}]\n\n"
              "In this block, you can see each character's individual skill.\n"
              "Teamwork is hidden.\n"
              "Your goal is to maximize your total score in this block.{forced_note}\n\n"
              + _UNRELATED_NOTE["en"] + "\n\n"
              "Press [Space] to start",
    },
    "practice_intro_phase_2": {
        "ko": "[연습 라운드 {number}]\n\n"
              "이번 라운드에서는 동물 사이의 팀워크가 보여요.\n"
              "개인 실력은 숨겨져 있어요.\n"
              "이번 라운드의 총점을 최대한 높여 보세요.{forced_note}\n\n"
              + _UNRELATED_NOTE["ko"] + "\n\n"
              "[Space] 키를 눌러 시작",
        "en": "[Practice block {number}]\n\n"
              "In this block, you can see the teamwork between characters.\n"
              "Individual skill is hidden.\n"
              "Your goal is to maximize your total score in this block.{forced_note}\n\n"
              + _UNRELATED_NOTE["en"] + "\n\n"
              "Press [Space] to start",
    },
    "practice_done": {
        "ko": "[연습 라운드 {number}]\n\n연습이 끝났어요.\n\n실험자에게 알려 주세요.",
        "en": "[Practice block {number}]\n\nThis practice block is complete.\n\nPlease let the experimenter know.",
    },
}


def _lang() -> str:
    return "en" if settings.MODE_ENG else "ko"


def practice_intro(phase: str, number: int) -> str:
    """Intro of practice block `number` (0 / 1, shown as 1 / 2); the forced-first note follows FIRST_CHOICE_MODE, as in the experiment."""
    forced_note = t("inst_forced_note") if settings.FIRST_CHOICE_MODE == 'forced' else ""
    return _STRINGS[f"practice_intro_{phase}"][_lang()].format(number=number + 1, forced_note=forced_note)


def practice_done(number: int) -> str:
    return _STRINGS["practice_done"][_lang()].format(number=number + 1)
