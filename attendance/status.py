from dataclasses import dataclass

from guide_contract import GuideError


@dataclass(frozen=True)
class VisitStatus:
    visit_id: int
    round_id: str
    entry_id: str
    departure_release_id: int | None
    departure_page_id: str | None
    exit_id: str | None = None
    exit_request_id: str | None = None
    exit_ticket_digest: str | None = None

    @property
    def departed(self):
        return self.departure_page_id is not None

    def as_dict(self):
        departure = None
        if self.departed:
            departure = {'release_id': self.departure_release_id, 'page_id': self.departure_page_id}
            if self.exit_id is not None:
                departure['exit_id'] = self.exit_id
            if self.exit_request_id is not None:
                departure['exit_request_id'] = self.exit_request_id
        return {'visit_id': self.visit_id, 'round_id': self.round_id, 'entry_id': self.entry_id,
                'departed': self.departed, 'departure': departure}


def load_visit(db, round_id, visit_id):
    row = db.execute('SELECT * FROM visits WHERE round_id = ? AND visit_id = ?',
                     (round_id, visit_id)).fetchone()
    if row is None:
        raise GuideError(404, 'visit_not_found', round_id=round_id, visit_id=visit_id)
    return VisitStatus(**dict(row))


def find_visit_for_entry(db, round_id, entry_id):
    row = db.execute('SELECT * FROM visits WHERE round_id = ? AND entry_id = ?',
                     (round_id, entry_id)).fetchone()
    return None if row is None else VisitStatus(**dict(row))


def list_activity_visits(db, round_id):
    rows = db.execute('SELECT * FROM visits WHERE round_id = ? ORDER BY entry_id', (round_id,))
    return tuple(VisitStatus(**dict(row)) for row in rows)
