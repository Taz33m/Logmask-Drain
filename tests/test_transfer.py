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
