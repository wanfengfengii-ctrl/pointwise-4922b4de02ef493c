from dataclasses import asdict, dataclass

from attendance.status import load_visit
from desk.pairing import load_prior_pair
from desk.rounds import load_round, read_journey_position
from guide_contract import GuideError, require_id, require_name
from release.readback import load_release, lookup_frozen_page


@dataclass(frozen=True)
class Departure:
    round_id: str
    visit_id: int
    release_id: int
    page_id: str
    exit_id: str | None = None
    exit_request_id: str | None = None

    def as_dict(self):
        return {key: value for key, value in asdict(self).items() if value is not None}


def current_terminal(db, round_id, guide_round, visit_id):
    """Return the frozen terminal page the visit has actually reached."""
    position = read_journey_position(db, guide_round, visit_id)
    release = load_release(db, position.release_id)
    page = lookup_frozen_page(release, position.page_id)
    return position, page


def record_departure(db, round_id, visit_id, release_id, page_id,
                     exit_id=None, exit_request_id=None, exit_ticket_digest=None):
    db.execute('''
        UPDATE visits SET departure_release_id = ?, departure_page_id = ?,
                          exit_id = ?, exit_request_id = ?, exit_ticket_digest = ?
        WHERE round_id = ? AND visit_id = ? AND departure_page_id IS NULL
    ''', (release_id, page_id, exit_id, exit_request_id, exit_ticket_digest, round_id, visit_id))


def depart(db, round_id, visit_id):
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    guide_round = load_round(db, round_id)
    visit = load_visit(db, round_id, visit_id)
    if visit.departed:
        return Departure(round_id, visit_id, visit.departure_release_id,
                         visit.departure_page_id, visit.exit_id, visit.exit_request_id).as_dict()

    if load_prior_pair(db, round_id) is not None:
        raise GuideError(409, 'exit_proof_required', round_id=round_id, visit_id=visit_id)
    position, page = current_terminal(db, round_id, guide_round, visit_id)
    if not page.finished:
        raise GuideError(409, 'journey_unfinished', visit_id=visit_id, release_id=position.release_id,
                         page_id=position.page_id)
    record_departure(db, round_id, visit_id, position.release_id, position.page_id)
    return Departure(round_id, visit_id, position.release_id, position.page_id).as_dict()
