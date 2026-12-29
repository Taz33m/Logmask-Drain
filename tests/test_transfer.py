import gc

import pytest

from benchmarks import transfer
from benchmarks.challenges import stress


def test_reservoir_excludes_before_sampling_and_keeps_file_order():
    records = [(str(i), "event", "value") for i in range(100)]
    excluded = {str(i) for i in range(25)}
    rows, eligible, fingerprint = transfer.reservoir(records, excluded, limit=15)
    assert eligible == 75
    selected = [int(row["Content"]) for row in rows]
    assert len(set(selected)) == 15
    assert min(selected) >= 25 and max(selected) >= 75
    assert selected == sorted(selected)
    assert transfer.reservoir(iter(records), excluded, limit=15) == (rows, eligible, fingerprint)
    assert transfer.reservoir(records, excluded, limit=15, seed=43)[2] != fingerprint


def test_exhausted_archive_repeats_and_missing_labels():
    rows = [("again", "A", "x")] * 4
    assert transfer.reservoir(rows, {"again"})[:2] == ([], 0)
    assert len(transfer.reservoir(rows, set())[0]) == 4
    with pytest.raises(ValueError, match="Missing label"):
        transfer.reservoir(rows + [("missing", "", "x")], set(), limit=1)


def test_transfer_fails_on_timeout_and_restores_collection(monkeypatch):
    def fail(rows):
        assert not gc.isenabled()
        raise RuntimeError("Mask timeout")

    was_enabled = gc.isenabled()
    monkeypatch.setattr(transfer, "evaluate", fail)
    with pytest.raises(RuntimeError, match="Mask timeout"):
        transfer.score([{}])
    assert gc.isenabled() == was_enabled


def test_other_events_score_excludes_the_two_largest_labels():
    rows = [dict(Content=word, EventId=word, EventTemplate=word)
            for word in ["opened"] * 8 + ["closed"] * 3 + ["unknown"]]
    for metrics in stress(rows).values():
        assert metrics["other_rows"] == metrics["other_matched"] == 1
        assert metrics["matched"] == metrics["rows"] == 12


def test_next_sample_excludes_previous_text_globally_without_order_leakage(monkeypatch):
    calls = []

    def sample(path, excluded):
        calls.append((path, excluded.copy()))
        return [{"Content": path + "-row"}], 1, "test"

    monkeypatch.setattr(transfer, "sample", sample)
    seen = {"prior"}
    assert transfer.exclude_transfer({"A": "a", "B": "b"}, seen) == {"prior", "a-row", "b-row"}
    assert seen == {"prior"}
    assert calls == [("a", {"prior"}), ("b", {"prior"})]


def test_component_comparison_separates_masks_from_engines():
    from benchmarks.challenges import compare_modes

    rows = [dict(Content=f"copy to /192.0.2.1:{port}", EventId="X",
                 EventTemplate="copy to /<*>:<*>") for port in [80, 81, 82]]
    result = compare_modes(rows)
    assert set(result) == {"anchored", "structured"}
    for method in result.values():
        for order in ("original", "reverse", "shuffle42"):
            assert method["conservative_" + order]["matched"] == 0
            assert method["components_" + order]["matched"] == 3
            assert method["components_" + order]["exact_rows"] == 3


def test_third_sample_removes_second_round_globally():
    previous = {"small", "first"}
    paths = {"A": "a", "B": "b"}

    def second(path, excluded):
        assert excluded == previous
        return [{"Content": path + "-second"}], 1, "test"

    excluded = transfer.exclude_transfer(paths, previous, second)
    records = [(x, "X", "event") for x in ["first", "b-second", "small", "a-second", "new"]]
    rows, eligible, _ = transfer.reservoir(records, excluded, seed=7411)
    assert eligible == 1
    assert [r["Content"] for r in rows] == ["new"]
    assert previous == {"small", "first"}


def test_window_scores_restart_and_include_short_tail():
    from benchmarks.challenges import window_scores

    rows = [dict(Content="reading=" + v, EventId="one", EventTemplate="reading=<*>")
            for v in ("1|2|3", "2|3|4", "3|4|5")]
    assert window_scores(rows, 2) == dict(rows=3, matched=3, exact_rows=3,
                                          batches=2, batches_with_misses=0)
    with pytest.raises(ValueError, match="positive"):
        window_scores(rows, 0)


def test_confirmation_uses_all_prior_exclusions(monkeypatch):
    from benchmarks import challenges

    def exclude(paths, earlier, select):
        return earlier | {select.__name__}

    def sample(path, excluded, *, limit, seed):
        assert excluded == {"prior", "sample", "boundary_sample", "literal_sample", "field_sample"}
        assert (limit, seed) == (10000, 92843)
        return [dict(Content="ok", EventId="one", EventTemplate="ok")], 1, path

    monkeypatch.setattr(challenges, "exclude_transfer", exclude)
    monkeypatch.setattr(challenges, "sample", sample)
    paths = {"OpenSSH": "a", "Thunderbird": "b"}
    for name, result in challenges.confirmation_checks(paths, {"prior"}).items():
        assert result["positions_sha256"] == paths[name]
        assert all(w["matched"] == 1 for w in result["windows"].values())
