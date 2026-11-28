import json
import uuid

from attendance.departure import current_terminal, record_departure
from attendance.enrol import ensure_visit
from attendance.status import load_visit
from desk.pairing import load_next_pair, load_prior_pair
from desk.rounds import load_round
from guide_contract import GuideError, require_id, require_name
from handoff import (PROOF_ROLE, TICKET_ROLE, decode_token, encode_token,
                     token_digest)


def init_exit_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS exit_tickets (
            ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
            round_id TEXT NOT NULL,
            visit_id INTEGER NOT NULL,
            release_id INTEGER NOT NULL REFERENCES releases(release_id),
            page_id TEXT NOT NULL,
            exit_id TEXT NOT NULL,
            ticket TEXT NOT NULL,
            ticket_digest TEXT NOT NULL UNIQUE,
            UNIQUE (round_id, visit_id),
            FOREIGN KEY (round_id, visit_id) REFERENCES visits(round_id, visit_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS exit_releases (
            ticket_digest TEXT PRIMARY KEY,
            round_id TEXT NOT NULL,
            visit_id INTEGER NOT NULL,
            release_id INTEGER NOT NULL REFERENCES releases(release_id),
            page_id TEXT NOT NULL,
            exit_id TEXT NOT NULL,
            exit_request_id TEXT NOT NULL,
            result TEXT NOT NULL,
            FOREIGN KEY (round_id, visit_id) REFERENCES visits(round_id, visit_id)
        )
    ''')


def _load_ticket_by_digest(db, digest):
    if not isinstance(digest, str):
        raise GuideError(422, 'invalid_token')
    row = db.execute('SELECT * FROM exit_tickets WHERE ticket_digest = ?',
                     (digest,)).fetchone()
    if row is None:
        raise GuideError(404, 'exit_ticket_not_found')
    return row


def issue_exit(db, round_id, visit_id, exit_secrets=None):
    """Issue the single fixed exit ticket for a prior-round visit at its terminal."""
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    pair = load_prior_pair(db, round_id)
    if pair is None:
        raise GuideError(409, 'round_not_paired', round_id=round_id)
    guide_round = load_round(db, round_id)
    load_visit(db, round_id, visit_id)

    row = db.execute('SELECT * FROM exit_tickets WHERE round_id = ? AND visit_id = ?',
                     (round_id, visit_id)).fetchone()
    if row is not None:
        return _ticket_result(row)

    position, page = current_terminal(db, round_id, guide_round, visit_id)
    if not page.finished:
        raise GuideError(409, 'journey_unfinished', visit_id=visit_id,
                         release_id=position.release_id, page_id=position.page_id)

    cursor = db.execute('''
        INSERT INTO exit_tickets (round_id, visit_id, release_id, page_id, exit_id,
                                  ticket, ticket_digest)
        VALUES (?, ?, ?, ?, ?, '', ?)
    ''', (round_id, visit_id, position.release_id, position.page_id, pair.exit_id,
          uuid.uuid4().hex))
    ticket_id = cursor.lastrowid
    ticket = encode_token(pair.exit_id, TICKET_ROLE, {
        'ticket_id': ticket_id,
        'round_id': round_id,
        'visit_id': visit_id,
        'release_id': position.release_id,
        'page_id': position.page_id,
    }, exit_secrets)
    db.execute('UPDATE exit_tickets SET ticket = ?, ticket_digest = ? WHERE ticket_id = ?',
               (ticket, token_digest(ticket), ticket_id))
    return _ticket_result(db.execute('SELECT * FROM exit_tickets WHERE ticket_id = ?',
                                     (ticket_id,)).fetchone())


def _ticket_result(row):
    return {'exit_ticket': row['ticket'], 'round_id': row['round_id'],
            'visit_id': row['visit_id'], 'release_id': row['release_id'],
            'page_id': row['page_id'], 'exit_id': row['exit_id']}


def _verify_proof(db, prior_round_id, prior_visit_id, proof, exit_secrets):
    pair = load_prior_pair(db, prior_round_id)
    if pair is None:
        raise GuideError(409, 'round_not_paired', round_id=prior_round_id)
    data = decode_token(proof, PROOF_ROLE, exit_secrets)
    if data.get('round_id') != prior_round_id or data.get('visit_id') != prior_visit_id:
        raise GuideError(409, 'exit_material_mismatch', round_id=prior_round_id,
                         visit_id=prior_visit_id)
    if data.get('exit_id') != pair.exit_id:
        raise GuideError(409, 'exit_material_mismatch', exit_id=data.get('exit_id'))
    ticket_row = _load_ticket_by_digest(db, data.get('ticket_digest'))
    fields = ('round_id', 'visit_id', 'release_id', 'page_id')
    if tuple(ticket_row[key] for key in fields) != tuple(data.get(key) for key in fields):
        raise GuideError(409, 'exit_material_mismatch', round_id=prior_round_id,
                         visit_id=prior_visit_id)
    if not isinstance(data.get('request_id'), str) or not data['request_id']:
        raise GuideError(422, 'invalid_token')
    return pair, data, ticket_row


def _stored_release(row):
    return json.loads(row['result'])


def resolve_exit(db, prior_round_id, prior_visit_id, proof, exit_secrets=None):
    """Establish the one shared departure for a verified release proof."""
    existing = db.execute('SELECT * FROM exit_releases WHERE ticket_digest = ?',
                          (token_digest(proof),)).fetchone()
    if existing is not None:
        if (existing['round_id'], existing['visit_id']) != (prior_round_id, prior_visit_id):
            raise GuideError(409, 'exit_material_mismatch', round_id=prior_round_id,
                             visit_id=prior_visit_id)
        return _stored_release(existing)

    pair, data, ticket_row = _verify_proof(db, prior_round_id, prior_visit_id, proof,
                                           exit_secrets)
    visit = load_visit(db, prior_round_id, prior_visit_id)
    if visit.departed and visit.exit_ticket_digest != token_digest(proof):
        # An ordinary departure or a different exit credential already fixed this visit.
        raise GuideError(409, 'exit_material_mismatch', round_id=prior_round_id,
                         visit_id=prior_visit_id)

    result = {'round_id': prior_round_id, 'visit_id': prior_visit_id,
              'release_id': ticket_row['release_id'], 'page_id': ticket_row['page_id'],
              'exit_id': pair.exit_id, 'exit_request_id': data['request_id']}
    db.execute('''
        INSERT INTO exit_releases (ticket_digest, round_id, visit_id, release_id, page_id,
                                   exit_id, exit_request_id, result)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (token_digest(proof), prior_round_id, prior_visit_id, ticket_row['release_id'],
          ticket_row['page_id'], pair.exit_id, data['request_id'],
          json.dumps(result, ensure_ascii=False)))
    if not visit.departed:
        record_departure(db, prior_round_id, prior_visit_id, ticket_row['release_id'],
                         ticket_row['page_id'], pair.exit_id, data['request_id'],
                         token_digest(proof))
    return result


def reconcile_exit(db, round_id, visit_id, proof, exit_secrets=None):
    require_name(round_id, 'round_id')
    require_id(visit_id, 'visit_id')
    require_name(proof, 'proof')
    load_visit(db, round_id, visit_id)
    return resolve_exit(db, round_id, visit_id, proof, exit_secrets)


def arrive_with_exit(db, round_id, entry_id, proof, exit_secrets=None):
    """Admit the queued visitor to the next round using a prior release proof."""
    require_name(round_id, 'round_id')
    require_name(entry_id, 'entry_id')
    require_name(proof, 'proof')
    pair = load_next_pair(db, round_id)
    if pair is None:
        raise GuideError(409, 'round_not_paired', round_id=round_id)
    data = decode_token(proof, PROOF_ROLE, exit_secrets)
    if data.get('exit_id') != pair.exit_id:
        raise GuideError(409, 'exit_material_mismatch', exit_id=data.get('exit_id'))
    ticket_row = _load_ticket_by_digest(db, data.get('ticket_digest'))
    prior_visit_id = ticket_row['visit_id']
    if ticket_row['round_id'] != pair.prior_round_id:
        raise GuideError(409, 'exit_material_mismatch', round_id=pair.prior_round_id)
    prior_visit = load_visit(db, pair.prior_round_id, prior_visit_id)
    if prior_visit.entry_id != entry_id:
        raise GuideError(409, 'exit_material_mismatch', round_id=pair.prior_round_id,
                         visit_id=prior_visit_id)
    prior_exit = resolve_exit(db, pair.prior_round_id, prior_visit_id, proof, exit_secrets)
    visit = ensure_visit(db, round_id, entry_id)
    return {**visit.as_dict(), 'prior_exit': prior_exit}
