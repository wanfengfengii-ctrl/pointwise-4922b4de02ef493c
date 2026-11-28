from dataclasses import asdict

from attendance.status import load_visit
from desk.issue import consume_ticket, load_ticket
from desk.journal import append_submission
from desk.receipts import Receipt, lookup_receipt, save_receipt
from desk.rounds import load_round, move_journey, read_journey_position
from guide_contract import GuideError, require_id, require_name
from release.readback import load_release, lookup_frozen_page


def submit_action(db, round_id, visit_id, ticket_id, action_code, request_id):
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    require_id(ticket_id, 'ticket_id')
    require_name(action_code, 'action_code')
    require_name(request_id, 'request_id')
    guide_round = load_round(db, round_id)
    ticket = load_ticket(db, ticket_id)
    if (ticket.round_id, ticket.visit_id) != (round_id, visit_id):
        raise GuideError(409, 'ticket_owner_conflict', ticket_id=ticket_id)
    visit = load_visit(db, round_id, visit_id)
    receipt = lookup_receipt(db, request_id, round_id, visit_id, ticket_id, action_code)
    if receipt is not None:
        return receipt.result

    if ticket.consumed:
        raise GuideError(409, 'ticket_consumed', ticket_id=ticket_id)
    if visit.departed:
        raise GuideError(409, 'visit_departed', visit_id=visit_id)
    position = read_journey_position(db, guide_round, visit_id)
    if (position.release_id, position.page_id) != (ticket.release_id, ticket.page_id):
        raise GuideError(409, 'ticket_position_conflict', ticket_id=ticket_id)

    release = load_release(db, ticket.release_id)
    source = lookup_frozen_page(release, ticket.page_id)
    target = dict(source.actions).get(action_code)
    if target is None:
        raise GuideError(422, 'unknown_action', page_id=ticket.page_id, action_code=action_code)
    destination = lookup_frozen_page(release, target)

    # The HTTP entry point commits these writes together before sending the result.
    consume_ticket(db, ticket_id)
    move_journey(db, position, destination.page_id)
    submission = append_submission(db, ticket, action_code, destination.page_id)
    result = {**asdict(submission), 'request_id': request_id, 'finished': destination.finished}
    save_receipt(db, Receipt(request_id, round_id, visit_id, ticket_id, action_code, result))
    return result
