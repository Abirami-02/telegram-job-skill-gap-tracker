import unittest
from types import SimpleNamespace

from app.services.report import build_report, dedupe
from app.services.scorer import calculate_score


def req(name, category, status, keywords=(), quote=""):
    return SimpleNamespace(
        name=name, category=category, status=status,
        keywords=list(keywords), jd_quote=quote or name, resume_quote=None,
    )


YEARS_LINE = "3-4 years experience in data analysis"

ITEMS = [
    req("SQL proficiency", "tool", "demonstrated", ["SQL"]),
    req("Strong SQL skills", "required", "not_mentioned", ["SQL"]),
    req("Tableau", "tool", "partial", ["Tableau"]),
    req("Dashboard design", "project", "not_mentioned"),
    req("3-4 years experience", "work", "not_mentioned", quote=YEARS_LINE),
    req("3 years in data analysis", "work", "demonstrated", quote=YEARS_LINE),
]


class ReportTest(unittest.TestCase):
    def test_duplicates_are_merged(self):
        names = [r.name for r in dedupe(ITEMS)]
        self.assertEqual(len(names), 4)
        self.assertIn("SQL proficiency", names)
        self.assertIn("3-4 years experience", names)

    def test_different_year_topics_stay_separate(self):
        items = [
            req("3 years Python", "work", "demonstrated"),
            req("3 years Java", "work", "not_mentioned"),
        ]
        self.assertEqual(len(dedupe(items)), 2)

    def test_score_and_counts_match_report(self):
        report = build_report(ITEMS)
        score = calculate_score(dedupe(ITEMS))[0]
        self.assertIn(f"Match Score: {score}/100", report)
        self.assertIn("Why (credit by category):", report)
        self.assertIn("Demonstrated: 1", report)
        self.assertIn("Partially demonstrated: 1", report)
        self.assertIn("Not mentioned: 2", report)

    def test_experience_is_separate(self):
        report = build_report(ITEMS)
        before, after = report.split("💼 EXPERIENCE GAP")
        self.assertNotIn("years", before)
        self.assertIn("3-4 years", after)

    def test_three_or_four_steps(self):
        for items in (ITEMS, [req("SQL", "tool", "demonstrated", ["SQL"])]):
            steps = build_report(items).split("NEXT STEPS\n")[1].split("\n\n")[0]
            self.assertIn(len(steps.splitlines()), (3, 4))


if __name__ == "__main__":
    unittest.main()