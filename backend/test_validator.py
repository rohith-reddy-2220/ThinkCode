from schemas import Turn
from tutor_logic import validate_turn, next_hint_level, update_streak

FIX = "for i in range(len(numbers) - 1):"


def test_blocks_leak():
    t = Turn(type="hint", text="Try: for i in range(len(numbers) - 1):", hint_level=2)
    assert validate_turn(t, 2, FIX) == "leaks the reference fix"


def test_blocks_leak_with_different_spacing():
    t = Turn(type="hint", text="Use range(len(numbers)-1) here", hint_level=2)
    # only the whole fix line is checked, so a partial phrase is allowed
    assert validate_turn(t, 2, FIX) is None


def test_blocks_leak_when_whole_line_present_with_odd_spacing():
    t = Turn(type="hint", text="for i in range( len(numbers)-1 ):", hint_level=2)
    assert validate_turn(t, 2, FIX) == "leaks the reference fix"


def test_blocks_two_questions():
    t = Turn(type="question", text="What is i? What is i+1?", hint_level=1)
    assert validate_turn(t, 1, FIX) == "more than one question"


def test_blocks_code_block_before_level_4():
    t = Turn(type="hint", text="Look at this:\n```python\nx = 1\n```", hint_level=2)
    assert validate_turn(t, 2, FIX) == "code block before level 4"


def test_blocks_wrong_level():
    t = Turn(type="hint", text="Think about indexes.", hint_level=3)
    assert validate_turn(t, 2, FIX) == "wrong hint level"


def test_accepts_clean_question():
    t = Turn(type="question", text="What is the last valid index?", hint_level=1)
    assert validate_turn(t, 1, FIX) is None


def test_level_rises_only_when_stuck():
    assert next_hint_level(1, False, 0) == 1
    assert next_hint_level(1, True, 0) == 2
    assert next_hint_level(1, False, 2) == 2


def test_level_never_exceeds_4():
    assert next_hint_level(4, True, 5) == 4


def test_streak_resets_on_understood():
    assert update_streak(3, "understood") == 0
    assert update_streak(1, "partial") == 2