from dataclasses import asdict, dataclass

from attendance.status import load_visit
from desk.rounds import load_round, read_journey_position, start_journey
from guide_contract import GuideError, require_id, require_name
from release.readback import load_release, lookup_frozen_page


@dataclass(frozen=True)
class OperationTicket:
    ticket_id: int
    round_id: str
    visit_id: int
    release_id: int
    page_id: str
    consumed: bool


def init_ticket_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS operation_tickets (
            ticket_id INTEGER PRIMARY KEY,
            round_id TEXT NOT NULL,
            visit_id INTEGER NOT NULL,
            release_id INTEGER NOT NULL REFERENCES releases(release_id),
            page_id TEXT NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1)),
            FOREIGN KEY (round_id, visit_id) REFERENCES journeys(round_id, visit_id)
        )
    ''')
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS one_pending_ticket
        ON operation_tickets (round_id, visit_id) WHERE consumed = 0
    ''')


def _ticket_from_row(row):
    return OperationTicket(row['ticket_id'], row['round_id'], row['visit_id'], row['release_id'],
                           row['page_id'], bool(row['consumed']))


def load_ticket(db, ticket_id):
    row = db.execute('SELECT * FROM operation_tickets WHERE ticket_id = ?', (ticket_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'ticket_not_found', ticket_id=ticket_id)
    return _ticket_from_row(row)


def find_pending_ticket(db, round_id, visit_id):
    row = db.execute('''
        SELECT * FROM operation_tickets WHERE round_id = ? AND visit_id = ? AND consumed = 0
    ''', (round_id, visit_id)).fetchone()
    return None if row is None else _ticket_from_row(row)


def consume_ticket(db, ticket_id):
    result = db.execute('UPDATE operation_tickets SET consumed = 1 WHERE ticket_id = ? AND consumed = 0',
                        (ticket_id,))
    if result.rowcount != 1:
        raise GuideError(409, 'ticket_consumed', ticket_id=ticket_id)


def fetch_page(db, round_id, visit_id):
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    guide_round = load_round(db, round_id)
    visit = load_visit(db, round_id, visit_id)
    if visit.departed:
        raise GuideError(409, 'visit_departed', visit_id=visit_id)
    position = read_journey_position(db, guide_round, visit_id)
    page = lookup_frozen_page(load_release(db, position.release_id), position.page_id)
    ticket = None
    if not page.finished:
        ticket = find_pending_ticket(db, round_id, visit_id)
        if ticket is None:
            start_journey(db, position)
            cursor = db.execute('''
                INSERT INTO operation_tickets (round_id, visit_id, release_id, page_id)
                VALUES (?, ?, ?, ?)
            ''', (round_id, visit_id, position.release_id, position.page_id))
            ticket = load_ticket(db, cursor.lastrowid)
    return {'round_id': round_id, 'visit_id': visit_id, 'release_id': position.release_id,
            'page': page.as_dict(), 'ticket': None if ticket is None else asdict(ticket)}
