from dataclasses import asdict, dataclass

from attendance.activity import load_activity
from guide_contract import GuideError, require_name


@dataclass(frozen=True)
class RoundPair:
    prior_round_id: str
    next_round_id: str
    exit_id: str

    def as_dict(self):
        return asdict(self)


def init_pair_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS round_pairs (
            prior_round_id TEXT PRIMARY KEY REFERENCES activities(round_id),
            next_round_id TEXT NOT NULL UNIQUE REFERENCES activities(round_id),
            exit_id TEXT NOT NULL
        )
    ''')


def _pair_from_row(row):
    if row is None:
        return None
    return RoundPair(row['prior_round_id'], row['next_round_id'], row['exit_id'])


def load_prior_pair(db, round_id):
    row = db.execute('SELECT * FROM round_pairs WHERE prior_round_id = ?', (round_id,)).fetchone()
    return _pair_from_row(row)


def load_next_pair(db, round_id):
    row = db.execute('SELECT * FROM round_pairs WHERE next_round_id = ?', (round_id,)).fetchone()
    return _pair_from_row(row)


def load_pair(db):
    row = db.execute('SELECT * FROM round_pairs LIMIT 1').fetchone()
    return _pair_from_row(row)


def _round_has_visits(db, round_id):
    return db.execute('SELECT 1 FROM visits WHERE round_id = ? LIMIT 1',
                      (round_id,)).fetchone() is not None


def pair_rounds(db, prior_round_id, next_round_id, exit_id):
    """Fix one prior/next pair that shares a roster and has not yet started."""
    require_name(prior_round_id, 'prior_round_id')
    require_name(next_round_id, 'next_round_id')
    require_name(exit_id, 'exit_id')
    if prior_round_id == next_round_id:
        raise GuideError(422, 'same_round', round_id=prior_round_id)

    requested = RoundPair(prior_round_id, next_round_id, exit_id)
    existing = load_pair(db)
    if existing is not None:
        if existing == requested:
            return existing.as_dict()
        raise GuideError(409, 'pair_conflict',
                         prior_round_id=existing.prior_round_id,
                         next_round_id=existing.next_round_id, exit_id=existing.exit_id)

    prior = load_activity(db, prior_round_id)
    following = load_activity(db, next_round_id)
    for activity in (prior, following):
        if activity.closed:
            raise GuideError(409, 'activity_closed', round_id=activity.round_id)
    if prior.roster_id != following.roster_id:
        raise GuideError(422, 'roster_mismatch',
                         prior_roster_id=prior.roster_id, next_roster_id=following.roster_id)
    for activity in (prior, following):
        if _round_has_visits(db, activity.round_id):
            raise GuideError(409, 'round_started', round_id=activity.round_id)

    db.execute('INSERT INTO round_pairs VALUES (?, ?, ?)',
               (prior_round_id, next_round_id, exit_id))
    return requested.as_dict()


def is_prior_round(db, round_id):
    return load_prior_pair(db, round_id) is not None


def is_next_round(db, round_id):
    return load_next_pair(db, round_id) is not None
