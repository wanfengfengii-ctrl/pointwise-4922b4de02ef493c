import json
from dataclasses import dataclass

from guide_contract import GuideError


@dataclass(frozen=True)
class Receipt:
    request_id: str
    round_id: str
    visit_id: int
    ticket_id: int
    action_code: str
    result: dict


def init_receipt_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS receipts (
            request_id TEXT PRIMARY KEY,
            round_id TEXT NOT NULL,
            visit_id INTEGER NOT NULL,
            ticket_id INTEGER NOT NULL UNIQUE REFERENCES operation_tickets(ticket_id),
            action_code TEXT NOT NULL,
            result TEXT NOT NULL,
            FOREIGN KEY (round_id, visit_id) REFERENCES visits(round_id, visit_id)
        )
    ''')


def lookup_receipt(db, request_id, round_id, visit_id, ticket_id, action_code):
    row = db.execute('''
        SELECT round_id, visit_id, ticket_id, action_code, result FROM receipts WHERE request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        return None
    fingerprint = (round_id, visit_id, ticket_id, action_code)
    if tuple(row)[:4] != fingerprint:
        raise GuideError(409, 'request_conflict', request_id=request_id)
    return Receipt(request_id, *fingerprint, json.loads(row['result']))


def save_receipt(db, receipt):
    db.execute('''
        INSERT INTO receipts (request_id, round_id, visit_id, ticket_id, action_code, result)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (receipt.request_id, receipt.round_id, receipt.visit_id, receipt.ticket_id,
          receipt.action_code, json.dumps(receipt.result, ensure_ascii=False)))
