import json
import unittest
from src.agent import interpret as m


class TestInterpret(unittest.TestCase):
    def test_guide_and_single_call(self):
        calls = []
        def request(messages):
            calls.append(messages)
            return json.dumps(dict(intent='guide', requested_parts=['check'],
                doc_id=None, req=None, issue_id='ISS_TRANSFER',
                search_query='국외이전 처리·보관 점검',
                alternate_query='해외 이전 고지와 계약'))
        out = m.interpret('상담 기록을 해외 AI로 요약하려면 무엇을 확인하나?', request=request)
        self.assertEqual(len(calls), 1)
        self.assertEqual(out['intent'], 'guide')
        self.assertEqual(out['issue_id'], 'ISS_TRANSFER')

    def test_unknown_case_retains_null_target(self):
        raw = dict(intent='case_outcome', requested_parts=['outcome'],
                   doc_id=None, req='R06', issue_id=None,
                   search_query='퍼플렉시티 국외이전 처분', alternate_query=None)
        out = m.interpret('퍼플렉시티 처분은?', request=lambda _: json.dumps(raw))
        self.assertIsNone(out['doc_id'])
        self.assertEqual(out['intent'], 'case_outcome')

    def test_no_duplicate_alternate(self):
        raw = dict(intent='general', requested_parts=[], doc_id=None,
                   req=None, issue_id=None, search_query='데이터 삭제',
                   alternate_query='  데이터  삭제  ')
        out = m.interpret('데이터 삭제?', request=lambda _: json.dumps(raw))
        self.assertIsNone(out['alternate_query'])

    def test_invalid_document_not_fabricated(self):
        raw = dict(intent='case_outcome', requested_parts=['outcome'],
                   doc_id='DEC_999', req=None, issue_id=None,
                   search_query='처분', alternate_query=None)
        with self.assertRaises(ValueError):
            m.interpret('처분?', request=lambda _: json.dumps(raw))

class TestRouteConnection(unittest.TestCase):
    def test_default_services_has_interpreter(self):
        from src.agent.graph import default_services
        self.assertIs(default_services().plan_llm, m.interpret)

    def test_model_null_does_not_inherit_rule_target(self):
        from src.agent.graph import make_plan
        raw = dict(intent='case_outcome', requested_parts=['outcome'],
                   doc_id=None, req='R06', issue_id=None,
                   search_query='퍼플렉시티 국외이전 처분', alternate_query=None)
        plan = make_plan({'question': '딥시크가 아닌 퍼플렉시티 처분은?'}, lambda _: raw)
        self.assertIsNone(plan['doc_id'])
        self.assertEqual(plan['intent'], 'case_outcome')

    def test_unknown_case_does_not_send_invalid_graph_params(self):
        from src.agent.search import _strategy
        decision = _strategy({'task': 'initial', 'results': [],
            'plan': {'intent': 'case_outcome', 'doc_id': None,
                     'search_query': '퍼플렉시티 처분'}})
        self.assertEqual(decision['mode'], 'vector')

class TestRequirementResolution(unittest.TestCase):
    def test_verified_unique_requirement(self):
        self.assertEqual(m.resolve_case_requirement('DEC_001', 'ISS_TRANSFER', None), 'R06')
        self.assertEqual(m.resolve_case_requirement('DEC_001', 'ISS_AI', None), 'R11')

    def test_multiple_or_conflicting_requirements_are_not_guessed(self):
        self.assertIsNone(m.resolve_case_requirement('DEC_001', None, None))
        self.assertIsNone(m.resolve_case_requirement('DEC_001', 'ISS_TRANSFER', 'R11'))

    def test_plan_uses_verified_requirement(self):
        from src.agent.graph import make_plan
        raw = dict(intent='case_compare', requested_parts=['outcome'],
                   doc_id='DEC_001', issue_id='ISS_TRANSFER', req=None,
                   search_query='관련 사례 처분', alternate_query=None)
        plan = make_plan({'question': '다른 사례 처분'}, lambda _: raw)
        self.assertEqual((plan['intent'], plan['req']), ('case_compare', 'R06'))
