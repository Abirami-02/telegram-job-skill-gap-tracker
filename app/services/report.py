import hashlib
import json
import re

from app.services.analyzer import SYSTEM_PROMPT
from app.services.scorer import CREDIT, WEIGHTS, calculate_score

VERSION = 6  # increase this if you change verify() or the report

FILLER = set(
    "a an and or the of in with to for strong good basic proficiency proficient "
    "experience knowledge skill skills ability using hands on".split()
)
YEAR_WORDS = set(
    "years year yrs yr work working professional relevant total "
    "minimum at least plus".split()
)
GROUPS = (
    ("tool", "Tools"),
    ("required", "Core skills"),
    ("project", "Job duties"),
    ("preferred", "Nice to have"),
)
NOTE = (
    "Not mentioned does not mean you lack the skill. It means your resume "
    "does not currently provide evidence for it."
)


def cache_key(model: str, resume: str, job: str) -> str:
    data = json.dumps([VERSION, model, SYSTEM_PROMPT, WEIGHTS, resume, job])
    return hashlib.sha256(data.encode()).hexdigest()


def _asks_years(item) -> bool:
    text = f"{item.name} {item.jd_quote}".lower()
    return item.category == "work" and bool(re.search(r"\d.*\b(years?|yrs?)\b", text))


def _topic(item) -> set[str]:
    words = set(re.findall(r"[\w+#]+", item.name.lower()))
    words -= FILLER | YEAR_WORDS
    return {w for w in words if not re.fullmatch(r"\d+\+?", w)}


def _same_years(a, b) -> bool:
    numbers = [set(re.findall(r"\d+", f"{x.name} {x.jd_quote}")) for x in (a, b)]
    if not numbers[0] & numbers[1]:
        return False
    first, second = _topic(a), _topic(b)
    if first == second:
        return True
    q1, q2 = a.jd_quote.lower(), b.jd_quote.lower()
    return (not first or not second) and (q1 in q2 or q2 in q1)


def _same(a, b) -> bool:
    if _asks_years(a) and _asks_years(b):
        return _same_years(a, b)
    if (a.category == "work") != (b.category == "work"):
        return False
    words = [set(re.findall(r"[\w+#]+", x.name.lower())) - FILLER for x in (a, b)]
    if words[0] and words[0] == words[1]:
        return True
    skills = ("tool", "required", "preferred")
    keys = [{k.lower() for k in x.keywords} for x in (a, b)]
    return (
        a.category in skills
        and b.category in skills
        and bool(keys[0])
        and keys[0] == keys[1]
    )


def dedupe(items) -> list:
    unique = []
    for item in items:
        for i, kept in enumerate(unique):
            if _same(item, kept):
                # conflicting years: keep the cautious one; skills: keep the proven one
                pick = min if _asks_years(item) else max
                unique[i] = pick(kept, item, key=lambda r: CREDIT[r.status])
                break
        else:
            unique.append(item)
    return unique


def _next_steps(items) -> list[str]:
    skills = [r for r in items if r.category != "work"]
    partial = [r for r in skills if r.status == "partial"]
    missing = sorted(
        (r for r in skills if r.status == "not_mentioned"),
        key=lambda r: -WEIGHTS[r.category],
    )
    proven = [r.name for r in skills if r.status == "demonstrated"]

    steps = []
    if partial:
        steps.append(f"Add a concrete example showing how you used: {partial[0].name}.")
    tool = next((r for r in missing if r.category != "project"), None)
    if tool:
        steps.append(
            f"{tool.name}: if you've used it, say where. "
            "If not, practise it in a small project."
        )
    duty = next((r for r in missing if r.category == "project"), None)
    if duty:
        steps.append(f"If a project of yours involved this, describe it: {duty.name}.")
    if any(r.category == "work" and r.status != "demonstrated" for r in items):
        steps.append("Highlight real internships and projects. Don't claim extra years.")
    if proven:
        steps.append(f"Put your proven strengths near the top: {', '.join(proven[:3])}.")
    steps.append("Reword your resume summary for this role, using only true facts.")
    steps.append("Add measurable results to your projects, only where you have them.")
    return steps[:4]


def build_report(items) -> str:
    items = dedupe(items)
    score, breakdown = calculate_score(items)
    why = ", ".join(f"{c} {e:g}/{n}" for c, (e, n) in breakdown.items())

    def count(status):
        return sum(r.status == status for r in items)

    lines = [
        "📊 JOB MATCH REPORT",
        "",
        f"🎯 Match Score: {score}/100",
        f"Why (credit by category): {why}",
        "",
        "📌 MATCH SUMMARY",
        f"• ✅ Demonstrated: {count('demonstrated')}",
        f"• 🟡 Partially demonstrated: {count('partial')}",
        f"• ❌ Not mentioned: {count('not_mentioned')}",
    ]
    for status, title in (
        ("demonstrated", "✅ YOUR STRENGTHS"),
        ("partial", "🟡 PARTIAL MATCH"),
    ):
        names = [
            f"• {r.name}" for r in items
            if r.status == status and r.category != "work"
        ]
        lines += ["", title, *(names or ["• None found"])]

    lines += ["", "❌ SKILLS & QUALIFICATIONS TO IMPROVE"]
    gaps = False
    for category, label in GROUPS:
        names = [
            f"• {r.name}" for r in items
            if r.category == category and r.status == "not_mentioned"
        ]
        if names:
            gaps = True
            lines += [f"{label}:", *names]
    if not gaps:
        lines.append("• No gaps found")

    lines += ["", "💼 EXPERIENCE GAP"]
    marks = {
        "demonstrated": "✅ Shown in your resume",
        "partial": "🟡 Partly shown",
        "not_mentioned": "❌ Not shown in your resume",
    }
    work = [r for r in items if r.category == "work"]
    for r in work:
        lines += [f"• Job asks: {r.name}", f"  {marks[r.status]}"]
    if not work:
        lines.append("• No experience requirement was identified")

    lines += ["", "💡 RECOMMENDED NEXT STEPS"]
    lines += [f"{n}. {step}" for n, step in enumerate(_next_steps(items), 1)]
    lines += ["", "📝 IMPORTANT NOTE", NOTE]
    return "\n".join(lines)