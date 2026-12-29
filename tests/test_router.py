import unittest

from app.services.router import classify


class RouterTest(unittest.TestCase):
    def test_link_inside_text(self):
        self.assertEqual(classify("See https://a.com/job.")[1], "https://a.com/job")

    def test_long_tracking_link_is_still_a_link(self):
        url = "https://a.com/jobs/view/1/?trackingId=" + "x" * 600
        self.assertEqual(classify(url), ("link", url))

    def test_long_description_with_a_link_is_a_job(self):
        job = "Requirements and skills: SQL. " * 20 + "https://a.com"
        self.assertEqual(classify(job)[0], "job")

    def test_job_and_question(self):
        job = "Requirements and skills: SQL. " * 20
        self.assertEqual(classify(job)[0], "job")
        self.assertEqual(classify("What skills do I need?")[0], "question")


if __name__ == "__main__":
    unittest.main()