"""Обчислення SUS."""

import pytest

from eval.sus import sus_score


@pytest.mark.parametrize(
    ("answers", "score"),
    [([5, 1] * 5, 100), ([1, 5] * 5, 0), ([3] * 10, 50), ([4, 2] * 5, 75)],
)
def test_sus_score(answers, score):
    assert sus_score(answers) == score


@pytest.mark.parametrize("answers", [[3] * 9, [0] + [3] * 9, [6] + [3] * 9])
def test_wrong_answers_are_rejected(answers):
    with pytest.raises(ValueError):
        sus_score(answers)
