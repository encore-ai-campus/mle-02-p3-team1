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