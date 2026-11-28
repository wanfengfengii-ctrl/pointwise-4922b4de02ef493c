from attendance.activity import load_activity
from attendance.roster import load_roster
from attendance.status import find_visit_for_entry, load_visit
from desk.pairing import load_next_pair
from guide_contract import GuideError, require_name


# Columns added for the exit hand-off.  They stay NULL for ordinary visits.
_HANDOFF_COLUMNS = (
    ('exit_id', 'TEXT'),
    ('exit_request_id', 'TEXT'),
    ('exit_ticket_digest', 'TEXT'),
)


def init_visit_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS visits (
            visit_id INTEGER PRIMARY KEY,
            round_id TEXT NOT NULL REFERENCES activities(round_id),
            entry_id TEXT NOT NULL,
            departure_release_id INTEGER REFERENCES releases(release_id),
            departure_page_id TEXT,
            exit_id TEXT,
            exit_request_id TEXT,
            exit_ticket_digest TEXT,
            UNIQUE (round_id, entry_id),
            UNIQUE (round_id, visit_id),
            CHECK ((departure_release_id IS NULL) = (departure_page_id IS NULL))
        )
    ''')
    existing = {row['name'] for row in db.execute('PRAGMA table_info(visits)')}
    for name, kind in _HANDOFF_COLUMNS:
        if name not in existing:
            db.execute(f'ALTER TABLE visits ADD COLUMN {name} {kind}')


def ensure_visit(db, round_id, entry_id):
    """Return the round's visit for ``entry_id``, creating the first one."""
    activity = load_activity(db, round_id)
    roster = load_roster(db, activity.roster_id)
    if not any(entry.entry_id == entry_id for entry in roster.entries):
        raise GuideError(404, 'roster_entry_not_found', roster_id=roster.roster_id, entry_id=entry_id)
    visit = find_visit_for_entry(db, round_id, entry_id)
    if visit is not None:
        return visit
    if activity.closed:
        raise GuideError(409, 'activity_closed', round_id=round_id)
    cursor = db.execute('INSERT INTO visits (round_id, entry_id) VALUES (?, ?)',
                        (round_id, entry_id))
    return load_visit(db, round_id, cursor.lastrowid)


def arrive(db, round_id, entry_id):
    require_name(round_id, 'round_id')
    require_name(entry_id, 'entry_id')
    activity = load_activity(db, round_id)
    if activity.closed:
        raise GuideError(409, 'activity_closed', round_id=round_id)
    if load_next_pair(db, round_id) is not None:
        existing = find_visit_for_entry(db, round_id, entry_id)
        if existing is not None:
            return existing.as_dict()
        roster = load_roster(db, activity.roster_id)
        if not any(entry.entry_id == entry_id for entry in roster.entries):
            raise GuideError(404, 'roster_entry_not_found', roster_id=roster.roster_id,
                             entry_id=entry_id)
        raise GuideError(409, 'exit_proof_required', round_id=round_id, entry_id=entry_id)
    return ensure_visit(db, round_id, entry_id).as_dict()
