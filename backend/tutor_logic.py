from typing import Optional

from schemas import Turn


def next_hint_level(current: int, asked_help: bool, wrong_streak: int) -> int:
    """Hint strength rises only when the learner asks for help or keeps getting it wrong."""
    if asked_help or wrong_streak >= 2:
        return min(current + 1, 4)
    return current


def update_streak(streak: int, evaluation: str) -> int:
    """Count consecutive replies that did not show understanding."""
    return 0 if evaluation == "understood" else streak + 1


def _normalize(line: str) -> str:
    """Lowercase and remove all spaces so formatting differences don't hide a leak."""
    return "".join(line.lower().split())


def validate_turn(turn: Turn, expected_level: int, reference_fix: str) -> Optional[str]:
    """Return None if the tutor message is acceptable, otherwise the reason it was rejected."""
    text = turn.text

    if turn.hint_level != expected_level:
        return "wrong hint level"

    if expected_level < 4 and "```" in text:
        return "code block before level 4"

    if text.count("?") > 1:
        return "more than one question"

    normalized_text = _normalize(text)
    for line in reference_fix.splitlines():
        cleaned = _normalize(line)
        if len(cleaned) > 14 and cleaned in normalized_text:
            return "leaks the reference fix"

    return None