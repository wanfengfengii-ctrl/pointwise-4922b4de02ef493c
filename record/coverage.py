from dataclasses import dataclass

from attendance.status import list_activity_visits
from desk.issue import find_pending_ticket
from desk.pairing import load_prior_pair
from desk.rounds import load_round, read_journey_position
from release.readback import load_release, lookup_frozen_page


@dataclass(frozen=True)
class CloseCoverage:
    blockers: tuple[dict, ...]


def check_close_coverage(db, round_id):
    guide_round = load_round(db, round_id)
    release = load_release(db, guide_round.release_id)
    paired_prior = load_prior_pair(db, round_id) is not None
    blockers = []
    for visit in list_activity_visits(db, round_id):
        position = read_journey_position(db, guide_round, visit.visit_id)
        page = lookup_frozen_page(release, position.page_id)
        reasons = []
        if not visit.departed:
            reasons.append('awaiting_departure')
        elif paired_prior and visit.exit_id is None:
            reasons.append('awaiting_exit_release')
        if not page.finished:
            reasons.append('route_unfinished')
        if find_pending_ticket(db, round_id, visit.visit_id) is not None:
            reasons.append('pending_ticket')
        if reasons:
            blockers.append({'entry_id': visit.entry_id, 'visit_id': visit.visit_id,
                             'release_id': position.release_id, 'page_id': position.page_id,
                             'reasons': reasons})
    return CloseCoverage(tuple(blockers))
