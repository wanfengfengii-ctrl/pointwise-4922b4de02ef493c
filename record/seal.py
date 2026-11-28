import json

from attendance.activity import finish_activity, load_activity
from guide_contract import GuideError, require_name
from record.assemble import assemble_record
from record.coverage import check_close_coverage
from record.readback import find_record_for_activity


def init_record_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS records (
            record_id INTEGER PRIMARY KEY,
            round_id TEXT NOT NULL UNIQUE REFERENCES activities(round_id),
            snapshot TEXT NOT NULL
        )
    ''')


def seal_record(db, round_id, request_id):
    require_name(round_id, 'round_id')
    require_name(request_id, 'request_id')
    activity = load_activity(db, round_id)
    previous = find_record_for_activity(db, round_id)
    if previous is not None:
        return previous
    if activity.closed:
        raise GuideError(409, 'activity_closed', round_id=round_id)
    coverage = check_close_coverage(db, round_id)
    if coverage.blockers:
        raise GuideError(409, 'close_blocked', round_id=round_id, blockers=list(coverage.blockers))

    snapshot = assemble_record(db, round_id, request_id)
    result = db.execute('INSERT INTO records (round_id, snapshot) VALUES (?, ?)',
                        (round_id, json.dumps(snapshot, ensure_ascii=False)))
    finish_activity(db, round_id)
    return {'record_id': result.lastrowid, **snapshot}
