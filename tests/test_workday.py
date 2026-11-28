import json
import unittest

from tests.http_fixture import GuideCase, example


def _resolve(value, results):
    if isinstance(value, str) and value.startswith('$'):
        name, *keys = value[1:].split('.')
        resolved = results[name]
        for key in keys:
            resolved = resolved[key]
        return resolved
    if isinstance(value, dict):
        return {key: _resolve(item, results) for key, item in value.items()}
    return value


class WorkdayTests(GuideCase):
    def test_tactile_workday(self):
        fixture = example('fixed_route.json')
        requests = example('workday_requests.json')
        results = {'fixture': fixture}
        for step in requests:
            with self.subTest(step=step['save_as']):
                if step.get('reopen'):
                    self.site.restart()
                body = _resolve(step['body'], results)
                if step.get('drop_reply'):
                    result = self.site.drop_submit_reply(body)
                else:
                    result = self.ok(step['operation'], body)
                results[step['save_as']] = result
        if 'history' not in results:
            self.fail('The workday did not produce a record')

        expected = {'entry': 'A', 'terminal': ['E'], 'entrance_actions': {'continue': 'B',
                                                                      'exit': 'E', 'repeat': 'A'}}
        release = results['release']['release']
        entrance = next(page for page in release['pages'] if page['page_id'] == release['entry_page_id'])
        actual = {'entry': release['entry_page_id'],
                  'terminal': [page['page_id'] for page in release['pages'] if page['finished']],
                  'entrance_actions': {action['code']: action['target_page_id']
                                       for action in entrance['actions']}}
        self.assertEqual(actual, expected)
        self.assertEqual(results['alice_again'], results['alice_page'])
        self.assertEqual(results['bob_replay'], results['bob_first'])
        self.assertEqual(results['history'], results['sealed'])
        self.assertEqual(results['alice_terminal']['page']['page_id'], 'E')
        self.assertIsNone(results['alice_terminal']['ticket'])
        history = results['history']
        visits = {row['visit']['visit_id']: row['entry_id'] for row in history['visitors']
                  if row['visit'] is not None}
        downstream_expected = {
            'steps': [['bob', 'A', 'continue', 'B'], ['alice', 'A', 'repeat', 'A'],
                      ['bob', 'B', 'continue', 'E'], ['alice', 'A', 'exit', 'E']],
            'departed': ['alice', 'bob'], 'absent': ['chen'],
            'source_content_ids': ['P100', 'P100', 'P101', 'P100'],
            'source_texts': ['沿凸纹摸到陨石边缘。', '沿凸纹摸到陨石边缘。', '比较平面和粗糙的熔壳。',
                             '沿凸纹摸到陨石边缘。'],
        }
        downstream_actual = {
            'steps': [[visits[row['visit_id']], row['from_page_id'], row['action_code'], row['to_page_id']]
                      for row in history['pages']],
            'departed': [row['entry_id'] for row in history['visitors']
                         if row['visit'] is not None and row['visit']['departed']],
            'absent': [row['entry_id'] for row in history['visitors'] if row['visit'] is None],
            'source_content_ids': [row['from']['source']['content_id'] for row in history['pages']],
            'source_texts': [row['from']['text'] for row in history['pages']],
        }
        self.assertEqual(downstream_actual, downstream_expected)
        self.assertEqual([row['submission_seq'] for row in history['pages']],
                         [results[key]['submission_seq'] for key in ('bob_first', 'alice_loop',
                                                                     'bob_finish', 'alice_finish')])
        evidence = {
            'case_id': 't8.workday',
            'input': {'draft': fixture['draft'], 'publish': fixture['publish'],
                      'rosters': fixture['rosters'], 'requests': requests},
            'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['release/graph.py', 'release/readiness.py', 'release/publish.py',
                           'desk/issue.py', 'desk/advance.py', 'desk/journal.py',
                           'record/assemble.py', 'record/seal.py', 'record/readback.py'],
            'oracle': '手工在 A 上分别走继续、复摸和退出。在 B 上走继续，按请求顺序列四条边，核对缺席者及发行时的原文。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main()
