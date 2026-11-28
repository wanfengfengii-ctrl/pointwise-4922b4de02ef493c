from concurrent.futures import ThreadPoolExecutor

from desk.storage import read_transaction, write_transaction
from tests.http_fixture import GuideCase, example


class GuideTests(GuideCase):
    def test_round_binding_and_arrival_scope(self):
        source = example('fixed_route.json')
        self.ok('draft', source['draft'])
        binding = {'round_id': 'morning', 'release_id': 1, 'roster_id': 'weekend'}
        self.error('open_round', binding, 404, 'release_not_found')
        first = self.ok('publish_release', source['publish'])['release_id']
        binding['release_id'] = first
        self.error('open_round', dict(binding, roster_id='missing'), 404, 'roster_not_found')
        self.ok('open_round', binding)
        source['draft']['prompts'][0]['text'] = '另一份发行的说明'
        self.ok('draft', source['draft'])
        second = self.ok('publish_release', source['publish'])['release_id']
        self.error('open_round', dict(binding, release_id=second), 409, 'round_exists')
        self.ok('open_round', dict(binding, release_id=second, round_id='afternoon'))
        self.error('arrive', {'round_id': 'morning', 'entry_id': 'outsider'}, 404,
                   'roster_entry_not_found')
        self.error('fetch_page', {'round_id': 'morning', 'visit_id': 999}, 404, 'visit_not_found')
        alice = self.visit('alice')
        other = self.visit('alice', 'afternoon')
        self.assertNotEqual(alice, other)
        self.error('fetch_page', {'round_id': 'morning', 'visit_id': other}, 404, 'visit_not_found')
        before = self.page(alice)
        self.assertEqual(self.visit('alice'), alice)
        self.assertEqual(self.page(alice), before)
        self.assertEqual(before['release_id'], first)
        self.assertEqual(before['page']['text'], '沿凸纹摸到陨石边缘。')
        self.assertEqual(self.page(other, 'afternoon')['release_id'], second)
        self.assertEqual(self.page(other, 'afternoon')['page']['text'], '另一份发行的说明')

    def test_reenter_and_finish(self):
        self.open_sample()
        alice = self.visit('alice')
        entrance = self.page(alice)
        self.assertEqual(self.page(alice), entrance)
        self.assertEqual(self.submissions(), [])
        first = self.ok('submit_action', self.action_body(alice, entrance['ticket']['ticket_id'],
                                                          'repeat', 'loop'))
        renewed = self.page(alice)
        self.assertNotEqual(renewed['ticket']['ticket_id'], entrance['ticket']['ticket_id'])
        self.assertEqual(first['to_page_id'], 'A')
        self.assertEqual(renewed['page']['page_id'], 'A')
        self.error('submit_action', self.action_body(alice, renewed['ticket']['ticket_id'],
                                                    'skip', 'exit'), 422, 'unknown_action')
        last = self.ok('submit_action', self.action_body(alice, renewed['ticket']['ticket_id'],
                                                         'exit', 'exit'))
        self.assertTrue(last['finished'])
        terminal = self.page(alice)
        self.assertEqual(terminal['page']['page_id'], 'E')
        self.assertEqual(terminal['page']['actions'], [])
        self.assertIsNone(terminal['ticket'])
        self.assertEqual([(row['from_page_id'], row['action_code'], row['to_page_id'])
                          for row in self.submissions()], [('A', 'repeat', 'A'), ('A', 'exit', 'E')])

    def test_page_local_action(self):
        self.open_sample()
        alice = self.visit('alice')
        first = self.step(alice, 'continue', 'a-next')
        self.assertEqual((first['from_page_id'], first['to_page_id'], first['finished']),
                         ('A', 'B', False))
        self.assertEqual(self.page(alice)['page']['page_id'], 'B')
        second = self.step(alice, 'continue', 'b-next')
        self.assertEqual((second['from_page_id'], second['to_page_id'], second['finished']),
                         ('B', 'E', True))

    def test_cross_visitor_refused(self):
        self.open_sample()
        alice = self.visit('alice')
        bob = self.visit('bob')
        alice_page, bob_page = self.page(alice), self.page(bob)
        ticket = alice_page['ticket']['ticket_id']
        self.error('submit_action', self.action_body(bob, ticket, 'continue', 'walk'), 409,
                   'ticket_owner_conflict')
        self.assertEqual(self.page(alice), alice_page)
        self.assertEqual(self.page(bob), bob_page)
        self.assertEqual(self.submissions(), [])
        result = self.ok('submit_action', self.action_body(alice, ticket, 'continue', 'walk'))
        self.assertEqual(result['to_page_id'], 'B')
        self.error('submit_action', self.action_body(bob, ticket, 'continue', 'walk'), 409,
                   'ticket_owner_conflict')
        self.assertEqual(self.page(bob), bob_page)
        self.assertEqual(len(self.submissions()), 1)

    def test_lost_reply_after_commit(self):
        self.open_sample()
        alice = self.visit('alice')
        ticket = self.page(alice)['ticket']['ticket_id']
        request = self.action_body(alice, ticket, 'continue', 'lost')
        first = self.site.drop_submit_reply(request)
        self.assertEqual(first['to_page_id'], 'B')
        self.site.restart()
        self.assertEqual(self.ok('submit_action', request), first)
        self.error('submit_action', dict(request, action_code='repeat'), 409, 'request_conflict')
        self.error('submit_action', dict(request, request_id='fresh'), 409, 'ticket_consumed')
        self.assertEqual(self.page(alice)['page']['page_id'], 'B')
        self.assertEqual([row['submission_seq'] for row in self.submissions()], [first['submission_seq']])

    def test_atomic_commit(self):
        self.open_sample()
        alice = self.visit('alice')
        page = self.page(alice)
        request = self.action_body(alice, page['ticket']['ticket_id'], 'exit', 'atomic')
        with write_transaction(self.site.database) as db:
            db.execute('''
                CREATE TRIGGER fail_receipt_write BEFORE INSERT ON receipts
                BEGIN SELECT RAISE(ABORT, 'receipt write fault'); END
            ''')
        self.error('submit_action', request, 500, 'storage_error')
        self.assertEqual(self.page(alice), page)
        self.assertEqual(self.submissions(), [])
        with read_transaction(self.site.database) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0], 0)
        with write_transaction(self.site.database) as db:
            db.execute('DROP TRIGGER fail_receipt_write')
        result = self.ok('submit_action', request)
        self.assertEqual(result['to_page_id'], 'E')
        self.assertEqual(self.ok('submit_action', request), result)
        self.assertEqual(len(self.submissions()), 1)

    def test_same_request_concurrently(self):
        self.open_sample()
        alice = self.visit('alice')
        ticket = self.page(alice)['ticket']['ticket_id']
        request = self.action_body(alice, ticket, 'continue', 'parallel')
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.site.call, 'submit_action', request) for attempt in range(2)]
            first, second = [future.result() for future in futures]
        self.assertEqual(first[0], 200)
        self.assertEqual(second, first)
        self.assertEqual(len(self.submissions()), 1)
