import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from board.service import init_board_tables, release_board
from desk.storage import write_transaction
from guide_contract import GuideError, require_fields
from handoff import TICKET_ROLE, decode_token, load_exit_secrets

_WRITES = {
    'release_board': (release_board, ('exit_ticket', 'request_id')),
}
_MAX_BODY = 1024 * 1024


def initialize_site(database):
    with write_transaction(database) as db:
        init_board_tables(db)


def dispatch_request(database, exit_id, exit_secrets, operation, payload):
    if operation not in _WRITES:
        raise GuideError(404, 'operation_not_found')
    function, fields = _WRITES[operation]
    require_fields(payload, fields)
    with write_transaction(database) as db:
        if operation == 'release_board':
            _check_station(exit_id, exit_secrets, payload['exit_ticket'])
        return function(db, **payload, exit_secrets=exit_secrets)


def _check_station(exit_id, exit_secrets, token):
    data = decode_token(token, TICKET_ROLE, exit_secrets)
    if data.get('exit_id') != exit_id:
        raise GuideError(409, 'exit_mismatch', exit_id=exit_id)


def _not_found():
    raise GuideError(404, 'operation_not_found')


class BoardServer(ThreadingHTTPServer):
    def __init__(self, address, database, handler, exit_id, exit_secrets):
        self.database = database
        self.exit_id = exit_id
        self.exit_secrets = exit_secrets
        super().__init__(address, handler)


class BoardRequestHandler(BaseHTTPRequestHandler):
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
        path = urlsplit(self.path).path.removeprefix('/')
        return dispatch_request(self.server.database, self.server.exit_id,
                                self.server.exit_secrets, path, self._json_body())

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
        self._respond(_not_found)


def serve(database, port, exit_id, exit_secrets):
    with BoardServer(('127.0.0.1', port), database, BoardRequestHandler,
                     exit_id, exit_secrets) as server:
        print(f'Exit service listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description='Exit station release-board service')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--exit-id', required=True)
    parser.add_argument('--exits', type=Path, default=None)
    parser.add_argument('--port', type=int, default=8081)
    arguments = parser.parse_args(argv)
    exit_secrets = load_exit_secrets(arguments.exits)
    initialize_site(arguments.db)
    serve(arguments.db, arguments.port, arguments.exit_id, exit_secrets)


if __name__ == '__main__':
    main()
