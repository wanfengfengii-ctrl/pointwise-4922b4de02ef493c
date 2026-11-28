import json
import threading
import unittest
from http.client import HTTPConnection, RemoteDisconnected
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.http import GuideRequestHandler, GuideServer, initialize_site
from desk.storage import read_transaction


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


class HttpSite:
    def __init__(self, directory):
        self.database = Path(directory) / 'guide.sqlite3'
        self.server = None
        self.thread = None
        self._lock = threading.Lock()
        self._drop_request = None
        self._dropped_result = None
        self.start()

    def start(self, roster_file=None):
        initialize_site(self.database, roster_file or EXAMPLES / 'fixed_route.json')
        site = self

        class FixtureHandler(GuideRequestHandler):
            def log_message(self, format, *args):
                pass

            def write_result(self, status, payload):
                if status == 200 and self.path == '/submit_action':
                    result = payload['result']
                    with site._lock:
                        if result['request_id'] == site._drop_request:
                            site._dropped_result = result
                            site._drop_request = None
                            self.close_connection = True
                            return
                super().write_result(status, payload)

        self.server = GuideServer(('127.0.0.1', 0), self.database, FixtureHandler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.server = None

    def restart(self, roster_file=None):
        self.close()
        self.start(roster_file)

    def call(self, operation, payload=None):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            if payload is None:
                connection.request('GET', '/' + operation)
            else:
                connection.request('POST', '/' + operation, json.dumps(payload).encode('utf-8'),
                                   {'Content-Type': 'application/json'})
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode('utf-8'))
        finally:
            connection.close()

    def drop_submit_reply(self, payload):
        with self._lock:
            self._drop_request = payload['request_id']
            self._dropped_result = None
        try:
            self.call('submit_action', payload)
        except RemoteDisconnected:
            with self._lock:
                if self._dropped_result is None:
                    raise AssertionError('The response disappeared before the committed result')
                return self._dropped_result
        raise AssertionError('The submit response was delivered')


class GuideCase(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.site = HttpSite(self.directory.name)
        self.addCleanup(self.site.close)

    def ok(self, operation, payload=None):
        status, response = self.site.call(operation, payload)
        self.assertEqual(status, 200, response)
        return response['result']

    def error(self, operation, payload, status, code):
        observed, response = self.site.call(operation, payload)
        self.assertEqual(observed, status, response)
        self.assertEqual(response['error']['code'], code)
        return response['error']

    def publish_sample(self):
        fixture = example('fixed_route.json')
        self.ok('draft', fixture['draft'])
        return self.ok('publish_release', fixture['publish'])['release_id']

    def open_sample(self, round_id='morning'):
        release_id = self.publish_sample()
        self.ok('open_round', {'round_id': round_id, 'release_id': release_id, 'roster_id': 'weekend'})
        return release_id

    def visit(self, entry_id, round_id='morning'):
        return self.ok('arrive', {'round_id': round_id, 'entry_id': entry_id})['visit_id']

    def page(self, visit_id, round_id='morning'):
        return self.ok('fetch_page', {'round_id': round_id, 'visit_id': visit_id})

    def action_body(self, visit_id, ticket_id, action_code, request_id, round_id='morning'):
        return {'round_id': round_id, 'visit_id': visit_id, 'ticket_id': ticket_id,
                'action_code': action_code, 'request_id': request_id}

    def step(self, visit_id, action_code, request_id):
        ticket = self.page(visit_id)['ticket']['ticket_id']
        return self.ok('submit_action', self.action_body(visit_id, ticket, action_code, request_id))

    def submissions(self, round_id='morning'):
        with read_transaction(self.site.database) as db:
            return [dict(row) for row in db.execute('''
                SELECT * FROM submissions WHERE round_id = ? ORDER BY submission_seq
            ''', (round_id,))]
