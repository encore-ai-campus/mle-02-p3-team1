import unittest
from eval import run_eval as r


class TestRagasEval(unittest.TestCase):
    def test_vector_route_preserves_intent(self):
        state = {'question': '사례 처분', 'task': 'initial',
                 'plan': {'intent': 'case_compare', 'doc_id': 'DEC_001'},
                 'results': []}

        def search(s):
            self.assertEqual(s['plan']['intent'], 'general')
            result = {'mode': 'vector', 'evidence': []}
            return {'plan': {**s['plan'], 'mode': 'vector'},
                    'result': result, 'results': [result]}

        out = r.vector_only(search, state)
        self.assertEqual(out['plan']['intent'], 'case_compare')
        self.assertEqual(out['plan']['doc_id'], 'DEC_001')
        self.assertEqual(state['plan']['intent'], 'case_compare')
        self.assertEqual(out['result']['mode'], 'vector')

    def test_hold_and_control_not_scored(self):
        row = {'group': 'primary', 'status': 'hold',
               'answer': None, 'contexts': []}
        self.assertFalse(r.eligible(row))
        row.update(status='answered', answer='근거 있는 답', contexts=['근거'])
        self.assertTrue(r.eligible(row))
        row['group'] = 'control'
        self.assertFalse(r.eligible(row))

    def test_nan_and_unpaired_scores_excluded(self):
        rows = [
            {'question_id': 'EV01', 'system': 'vector', 'faithfulness': 0.4},
            {'question_id': 'EV01', 'system': 'graphrag', 'faithfulness': 0.8},
            {'question_id': 'EV02', 'system': 'vector', 'faithfulness': float('nan')},
            {'question_id': 'EV02', 'system': 'graphrag', 'faithfulness': 1.0},
        ]
        result = r.paired_summary(rows, 'faithfulness')
        self.assertEqual(result['matched'], 1)
        self.assertAlmostEqual(result['vector_mean'], 0.4)
        self.assertAlmostEqual(result['graphrag_mean'], 0.8)

class TestEvaluationIntegration(unittest.TestCase):
    def test_vector_only_two_rounds(self):
        from src.agent.search import SearchServices, build_search
        calls = []

        def vector(query):
            calls.append(query)
            return {'mode': 'vector', 'status': 'empty',
                    'evidence': [], 'paths': [], 'query': query,
                    'template': None, 'fallback': None, 'error_code': None}

        def graph(*args):
            self.fail('벡터 단독 평가에서 그래프 호출')

        search = build_search(SearchServices(vector_search=vector, graph_search=graph))
        state = {'question': '다른 사례의 처분', 'task': 'initial',
                 'plan': {'intent': 'case_compare', 'doc_id': 'DEC_001',
                          'req': 'R06', 'search_query': '최초 질의',
                          'alternate_query': '보완 질의'},
                 'results': [], 'trajectory': []}
        first = r.vector_only(search.invoke, state)
        second = r.vector_only(search.invoke, {**state, **first, 'task': 'supplement'})
        self.assertEqual(calls, ['최초 질의', '보완 질의'])
        self.assertEqual([x['mode'] for x in second['results']], ['vector', 'vector'])
        self.assertEqual(second['plan']['intent'], 'case_compare')
        self.assertEqual(second['plan']['doc_id'], 'DEC_001')
        self.assertEqual(second['plan']['req'], 'R06')
if __name__ == '__main__':
    unittest.main()