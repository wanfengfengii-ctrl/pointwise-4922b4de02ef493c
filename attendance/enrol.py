from attendance.activity import load_activity
from attendance.roster import load_roster
from attendance.status import find_visit_for_entry, load_visit
from guide_contract import GuideError, require_name


def init_visit_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS visits (
            visit_id INTEGER PRIMARY KEY,
            round_id TEXT NOT NULL REFERENCES activities(round_id),
            entry_id TEXT NOT NULL,
            departure_release_id INTEGER REFERENCES releases(release_id),
            departure_page_id TEXT,
            UNIQUE (round_id, entry_id),
            UNIQUE (round_id, visit_id),
            CHECK ((departure_release_id IS NULL) = (departure_page_id IS NULL))
        )
    ''')


def arrive(db, round_id, entry_id):
    require_name(round_id, 'round_id')
    require_name(entry_id, 'entry_id')
    activity = load_activity(db, round_id)
    if activity.closed:
        raise GuideError(409, 'activity_closed', round_id=round_id)
    roster = load_roster(db, activity.roster_id)
    if not any(entry.entry_id == entry_id for entry in roster.entries):
        raise GuideError(404, 'roster_entry_not_found', roster_id=roster.roster_id, entry_id=entry_id)
    visit = find_visit_for_entry(db, round_id, entry_id)
    if visit is not None:
        return visit.as_dict()
    cursor = db.execute('INSERT INTO visits (round_id, entry_id) VALUES (?, ?)',
                        (round_id, entry_id))
    return load_visit(db, round_id, cursor.lastrowid).as_dict()
