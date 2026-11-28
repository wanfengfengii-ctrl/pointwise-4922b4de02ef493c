from copy import deepcopy

from tests.http_fixture import GuideCase, example


class ReleaseTests(GuideCase):
    def test_loop_with_exit(self):
        release_id = self.publish_sample()
        result = self.ok(f'releases/{release_id}')
        route = result['release']
        self.assertEqual(route['entry_page_id'], 'A')
        self.assertEqual([page['page_id'] for page in route['pages']], ['A', 'B', 'E'])
        entrance, observation, end = route['pages']
        self.assertEqual(entrance['actions'], [
            {'code': 'continue', 'target_page_id': 'B'},
            {'code': 'exit', 'target_page_id': 'E'},
            {'code': 'repeat', 'target_page_id': 'A'},
        ])
        self.assertEqual(observation['actions'], [{'code': 'continue', 'target_page_id': 'E'}])
        self.assertTrue(end['finished'])
        self.assertEqual(end['actions'], [])

    def test_invalid_routes(self):
        fixture = example('fixed_route.json')
        base = fixture['draft']
        dangling = deepcopy(base)
        dangling['actions'].append({'source_page_id': 'A', 'code': 'touch', 'target_page_id': 'M'})
        unreachable = deepcopy(base)
        unreachable['pages'].append({'page_id': 'U', 'content_id': 'P100'})
        unreachable['actions'].append({'source_page_id': 'U', 'code': 'touch', 'target_page_id': 'M'})
        trap = deepcopy(base)
        trap['pages'].append({'page_id': 'L', 'content_id': 'P100'})
        trap['actions'].extend([
            {'source_page_id': 'A', 'code': 'enter_trap', 'target_page_id': 'L'},
            {'source_page_id': 'L', 'code': 'repeat', 'target_page_id': 'L'},
        ])
        cases = (
            ('dangling_edge', dangling, {'reason': 'missing_target', 'page_id': 'A',
                                         'action_code': 'touch', 'target_page_id': 'M'}),
            ('unreachable_dangling', unreachable, {'reason': 'missing_target', 'page_id': 'U',
                                                   'action_code': 'touch', 'target_page_id': 'M'}),
            ('reachable_trap', trap, {'reason': 'cannot_finish', 'page_id': 'L'}),
        )
        for case_id, source, problem in cases:
            with self.subTest(case_id=case_id):
                self.ok('draft', source)
                errors = [self.error('publish_release', fixture['publish'], 422, 'route_not_ready')
                          for attempt in range(2)]
                self.assertEqual(errors[0]['problems'], [problem])
                self.assertEqual(errors[0], errors[1])
                self.error('releases/1', None, 404, 'release_not_found')

        trap['actions'].append({'source_page_id': 'L', 'code': 'exit', 'target_page_id': 'E'})
        self.ok('draft', trap)
        repaired = self.ok('publish_release', fixture['publish'])['release']
        repaired_page = next(page for page in repaired['pages'] if page['page_id'] == 'L')
        self.assertEqual(repaired_page['actions'], [{'code': 'exit', 'target_page_id': 'E'},
                                                    {'code': 'repeat', 'target_page_id': 'L'}])

    def test_invalid_endpoints_and_terminal_actions(self):
        fixture = example('fixed_route.json')
        self.ok('draft', fixture['draft'])
        result = self.error('publish_release', dict(fixture['publish'], entry_page_id='X',
                                                    terminal_page_ids=['Z', 'B']), 422, 'route_not_ready')
        self.assertEqual(result['problems'], [
            {'reason': 'terminal_has_action', 'page_id': 'B', 'action_code': 'continue',
             'target_page_id': 'E'},
            {'reason': 'missing_entry', 'page_id': 'X'},
            {'reason': 'missing_terminal', 'page_id': 'Z'},
        ])
        self.error('publish_release', dict(fixture['publish'], terminal_page_ids=[]), 422,
                   'terminals_required')

    def test_frozen_text(self):
        fixture = example('fixed_route.json')
        self.ok('draft', fixture['draft'])
        original = self.ok('publish_release', fixture['publish'])
        bad_text = deepcopy(fixture['draft'])
        bad_text['prompts'][0]['text'] = ' '
        bad_action = deepcopy(fixture['draft'])
        bad_action['prompts'][0]['text'] = '不能随重码保存的编辑'
        bad_action['actions'].append({'source_page_id': 'A', 'code': 'continue', 'target_page_id': 'E'})
        bad_reference = deepcopy(fixture['draft'])
        bad_reference['pages'][0]['content_id'] = 'P-unknown'
        bad_reference['prompts'][0]['text'] = '不能随缺失引用保存的编辑'
        for edit, code in ((bad_text, 'missing_prompt_text'), (bad_action, 'duplicate_action_code'),
                           (bad_reference, 'prompt_not_found')):
            with self.subTest(code=code):
                self.error('draft', edit, 422, code)
                self.assertEqual(self.ok('publish_release', fixture['publish'])['release'],
                                 original['release'])

        fixture['draft']['prompts'][0]['text'] = '改稿后的入口提示'
        self.ok('draft', fixture['draft'])
        new = self.ok('publish_release', fixture['publish'])
        old = self.ok('releases/' + str(original['release_id']))
        self.assertEqual(old, original)
        self.assertEqual(old['release']['pages'][0]['text'], '沿凸纹摸到陨石边缘。')
        self.assertEqual(old['release']['pages'][0]['source'],
                         {'draft_id': 'meteorite', 'page_id': 'A', 'content_id': 'P100'})
        self.assertEqual(new['release']['pages'][0]['text'], '改稿后的入口提示')
