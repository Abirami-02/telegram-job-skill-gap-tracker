import re

URL = re.compile(r"https?://\S+")
EMAIL = re.compile(r"\S+@\S+\.\w+")
HINTS = ("responsibilities", "requirements", "qualifications",
         "experience", "skills", "about the role", "job description")


def classify(text: str) -> tuple[str, str]:
    text = text.strip()
    lower = text.lower()
    link = URL.search(text)
    # Job-site links can be very long, so only count the text around the link.
    if link and len(text) - len(link.group()) < 300:
        return "link", link.group().rstrip(".,)")
    if EMAIL.search(text) and "education" in lower and "projects" in lower:
        return "resume", text
    hits = sum(hint in lower for hint in HINTS)
    if len(text) >= 400 and hits >= 2 and not text.endswith("?"):
        return "job", text
    return "question", text