"""Shared display rule for live rankings and bounded P4 archives."""
def prefix_size(history_count):
    if history_count <= 20:
        return 10
    return 6 if history_count <= 50 else 7


def compose(fixed, learned, history_count):
    front = tuple(learned[:prefix_size(history_count)])
    selected = set(front)
    return (front + tuple(mid for mid in fixed if mid not in selected))[:10]
