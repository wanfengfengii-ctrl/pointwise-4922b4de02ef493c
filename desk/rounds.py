from dataclasses import dataclass

from attendance.activity import open_activity
from guide_contract import GuideError, require_id, require_name
from release.readback import load_release


@dataclass(frozen=True)
class GuideRound:
    round_id: str
    release_id: int


@dataclass(frozen=True)
class JourneyPosition:
    round_id: str
    visit_id: int
    release_id: int
    page_id: str


def init_round_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS guide_rounds (
            round_id TEXT PRIMARY KEY REFERENCES activities(round_id),
            release_id INTEGER NOT NULL REFERENCES releases(release_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS journeys (
            round_id TEXT NOT NULL REFERENCES guide_rounds(round_id),
            visit_id INTEGER NOT NULL,
            page_id TEXT NOT NULL,
            PRIMARY KEY (round_id, visit_id),
            FOREIGN KEY (round_id, visit_id) REFERENCES visits(round_id, visit_id)
        )
    ''')


def open_round(db, round_id, release_id, roster_id):
    require_name(round_id, 'round_id')
    require_id(release_id, 'release_id')
    require_name(roster_id, 'roster_id')
    release = load_release(db, release_id)
    activity = open_activity(db, round_id, roster_id)
    db.execute('INSERT INTO guide_rounds VALUES (?, ?)', (round_id, release_id))
    return {'round_id': activity.round_id, 'release_id': release_id, 'roster_id': activity.roster_id,
            'entry_page_id': release.entry_page_id}


def load_round(db, round_id):
    row = db.execute('SELECT release_id FROM guide_rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'round_not_found', round_id=round_id)
    return GuideRound(round_id, row['release_id'])


def read_journey_position(db, guide_round, visit_id):
    row = db.execute('SELECT page_id FROM journeys WHERE round_id = ? AND visit_id = ?',
                     (guide_round.round_id, visit_id)).fetchone()
    if row is None:
        page_id = load_release(db, guide_round.release_id).entry_page_id
    else:
        page_id = row['page_id']
    return JourneyPosition(guide_round.round_id, visit_id, guide_round.release_id, page_id)


def start_journey(db, position):
    db.execute('''
        INSERT INTO journeys (round_id, visit_id, page_id) VALUES (?, ?, ?)
        ON CONFLICT(round_id, visit_id) DO NOTHING
    ''', (position.round_id, position.visit_id, position.page_id))


def move_journey(db, position, destination_page_id):
    cursor = db.execute('''
        UPDATE journeys SET page_id = ? WHERE round_id = ? AND visit_id = ? AND page_id = ?
    ''', (destination_page_id, position.round_id, position.visit_id, position.page_id))
    if cursor.rowcount != 1:
        raise GuideError(409, 'journey_position_changed', visit_id=position.visit_id)
