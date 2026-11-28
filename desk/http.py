import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from attendance.activity import init_activity_tables
from attendance.departure import depart
from attendance.enrol import arrive, init_visit_tables
from attendance.roster import init_roster_tables, register_roster
from content.drafts import draft, init_draft_tables
from desk.advance import submit_action
from desk.issue import fetch_page, init_ticket_tables
from desk.journal import init_journal_tables
from desk.receipts import init_receipt_tables
from desk.rounds import init_round_tables, open_round
from desk.storage import read_transaction, write_transaction
from guide_contract import GuideError, require_fields, require_id, require_list
from record.readback import read_record
from record.seal import init_record_tables, seal_record
from release.publish import init_release_tables, publish_release
from release.readback import load_release


_WRITES = {
    'draft': (draft, ('draft_id', 'prompts', 'pages', 'actions')),
    'publish_release': (publish_release, ('draft_id', 'entry_page_id', 'terminal_page_ids')),
    'open_round': (open_round, ('round_id', 'release_id', 'roster_id')),
    'arrive': (arrive, ('round_id', 'entry_id')),
    'fetch_page': (fetch_page, ('round_id', 'visit_id')),
    'submit_action': (submit_action, ('round_id', 'visit_id', 'ticket_id', 'action_code', 'request_id')),
    'depart': (depart, ('round_id', 'visit_id')),
    'seal_record': (seal_record, ('round_id', 'request_id')),
}
_READS = {'read_record': (read_record, ('record_id',))}
_TABLES = (init_draft_tables, init_release_tables, init_roster_tables, init_activity_tables,
           init_visit_tables, init_round_tables, init_ticket_tables, init_journal_tables,
           init_receipt_tables, init_record_tables)
_MAX_BODY = 1024 * 1024


def initialize_site(database, roster_file):
    with open(roster_file, encoding='utf-8') as stream:
        source = json.load(stream)
    if not isinstance(source, dict):
        raise GuideError(400, 'invalid_object', field='roster_file')
    rosters = require_list(source.get('rosters'), 'rosters')
    with write_transaction(database) as db:
        for create_tables in _TABLES:
            create_tables(db)
        for roster in rosters:
            register_roster(db, roster)


def dispatch_request(database, operation, payload):
    if operation in _WRITES:
        function, fields = _WRITES[operation]
        transaction = write_transaction
    elif operation in _READS:
        function, fields = _READS[operation]
        transaction = read_transaction
    else:
        raise GuideError(404, 'operation_not_found')

    require_fields(payload, fields)
    with transaction(database) as db:
        return function(db, **payload)


class GuideServer(ThreadingHTTPServer):
    def __init__(self, address, database, handler):
        self.database = database
        super().__init__(address, handler)


class GuideRequestHandler(BaseHTTPRequestHandler):
    def _json_body(self):
        size = self.headers.get('Content-Length', '')
        if len(self.headers.get_all('Content-Length', [])) != 1 or not re.fullmatch(r'[0-9]{1,10}', size):
            raise GuideError(400, 'invalid_content_length')
        length = int(size)
        if length > _MAX_BODY:
            raise GuideError(413, 'body_too_large')
        if self.headers.get_content_type() != 'application/json':
            raise GuideError(415, 'json_required')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise GuideError(400, 'incomplete_body')
        try:
            return json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError, RecursionError) as error:
            raise GuideError(400, 'invalid_json') from error

    def _post(self):
        path = urlsplit(self.path).path
        return dispatch_request(self.server.database, path.removeprefix('/'), self._json_body())

    def _get(self):
        path = urlsplit(self.path).path
        match = re.fullmatch(r'/releases/([0-9]{1,19})', path)
        if match is None:
            raise GuideError(404, 'operation_not_found')
        release_id = require_id(int(match.group(1)), 'release_id')
        with read_transaction(self.server.database) as db:
            release = load_release(db, release_id)
        return {'release_id': release_id, 'release': release.as_dict()}

    def _respond(self, operation):
        try:
            result = operation()
        except GuideError as error:
            self.write_result(error.status, {'error': error.as_dict()})
        except sqlite3.Error:
            self.log_error('Could not complete database transaction')
            self.write_result(500, {'error': {'code': 'storage_error'}})
        else:
            self.write_result(200, {'result': result})

    def write_result(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_POST(self):
        self._respond(self._post)

    def do_GET(self):
        self._respond(self._get)


def serve(database, port):
    with GuideServer(('127.0.0.1', port), database, GuideRequestHandler) as server:
        print(f'Guide service listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description='Fixed-release tactile guide service')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--rosters', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8080)
    arguments = parser.parse_args(argv)
    initialize_site(arguments.db, arguments.rosters)
    serve(arguments.db, arguments.port)


if __name__ == '__main__':
    main()
