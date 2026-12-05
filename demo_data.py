"""
demo_data.py - demo people for the back office and the screenshots (fictional, e-mails end in .example).

Used only when CALCWISE_DEMO is not "0" and no ADMIN_EMAIL / ADMIN_PASSWORD is set. Online, set
CALCWISE_DEMO=0 and give ADMIN_EMAIL / ADMIN_PASSWORD as Fly secrets.
"""

DEMO_STAFF = [  # e-mail, name, role, password, job title (version 1.3) - no phone numbers in demo data
    ("admin@calcwise.example", "Amani Uwase", "admin", "admin2026", "Head of the website"),
    ("editor@calcwise.example", "Pierre Kamanzi", "editor", "editor2026", "Content and translations"),
]
DEMO_USER = ("demo@calcwise.example", "Grace Mutoni", "demo2026")
DEMO_MESSAGES = [
    {"name": "Eric Nshuti", "email": "eric.nshuti@mail.example", "topic": "Idea",
     "body": "Could you add a calculator for school fees paid every term? It would help many parents."},
    {"name": "Olga Smirnova", "email": "olga.s@mail.example", "topic": "Question",
     "body": "Does the Russian tax calculator use the 2025 progressive scale with five rates?"},
]


def seed(store, acc):
    with store.connect() as c:
        if c.execute("SELECT COUNT(*) FROM staff").fetchone()[0]:
            return False
    from werkzeug.security import generate_password_hash
    from store import now
    with store.connect() as c:
        for email, name, role, pw, title in DEMO_STAFF:
            c.execute("INSERT INTO staff (email, name, role, password_hash, created_at, job_title) VALUES (?, ?, ?, ?, ?, ?)",
                      (email, name, role, generate_password_hash(pw), now(), title))
        if not c.execute("SELECT 1 FROM users WHERE email = ?", (DEMO_USER[0],)).fetchone():
            c.execute("INSERT INTO users (email, name, password_hash, created_at) VALUES (?, ?, ?, ?)",
                      (DEMO_USER[0], DEMO_USER[1], generate_password_hash(DEMO_USER[2]), now()))
    for m in DEMO_MESSAGES:
        store.add_message(m)
    return True
