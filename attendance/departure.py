from dataclasses import asdict, dataclass

from attendance.status import load_visit
from desk.rounds import load_round, read_journey_position
from guide_contract import GuideError, require_id, require_name
from release.readback import load_release, lookup_frozen_page


@dataclass(frozen=True)
class Departure:
    round_id: str
    visit_id: int
    release_id: int
    page_id: str


def depart(db, round_id, visit_id):
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    guide_round = load_round(db, round_id)
    visit = load_visit(db, round_id, visit_id)
    if visit.departed:
        return asdict(Departure(round_id, visit_id, visit.departure_release_id,
                                visit.departure_page_id))

    position = read_journey_position(db, guide_round, visit_id)
    page = lookup_frozen_page(load_release(db, position.release_id), position.page_id)
    if not page.finished:
        raise GuideError(409, 'journey_unfinished', visit_id=visit_id, release_id=position.release_id,
                         page_id=position.page_id)
    db.execute('''
        UPDATE visits SET departure_release_id = ?, departure_page_id = ?
        WHERE round_id = ? AND visit_id = ?
    ''', (position.release_id, position.page_id, round_id, visit_id))
    return asdict(Departure(round_id, visit_id, position.release_id, position.page_id))
