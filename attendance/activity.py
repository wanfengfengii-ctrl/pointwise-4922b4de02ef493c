from dataclasses import dataclass

from attendance.roster import load_roster
from guide_contract import GuideError


@dataclass(frozen=True)
class Activity:
    round_id: str
    roster_id: str
    closed: bool


def init_activity_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS activities (
            round_id TEXT PRIMARY KEY,
            roster_id TEXT NOT NULL REFERENCES rosters(roster_id),
            closed INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0, 1))
        )
    ''')


def open_activity(db, round_id, roster_id):
    result = db.execute('''
        INSERT INTO activities (round_id, roster_id) VALUES (?, ?)
        ON CONFLICT(round_id) DO NOTHING
    ''', (round_id, load_roster(db, roster_id).roster_id))
    if result.rowcount != 1:
        raise GuideError(409, 'round_exists', round_id=round_id)
    return Activity(round_id, roster_id, False)


def load_activity(db, round_id):
    row = db.execute('SELECT roster_id, closed FROM activities WHERE round_id = ?',
                     (round_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'round_not_found', round_id=round_id)
    return Activity(round_id, row['roster_id'], bool(row['closed']))


def finish_activity(db, round_id):
    result = db.execute('UPDATE activities SET closed = 1 WHERE round_id = ? AND closed = 0',
                        (round_id,))
    if result.rowcount != 1:
        raise GuideError(409, 'activity_closed', round_id=round_id)
