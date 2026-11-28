import json
from pathlib import Path

from tests.http_fixture import GuideCase, example


class InitializationTests(GuideCase):
    def test_restart_after_init(self):
        release_id = self.open_sample()
        alice = self.visit('alice')
        issued = self.page(alice)
        fixture = example('fixed_route.json')
        fixture['draft']['prompts'][0]['text'] = '值班员保留的次日入口改稿'
        self.ok('draft', fixture['draft'])
        replacement = Path(self.directory.name) / 'rosters.json'
        replacement.write_text(json.dumps({'rosters': [
            {'roster_id': 'weekend', 'entries': [{'entry_id': 'new', 'name': '覆盖尝试'}]},
            {'roster_id': 'visiting', 'entries': [{'entry_id': 'new', 'name': '新访客'}]},
        ]}, ensure_ascii=False), encoding='utf-8')
        self.site.restart(replacement)
        self.site.restart(replacement)

        persisted = self.ok('publish_release', fixture['publish'])
        self.assertEqual(persisted['release']['pages'][0]['text'], '值班员保留的次日入口改稿')
        frozen = self.ok(f'releases/{release_id}')
        self.assertEqual(frozen['release']['pages'][0]['text'], '沿凸纹摸到陨石边缘。')
        self.assertEqual(self.visit('alice'), alice)
        self.assertEqual(self.page(alice), issued)
        self.error('arrive', {'round_id': 'morning', 'entry_id': 'new'}, 404, 'roster_entry_not_found')
        self.ok('open_round', {'round_id': 'afternoon', 'release_id': release_id,
                               'roster_id': 'visiting'})
        self.assertEqual(self.page(self.visit('new', 'afternoon'), 'afternoon')['page']['page_id'], 'A')
        self.step(alice, 'exit', 'old-round-exit')
        self.ok('depart', {'round_id': 'morning', 'visit_id': alice})
        record = self.ok('seal_record', {'round_id': 'morning', 'request_id': 'old-round-close'})
        self.assertEqual(record['visitors'][0]['name'], '访客甲')
        self.assertEqual([entry['entry_id'] for entry in record['visitors']], ['alice', 'bob', 'chen'])
