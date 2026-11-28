import json

from guide_contract import GuideError, require_id


def _decode(row):
    return {'record_id': row['record_id'], **json.loads(row['snapshot'])}


def find_record_for_activity(db, round_id):
    row = db.execute('SELECT record_id, snapshot FROM records WHERE round_id = ?',
                     (round_id,)).fetchone()
    return None if row is None else _decode(row)


def read_record(db, record_id):
    require_id(record_id, 'record_id')
    row = db.execute('SELECT record_id, snapshot FROM records WHERE record_id = ?',
                     (record_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'record_not_found', record_id=record_id)
    return _decode(row)
