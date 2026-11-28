from dataclasses import dataclass

from guide_contract import GuideError, require_fields, require_list, require_name


@dataclass(frozen=True)
class RosterEntry:
    entry_id: str
    name: str


@dataclass(frozen=True)
class Roster:
    roster_id: str
    entries: tuple[RosterEntry, ...]


def init_roster_tables(db):
    db.execute('CREATE TABLE IF NOT EXISTS rosters (roster_id TEXT PRIMARY KEY)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS roster_entries (
            roster_id TEXT NOT NULL REFERENCES rosters(roster_id),
            entry_id TEXT NOT NULL,
            name TEXT NOT NULL,
            PRIMARY KEY (roster_id, entry_id)
        )
    ''')


def register_roster(db, value):
    require_fields(value, ('roster_id', 'entries'), 'rosters[]')
    roster_id = require_name(value['roster_id'], 'roster_id')
    entries = {}
    for item in require_list(value['entries'], 'entries'):
        require_fields(item, ('entry_id', 'name'), 'entries[]')
        entry_id = require_name(item['entry_id'], 'entry_id')
        name = require_name(item['name'], 'name')
        if entry_id in entries:
            raise GuideError(422, 'duplicate_roster_entry', roster_id=roster_id, entry_id=entry_id)
        entries[entry_id] = name

    created = db.execute('INSERT INTO rosters (roster_id) VALUES (?) ON CONFLICT DO NOTHING',
                         (roster_id,))
    if created.rowcount:
        db.executemany('INSERT INTO roster_entries VALUES (?, ?, ?)',
                       ((roster_id, entry_id, name) for entry_id, name in entries.items()))
    return load_roster(db, roster_id)


def load_roster(db, roster_id):
    row = db.execute('SELECT 1 FROM rosters WHERE roster_id = ?', (roster_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'roster_not_found', roster_id=roster_id)
    rows = db.execute('''
        SELECT entry_id, name FROM roster_entries WHERE roster_id = ? ORDER BY entry_id
    ''', (roster_id,))
    return Roster(roster_id, tuple(RosterEntry(*row) for row in rows))
