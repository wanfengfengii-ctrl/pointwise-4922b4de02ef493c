from dataclasses import dataclass


@dataclass(frozen=True)
class Submission:
    submission_seq: int
    round_id: str
    visit_id: int
    ticket_id: int
    release_id: int
    from_page_id: str
    action_code: str
    to_page_id: str


def init_journal_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS submissions (
            submission_seq INTEGER PRIMARY KEY AUTOINCREMENT,
            round_id TEXT NOT NULL,
            visit_id INTEGER NOT NULL,
            ticket_id INTEGER NOT NULL UNIQUE REFERENCES operation_tickets(ticket_id),
            release_id INTEGER NOT NULL REFERENCES releases(release_id),
            from_page_id TEXT NOT NULL,
            action_code TEXT NOT NULL,
            to_page_id TEXT NOT NULL,
            FOREIGN KEY (round_id, visit_id) REFERENCES visits(round_id, visit_id)
        )
    ''')
    db.execute('''
        CREATE INDEX IF NOT EXISTS submissions_by_round ON submissions (round_id, submission_seq)
    ''')


def append_submission(db, ticket, action_code, to_page_id):
    fields = (ticket.round_id, ticket.visit_id, ticket.ticket_id, ticket.release_id,
              ticket.page_id, action_code, to_page_id)
    cursor = db.execute('''
        INSERT INTO submissions (round_id, visit_id, ticket_id, release_id, from_page_id,
                                 action_code, to_page_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', fields)
    return Submission(cursor.lastrowid, *fields)


def list_round_submissions(db, round_id):
    rows = db.execute('SELECT * FROM submissions WHERE round_id = ? ORDER BY submission_seq',
                      (round_id,))
    return tuple(Submission(**dict(row)) for row in rows)
