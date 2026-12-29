"""Compare renderings and independently verify exact cluster membership."""
from collections import Counter

from logmask_drain.metrics import normalize_generic_template


def compare(before, after, truth, labels):
    """Use a bijection, not equal GA scores, to catch even offsetting regroupings."""
    if not len(before) == len(after) == len(truth) == len(labels):
        raise ValueError("Mismatched extraction result lengths")
    forward, reverse = {}, {}
    events = Counter(labels)
    members = Counter(row.template_hash for row in before)
    cells = Counter((row.template_hash, label) for row, label in zip(before, labels))
    totals = dict(gained=0, lost=0, both_correct=0, both_wrong=0,
                  wrong_in_exact_groups=0, changed_rows=0)
    for old, new, target, label in zip(before, after, truth, labels):
        a, b = old.template_hash, new.template_hash
        if forward.setdefault(a, b) != b or reverse.setdefault(b, a) != a:
            raise ValueError("Extraction changed the grouping")
        target = normalize_generic_template(target)
        was = normalize_generic_template(old.template) == target
        now = normalize_generic_template(new.template) == target
        if was == now:
            totals["both_correct" if now else "both_wrong"] += 1
        else:
            totals["gained" if now else "lost"] += 1
        if not now and members[a] == cells[a, label] == events[label]:
            totals["wrong_in_exact_groups"] += 1
        totals["changed_rows"] += a != b
    return totals


def balanced_accuracy(predicted, truth, keys):
    """Give each distinct key (event ID or message text) the same total weight."""
    sizes = Counter(keys)
    matches = Counter()
    for template, target, key in zip(predicted, truth, keys, strict=True):
        if normalize_generic_template(template) == normalize_generic_template(target):
            matches[key] += 1
    if not sizes:
        return 0.0
    return sum(matches[key] / count for key, count in sizes.items()) / len(sizes)
