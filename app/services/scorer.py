WEIGHTS = {"required": 40, "project": 20, "tool": 15, "work": 15, "preferred": 10}
CREDIT = {"demonstrated": 1.0, "partial": 0.5, "not_mentioned": 0.0}


def calculate_score(requirements):
    total, used, breakdown = 0.0, 0, {}
    for category, weight in WEIGHTS.items():
        items = [r for r in requirements if r.category == category]
        if not items:
            continue
        earned = sum(CREDIT[r.status] for r in items)
        total += weight * earned / len(items)
        used += weight
        breakdown[category] = (earned, len(items))
    if not used:
        raise ValueError("Nothing to score")
    return round(100 * total / used), breakdown