"""Exit station business logic: verify a guide ticket and record one release per ticket."""
from guide_contract import GuideError, require_name
from handoff import PROOF_ROLE, TICKET_ROLE, decode_token, encode_token, token_digest


def init_board_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS board_releases (
            request_id TEXT PRIMARY KEY,
            ticket_digest TEXT NOT NULL UNIQUE,
            exit_id TEXT NOT NULL,
            ticket TEXT NOT NULL,
            proof TEXT NOT NULL
        )
    ''')


def board_exit_id(token, exit_secrets=None):
    """Return the exit named by a guide ticket after verifying its signature."""
    data = decode_token(token, TICKET_ROLE, exit_secrets)
    exit_id = data.get('exit_id')
    if not isinstance(exit_id, str) or not exit_id.strip():
        raise GuideError(422, 'invalid_token')
    return data


def release_board(db, exit_ticket, request_id, exit_secrets=None):
    require_name(exit_ticket, 'exit_ticket')
    require_name(request_id, 'request_id')
    data = board_exit_id(exit_ticket, exit_secrets)
    digest = token_digest(exit_ticket)
    exit_id = data['exit_id']

    previous = db.execute('SELECT * FROM board_releases WHERE request_id = ?',
                          (request_id,)).fetchone()
    if previous is not None:
        if previous['ticket_digest'] != digest:
            raise GuideError(409, 'request_conflict', request_id=request_id)
        return {'exit_id': previous['exit_id'], 'request_id': request_id,
                'proof': previous['proof']}

    done = db.execute('SELECT * FROM board_releases WHERE ticket_digest = ?',
                      (digest,)).fetchone()
    if done is not None:
        raise GuideError(409, 'ticket_already_released', exit_id=exit_id,
                         request_id=done['request_id'])

    for field in ('round_id', 'visit_id', 'release_id', 'page_id'):
        if field not in data:
            raise GuideError(422, 'invalid_token')
    proof = encode_token(exit_id, PROOF_ROLE, {
        'ticket_digest': digest,
        'ticket_id': data.get('ticket_id'),
        'round_id': data['round_id'],
        'visit_id': data['visit_id'],
        'release_id': data['release_id'],
        'page_id': data['page_id'],
        'request_id': request_id,
    }, exit_secrets)
    db.execute('''
        INSERT INTO board_releases (request_id, ticket_digest, exit_id, ticket, proof)
        VALUES (?, ?, ?, ?, ?)
    ''', (request_id, digest, exit_id, exit_ticket, proof))
    return {'exit_id': exit_id, 'request_id': request_id, 'proof': proof}
