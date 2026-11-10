"""Regression checks for DATA/API schema drift and unknown-file reporting."""
import copy
import unittest

from pydantic import ValidationError

from check_api_contract import (
    DATA_MODELS, TARGET, DaySummary, ProfileReport, check_data_schemas,
    check_examples, check_runtime_routes, load, validate_data_nested, validator,
)


class DataApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(TARGET / 'API_CONTRACT.json')
        cls.examples = load(TARGET / 'EXAMPLES.json')['valid']

    def test_all_data_models_and_nested_types_are_checked_for_drift(self):
        names = {model.__name__ for model in DATA_MODELS}
        for model in DATA_MODELS:
            names.update(model.model_json_schema().get('$defs', {}))
        check_data_schemas(self.doc)
        for name in sorted(names):
            with self.subTest(schema=name):
                drifted = copy.deepcopy(self.doc)
                drifted['components']['schemas'][name]['description'] = 'schema drift'
                with self.assertRaisesRegex(AssertionError, 'DATA .*schema drift: ' + name):
                    check_data_schemas(drifted)

    def test_unknown_file_lists_survive_both_response_wrappers(self):
        for operation, field, model in (
            ('getJobSummary', 'day', DaySummary),
            ('validateProfile', 'report', ProfileReport),
        ):
            cases = [case for case in self.examples
                     if case.get('operation_id') == operation and case['part'] == 'response'
                     and case['status'] == '200']
            for expected in ([], ['20261006/notes.txt']):
                with self.subTest(operation=operation, unknown_files=expected):
                    if expected:
                        case = next(case for case in cases
                                    if case['body'][field].get('unknown_files') == expected)
                        payload = case['body'][field]
                    else:
                        case = next(case for case in self.examples
                                    if case.get('schema') == model.__name__ and case['part'] == 'data_model')
                        payload = case['body']
                    restored = model.model_validate(payload).model_dump(mode='json')
                    self.assertEqual(restored['unknown_files'], expected)
                    validator({'$ref': '#/components/schemas/' + model.__name__}, self.doc).validate(restored)
                    validate_data_nested(case['body'])

    def test_missing_unknown_file_list_keeps_data_default(self):
        for model, payload in (
            (DaySummary, {'date': '20261006', 'file_count': 0}),
            (ProfileReport, {'profile_version': 'demo-v1', 'can_proceed': False, 'log_types': []}),
        ):
            with self.subTest(model=model.__name__):
                self.assertEqual(model.model_validate(payload).unknown_files, [])
                validator({'$ref': '#/components/schemas/' + model.__name__}, self.doc).validate(payload)

    def test_nested_data_validation_rejects_malformed_unknown_files(self):
        for payload in (
            {'date': '20261006', 'file_count': 0},
            {'profile_version': 'demo-v1', 'can_proceed': False, 'log_types': []},
        ):
            for bad in ('20261006/notes.txt', [42], None):
                with self.subTest(payload=payload, unknown_files=bad):
                    with self.assertRaises(ValidationError):
                        validate_data_nested({'response': {**payload, 'unknown_files': bad}})

    def test_unavailable_root_is_an_error_and_never_a_zero_file_success(self):
        case = next(case for case in self.examples
                    if case['name'] == 'catalog-root-access-denied')
        self.assertEqual((case['operation_id'], case['status']), ('listCatalogFiles', '403'))
        self.assertEqual(case['body']['error']['code'], 'ROOT_ACCESS_DENIED')
        self.assertNotIn('day', case['body'])
        self.assertNotIn('total_files', case['body'])

    def test_all_success_error_and_negative_examples(self):
        operations = {operation['operationId']: operation
                      for methods in self.doc['paths'].values() for operation in methods.values()}
        check_examples(self.doc, operations)

    def test_implementation_markers_must_match_real_routes(self):
        check_runtime_routes(self.doc)
        for path, method, state in (('/health', 'get', 'planned'), ('/normal-baselines', 'post', 'planned')):
            with self.subTest(path=path, state=state):
                changed = copy.deepcopy(self.doc)
                changed['paths'][path][method]['x-implementation'] = state
                with self.assertRaisesRegex(AssertionError, 'Runtime routes'):
                    check_runtime_routes(changed)

    def test_runtime_settings_constraints_must_match_published_dtos(self):
        for name in ('Settings', 'ModuleConfig', 'RootConfig', 'Policy'):
            with self.subTest(schema=name):
                changed = copy.deepcopy(self.doc)
                changed['components']['schemas'][name]['additionalProperties'] = True
                with self.assertRaisesRegex(AssertionError, 'Runtime settings schema drift: ' + name):
                    check_runtime_routes(changed)

    def test_runtime_catalog_constraints_must_match_published_dtos(self):
        for name in ('AccessCheck','PathTemplateRequest','PathTemplateResult','PageInfo','DateItem','DateItemPage','LogFilePage'):
            with self.subTest(schema=name):
                changed = copy.deepcopy(self.doc)
                changed['components']['schemas'][name]['additionalProperties'] = True
                with self.assertRaisesRegex(AssertionError, 'Runtime catalog schema drift: ' + name):
                    check_runtime_routes(changed)

    def test_catalog_source_values_and_default_must_match_runtime(self):
        for key, value in [('enum', ['module']), ('default', 'alarm')]:
            with self.subTest(constraint=key):
                changed = copy.deepcopy(self.doc)
                parameter = next(p for p in changed['paths']['/modules/files']['get']['parameters'] if p['name'] == 'source')
                parameter['schema'][key] = value
                with self.assertRaisesRegex(AssertionError, 'Runtime catalog source drift'):
                    check_runtime_routes(changed)

    def test_runtime_profile_constraints_must_match_published_dtos(self):
        for name in ('Selection','ProfileSummary','ProfileSummaryPage','ProfileRecord','ProfileValidation','ProfileValidationRequest','ProfileDraftWrite','ProfileCreate','SampleFile','SampleSelection','ProfileProposalRequest'):
            with self.subTest(schema=name):
                changed=copy.deepcopy(self.doc)
                changed['components']['schemas'][name]['additionalProperties']=True
                with self.assertRaisesRegex(AssertionError,'Runtime profile schema drift: '+name):
                    check_runtime_routes(changed)

    def test_profile_edit_responses_keep_etag_headers(self):
        changed=copy.deepcopy(self.doc)
        del changed['paths']['/profiles/validate']['post']['responses']['200']['headers']['ETag']
        with self.assertRaisesRegex(AssertionError,'Runtime profile response headers drift'):
            check_runtime_routes(changed)

    def test_proposal_response_keeps_location_and_etag(self):
        changed=copy.deepcopy(self.doc)
        del changed['paths']['/profiles/proposals']['post']['responses']['201']['headers']['Location']
        with self.assertRaisesRegex(AssertionError,'Runtime profile response headers drift'):
            check_runtime_routes(changed)

    def test_job_dtos_and_admission_location_cannot_drift(self):
        for name in ('BaselineChoice','JobCreate','JobProgress','JobFile','JobFilePage'):
            changed=copy.deepcopy(self.doc)
            changed['components']['schemas'][name]['additionalProperties']=True
            with self.assertRaisesRegex(AssertionError,'Runtime job schema drift: '+name):
                check_runtime_routes(changed)
        changed=copy.deepcopy(self.doc)
        del changed['paths']['/jobs']['post']['responses']['202']['headers']['Location']
        with self.assertRaisesRegex(AssertionError,'Runtime job Location drift'):
            check_runtime_routes(changed)

    def test_evidence_dtos_and_context_limits_cannot_drift(self):
        for name in ('EventRecord','EventLink','EventDetail','SourceLine','SourceExcerpt'):
            changed=copy.deepcopy(self.doc)
            changed['components']['schemas'][name]['additionalProperties']=True
            with self.assertRaisesRegex(AssertionError,'Runtime evidence schema drift: '+name):
                check_runtime_routes(changed)
        changed=copy.deepcopy(self.doc)
        query=next(p for p in changed['paths']['/jobs/{job_id}/source']['get']['parameters'] if p['name']=='before')
        query['schema']['maximum']=16
        with self.assertRaisesRegex(AssertionError,'Runtime evidence context drift'):
            check_runtime_routes(changed)


if __name__ == '__main__':
    unittest.main()
