import unittest
from src.agent.verify import verify_claims


def evidence(eid, doc, retriever):
    quote = '원문 근거'
    return {'evidence_id': eid, 'doc_id': doc, 'retriever': retriever,
            'quote': quote, 'start': 0, 'end': len(quote)}


def claim(cid, eid, finding=None):
    return {'claim_id': cid, 'text': '점검 또는 설명',
            'finding_id': finding, 'measure_id': None,
            'evidence_ids': [eid], 'qualification': None, 'verdict': 'unchecked'}


class TestScopeVerification(unittest.TestCase):
    def test_unknown_case_cannot_be_answered_from_other_case(self):
        result = {'template': None, 'rows': [], 'missing': [],
                  'evidence': [evidence('V1', 'DEC_005', 'vector')]}
        plan = {'intent': 'case_outcome', 'doc_id': None,
                'requested_parts': ['outcome'], 'req': 'R06'}
        v = verify_claims('퍼플렉시티 처분은?', [claim('V1:general', 'V1')],
                          result, 1, plan=plan)
        self.assertEqual(v['status'], 'insufficient')
        self.assertEqual(v['allowed_claims'], [])

    def test_wrong_case_graph_claim_is_rejected(self):
        result = {'template': 'C4', 'rows': [], 'missing': [],
                  'evidence': [evidence('S1', 'DEC_005', 'graph')]}
        plan = {'intent': 'case_outcome', 'doc_id': 'DEC_004',
                'requested_parts': ['finding']}
        v = verify_claims('테무 지적 내용은?', [claim('DEC_005_F01:finding', 'S1', 'DEC_005_F01')],
                          result, 1, plan=plan)
        self.assertEqual(v['status'], 'insufficient')
        self.assertFalse(v['allowed_claims'])

    def test_supported_check_is_not_automatically_sufficient(self):
        result = {'template': 'C3', 'missing': [], 'rows': [
            {'issue': 'ISS_TRANSFER', 'req': 'R06', 'chk': 'CK06_01'}],
            'evidence': [evidence('S1', 'GUIDE_001', 'graph'),
                         evidence('V1', 'DEC_016', 'vector')]}
        plan = {'intent': 'guide', 'issue_id': 'ISS_TRANSFER',
                'req': 'R06', 'requested_parts': ['check']}
        v = verify_claims('국외이전 동의·고지 점검',
                          [claim('CK06_01:check', 'S1'), claim('V1:general', 'V1')],
                          result, 1, plan=plan)
        self.assertEqual(v['status'], 'partial')
        self.assertEqual(v['next_action'], 'research')
        self.assertIn('CK06_02', v['missing'])
        self.assertEqual(len(v['allowed_claims']), 1)

    def test_both_requested_checks_sufficient(self):
        result = {'template': 'C3', 'missing': [], 'rows': [
            {'issue': 'ISS_TRANSFER', 'req': 'R06', 'chk': cid}
            for cid in ('CK06_01', 'CK06_02')],
            'evidence': [evidence('S1', 'GUIDE_001', 'graph'),
                         evidence('S2', 'GUIDE_004', 'graph')]}
        plan = {'intent': 'guide', 'issue_id': 'ISS_TRANSFER',
                'req': 'R06', 'requested_parts': ['check']}
        v = verify_claims('국외이전 동의·고지 점검',
                          [claim('CK06_01:check', 'S1'), claim('CK06_02:check', 'S2')],
                          result, 1, plan=plan)
        self.assertEqual(v['status'], 'sufficient')
        self.assertEqual(len(v['allowed_claims']), 2)

class TestDirectEvidenceCoverage(unittest.TestCase):
    def test_existing_quote_does_not_imply_complete_comparison(self):
        e = evidence('G1', 'GUIDE_001', 'vector')
        e['quote'] = 'A 방식의 기본 설정을 확인합니다.'
        e['end'] = len(e['quote'])
        plan = {'intent': 'general', 'requested_parts': ['general'],
                'focus_terms': [['A 방식'], ['B 방식'], ['기본 설정']]}
        v = verify_claims('A와 B 방식의 기본 설정 비교', [claim('G1:general', 'G1')],
                          {'template': None, 'rows': [], 'missing': [], 'evidence': [e]},
                          1, plan=plan)
        self.assertEqual(v['status'], 'partial')
        self.assertEqual(v['next_action'], 'research')
        self.assertIn('requested:direct_evidence_2', v['missing'])

    def test_complete_comparison_terms_in_verified_evidence(self):
        e = evidence('G1', 'GUIDE_001', 'vector')
        e['quote'] = 'A 방식은 기본 설정 사용, B 방식은 기본 설정 해제.'
        e['end'] = len(e['quote'])
        plan = {'intent': 'general', 'requested_parts': ['general'],
                'focus_terms': [['A 방식'], ['B 방식'], ['기본 설정']]}
        v = verify_claims('A와 B 방식의 기본 설정 비교', [claim('G1:general', 'G1')],
                          {'template': None, 'rows': [], 'missing': [], 'evidence': [e]},
                          1, plan=plan)
        self.assertEqual(v['status'], 'sufficient')

    def test_preserves_comparison_subject_in_query(self):
        import json
        from src.agent.interpret import interpret
        raw = dict(intent='general', requested_parts=['general'], doc_id=None,
                   req=None, issue_id=None, search_query='A 방식 기본 설정', alternate_query=None,
                   focus_terms=[['A 방식'], ['B 방식'], ['기본 설정']])
        out = interpret('A 방식과 B 방식의 기본 설정 비교', request=lambda _: json.dumps(raw))
        self.assertIn('B 방식', out['search_query'])
        self.assertTrue(out['alternate_query'])


class TestChecklistFocusCoverage(unittest.TestCase):
    def test_verified_checklist_does_not_require_context_words_in_quotes(self):
        result = {'template': 'C3', 'missing': [], 'rows': [
            {'issue': 'ISS_TRANSFER', 'req': 'R06', 'chk': cid}
            for cid in ('CK06_01', 'CK06_02')],
            'evidence': [evidence('S1', 'GUIDE_001', 'graph'),
                         evidence('S2', 'GUIDE_004', 'graph')]}
        plan = {'intent': 'guide', 'issue_id': 'ISS_TRANSFER',
                'req': 'R06', 'requested_parts': ['check'],
                'focus_terms': [['상담 기록'], ['요약']]}
        v = verify_claims('상담 기록 요약 서비스 국외이전 점검',
                          [claim('CK06_01:check', 'S1'), claim('CK06_02:check', 'S2')],
                          result, 1, plan=plan)
        self.assertEqual(v['status'], 'sufficient')
        self.assertEqual(v['missing'], [])

    def test_missing_check_still_requires_research(self):
        result = {'template': 'C3', 'missing': [], 'rows': [
            {'issue': 'ISS_TRANSFER', 'req': 'R06', 'chk': 'CK06_01'}],
            'evidence': [evidence('S1', 'GUIDE_001', 'graph')]}
        plan = {'intent': 'guide', 'issue_id': 'ISS_TRANSFER',
                'req': 'R06', 'requested_parts': ['check'],
                'focus_terms': [['상담 기록'], ['요약']]}
        v = verify_claims('상담 기록 요약 서비스 국외이전 점검',
                          [claim('CK06_01:check', 'S1')], result, 1, plan=plan)
        self.assertEqual(v['status'], 'partial')
        self.assertEqual(v['next_action'], 'research')
        self.assertIn('CK06_02', v['missing'])


class TestMalformedFocusTerms(unittest.TestCase):
    def plan(self, question, intent, parts, issue, req, focus):
        import json
        from src.agent.interpret import interpret
        from src.agent.graph import make_plan
        raw = dict(intent=intent, requested_parts=parts, doc_id=None,
                   req=req, issue_id=issue, search_query='검색어',
                   alternate_query=None, focus_terms=focus)
        try:
            return make_plan({'question': question}, lambda q: interpret(q, lambda _: json.dumps(raw)))
        except ValueError as exc:
            self.fail(str(exc))

    def test_malformed_focus_does_not_block_checklist_search(self):
        q = '해외 업체와 재이전 계약 시 확인할 사항'
        p = self.plan(q, 'guide', ['check'], 'ISS_TRANSFER', 'R06', ['해외 업체', '재이전 계약'])
        self.assertIn(q, p['search_query'])
        self.assertEqual(p['intent'], 'guide')
        result = {'template': 'C3', 'missing': [], 'rows': [
            {'issue': 'ISS_TRANSFER', 'req': 'R06', 'chk': cid}
            for cid in ('CK06_01', 'CK06_02')],
            'evidence': [evidence('S1', 'GUIDE_001', 'graph'),
                         evidence('S2', 'GUIDE_004', 'graph')]}
        v = verify_claims(q, [claim('CK06_01:check', 'S1'), claim('CK06_02:check', 'S2')], result, 1, plan=p)
        self.assertEqual(v['status'], 'sufficient')

    def test_malformed_general_focus_does_not_claim_full_coverage(self):
        q = 'A 방식과 B 방식의 차이'
        p = self.plan(q, 'general', ['general'], None, None, {'wrong': 'shape'})
        self.assertIn(q, p['search_query'])
        self.assertTrue(p['focus_terms_unverified'])
        e = evidence('G1', 'GUIDE_001', 'vector')
        v = verify_claims(q, [claim('G1:general', 'G1')],
                          {'template': None, 'rows': [], 'missing': [], 'evidence': [e]}, 1, plan=p)
        self.assertEqual(v['status'], 'partial')
        self.assertIn('requested:focus_terms_unverified', v['missing'])
