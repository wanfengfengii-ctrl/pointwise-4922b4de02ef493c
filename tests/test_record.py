from tests.http_fixture import GuideCase, example


class RecordTests(GuideCase):
    def test_incomplete_visitor_blocks_close(self):
        self.open_sample()
        alice = self.visit('alice')
        bob = self.visit('bob')
        seal = {'round_id': 'morning', 'request_id': 'seal'}
        departure = {'round_id': 'morning', 'visit_id': alice}
        unfinished = self.error('depart', departure, 409, 'journey_unfinished')
        self.assertEqual(unfinished['page_id'], 'A')
        blocked = self.error('seal_record', seal, 409, 'close_blocked')['blockers']
        self.assertEqual([(row['visit_id'], row['page_id']) for row in blocked], [(alice, 'A'), (bob, 'A')])
        self.assertEqual(blocked[0]['reasons'], ['awaiting_departure', 'route_unfinished'])
        self.page(bob)
        self.step(alice, 'exit', 'last-a')
        blocked = self.error('seal_record', seal, 409, 'close_blocked')['blockers']
        self.assertEqual(blocked[0]['reasons'], ['awaiting_departure'])
        self.assertEqual(blocked[0]['page_id'], 'E')
        self.assertEqual(blocked[1]['reasons'], ['awaiting_departure', 'route_unfinished', 'pending_ticket'])
        self.error('read_record', {'record_id': 1}, 404, 'record_not_found')
        self.ok('depart', departure)
        self.error('fetch_page', departure, 409, 'visit_departed')
        blocked = self.error('seal_record', seal, 409, 'close_blocked')['blockers']
        self.assertEqual([row['visit_id'] for row in blocked], [bob])
        self.step(bob, 'exit', 'last-b')
        self.ok('depart', {'round_id': 'morning', 'visit_id': bob})
        self.assertEqual(len(self.ok('seal_record', seal)['pages']), 2)

    def test_seal_and_reopen(self):
        release_id = self.open_sample()
        alice = self.visit('alice')
        bob = self.visit('bob')
        receipts = [self.step(alice, 'continue', 'a1'), self.step(bob, 'repeat', 'b1'),
                    self.step(alice, 'continue', 'a2'), self.step(bob, 'exit', 'b2')]
        edit = example('fixed_route.json')['draft']
        edit['prompts'][0]['text'] = '为下一次发行修改过的文案'
        self.ok('draft', edit)
        for visit in (alice, bob):
            body = {'round_id': 'morning', 'visit_id': visit}
            departure = self.ok('depart', body)
            self.assertEqual(departure, {'round_id': 'morning', 'visit_id': visit,
                                         'release_id': release_id, 'page_id': 'E'})
            self.assertEqual(self.ok('depart', body), departure)
            self.assertTrue(self.ok('arrive', {'round_id': 'morning',
                                               'entry_id': 'alice' if visit == alice else 'bob'})['departed'])
        seal = {'round_id': 'morning', 'request_id': 'seal-1'}
        first = self.ok('seal_record', seal)
        self.site.restart()
        stored = self.ok('read_record', {'record_id': first['record_id']})
        self.assertEqual(stored, first)
        self.assertEqual(self.ok('seal_record', seal), first)
        self.assertEqual(self.ok('seal_record', dict(seal, request_id='seal-again')), first)
        self.assertEqual(stored['release_id'], release_id)
        self.assertEqual(stored['seal_request_id'], 'seal-1')
        pages = stored['pages']
        self.assertEqual([page['visit_id'] for page in pages], [alice, bob, alice, bob])
        self.assertEqual([page['submission_seq'] for page in pages],
                         [receipt['submission_seq'] for receipt in receipts])
        self.assertEqual([(page['from_page_id'], page['action_code'], page['to_page_id']) for page in pages],
                         [('A', 'continue', 'B'), ('A', 'repeat', 'A'), ('B', 'continue', 'E'),
                          ('A', 'exit', 'E')])
        self.assertEqual([page['from']['text'] for page in pages],
                         ['沿凸纹摸到陨石边缘。', '沿凸纹摸到陨石边缘。', '比较平面和粗糙的熔壳。',
                          '沿凸纹摸到陨石边缘。'])
        for page, content_id in zip(pages, ('P100', 'P100', 'P101', 'P100'), strict=True):
            self.assertEqual(page['from']['source'], {'draft_id': 'meteorite',
                                                     'page_id': page['from_page_id'],
                                                     'content_id': content_id})
            self.assertEqual(page['to']['source']['page_id'], page['to_page_id'])
        self.assertEqual([visitor['entry_id'] for visitor in stored['visitors']], ['alice', 'bob', 'chen'])
        self.assertIsNone(stored['visitors'][2]['visit'])
        self.error('arrive', {'round_id': 'morning', 'entry_id': 'chen'}, 409, 'activity_closed')
        original = receipts[0]
        self.assertEqual(self.ok('submit_action', self.action_body(alice, original['ticket_id'],
                                                                   'continue', 'a1')), original)
        self.error('read_record', {'record_id': first['record_id'] + 100}, 404, 'record_not_found')
