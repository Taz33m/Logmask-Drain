from types import SimpleNamespace

import pytest

from benchmarks.extraction import balanced_accuracy, compare
from logmask_drain.metrics import grouping_accuracy_exact


def rows(ids):
    return [SimpleNamespace(template=name, template_hash=name) for name in ids]


@pytest.mark.parametrize("before,after", [("aabb", "abab"), ("aaaa", "abab"), ("abab", "aaaa")])
def test_identical_grouping_scores_can_hide_different_clusters(before, after):
    labels = "1234"
    assert grouping_accuracy_exact(before, labels) == grouping_accuracy_exact(after, labels) == 0
    with pytest.raises(ValueError, match="changed the grouping"):
        compare(rows(before), rows(after), labels, labels)


def test_gains_regressions_and_errors_in_exact_groups():
    assert compare(rows("abcd"), rows("abef"), "axcf", "1234") == {
        "gained": 1, "lost": 1, "both_correct": 1, "both_wrong": 1,
        "wrong_in_exact_groups": 2, "changed_rows": 2,
    }
    assert compare(rows("aa"), rows("bb"), "xy", "12")["wrong_in_exact_groups"] == 0


def test_equal_weight_per_event_counts_partial_matches():
    templates = ["<VAR:IP>", "<*>", "unknown", "other"]
    assert balanced_accuracy(templates, ["<*>"] * 4, "aaab") == pytest.approx(1/3)
    with pytest.raises(ValueError):
        balanced_accuracy(templates, ["<*>"], "aaab")
