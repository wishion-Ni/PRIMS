import contextlib
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('context_builder', Path(__file__).resolve().parents[1] / 'scripts/context.py')
ctx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctx)
H = 'a' * 40
J = 'b' * 40


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.addCleanup(patch.stopall)
        patch.object(ctx, 'ROOT', self.root).start()
        patch.object(ctx, 'git', return_value=None).start()
        self.req = [{'id':'R1','source':'I01','topic':'core','responsible_task':'A'}]
        self.adr = [{'id':'D1','status':'accepted','responsible_task':'A'}]
        def task(key, deps, state='proposed'):
            return {'id':key,'title':key,'status':state,'applicability':'current','dependencies':deps,
                    'requirements':['R1'],'decisions':['D1'],'acceptance':['design'],'owner':'owner',
                    'attempt':key+'-01','baseline':H,'blockers':[],'evidence':[],'next_action':'review',
                    'design_sources':[{'path':'scope.md','load':'required','purpose':'scope'},
                                      {'path':'detail.md','load':'reference','purpose':'details','scenarios':['S01']}]}
        a = task('A', [], 'accepted')
        a['evidence'] = [{'kind':'owner_scope_acceptance','reviewed_head':H,'decision':'approved'}]
        a['acceptance_record'] = {'reviewed_head':H,'integrated_head':J,'approval_kind':'owner_scope_acceptance'}
        self.tasks = [a, task('B',['A'],'review'), task('C',[],'ready'), task('D',['B'])]
        self.tasks[2]['phase_prerequisites'] = {'final_r1_plan':{'tasks':['B'],'decisions':['D1']}}
        self.index = {'mandatory_sources':['policy.md'],'history_source':'intent.md','topic_sources':{'core':[]}}
        self.write('policy.md','policy')
        self.write('intent.md','## I01 intent\n')
        self.write('scope.md','required scope')
        self.write('detail.md','S01 optional details')
        self.save()

    def write(self, path, value):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value, encoding='utf-8')

    def save(self):
        for path, value in [('governance/requirements.json',self.req),('architecture/decisions/registry.json',self.adr),
                            ('tasks/registry.json',self.tasks),('context/index.json',self.index)]:
            self.write(path,json.dumps(value))

    def holds(self, key, phase=None):
        _, a, t, _ = ctx.validate(key, phase)
        return ctx.prerequisites(key,t,a,phase)

    def test_registry_and_growth(self):
        ctx.validate()
        new = copy.deepcopy(self.tasks[2])
        new['id'] = 'NEW'
        self.tasks.append(new)
        self.save()
        ctx.validate()

    def test_reopen_upstream(self):
        self.tasks[0]['status'] = 'revision'
        self.save()
        ctx.validate()
        self.assertTrue(self.holds('B'))
        self.assertTrue(self.holds('D'))
        self.assertFalse(self.holds('C'))
        self.assertIn('Current prerequisite holds',ctx.render('B'))
        self.assertEqual(self.tasks[0]['acceptance_record']['reviewed_head'],H)

    def test_historical_acceptance_preserved(self):
        self.tasks[1]['status'] = 'accepted'
        self.tasks[1]['evidence'] = copy.deepcopy(self.tasks[0]['evidence'])
        self.tasks[1]['acceptance_record'] = copy.deepcopy(self.tasks[0]['acceptance_record'])
        self.tasks[0]['applicability'] = 'review_required'
        self.save()
        ctx.validate()
        self.assertTrue(self.holds('D'))

    def test_active_claim(self):
        self.tasks[1]['owner'] = None
        self.save()
        with self.assertRaisesRegex(ValueError,'missing active claim'):
            ctx.validate()
        self.assertIn('required scope',ctx.render('C'))

    def test_false_acceptance(self):
        self.tasks[1]['status'] = 'accepted'
        self.tasks[1]['evidence'] = [{}]
        self.save()
        with self.assertRaisesRegex(ValueError,'invalid acceptance'):
            ctx.validate()

    def test_acceptance_blocker(self):
        self.tasks[0]['blockers'] = ['P1']
        self.save()
        with self.assertRaisesRegex(ValueError,'unresolved blockers'):
            ctx.validate()

    def test_bad_approval_binding(self):
        self.tasks[0]['acceptance_record']['reviewed_head'] = J
        self.save()
        with self.assertRaisesRegex(ValueError,'invalid acceptance'):
            ctx.validate()

    def test_phase_separate_from_exploration(self):
        self.assertFalse(self.holds('C'))
        self.assertTrue(self.holds('C','final_r1_plan'))
        self.tasks[1]['status'] = 'accepted'
        self.tasks[1]['evidence'] = copy.deepcopy(self.tasks[0]['evidence'])
        self.tasks[1]['acceptance_record'] = copy.deepcopy(self.tasks[0]['acceptance_record'])
        self.save()
        self.assertFalse(self.holds('C','final_r1_plan'))

    def test_phase_decision(self):
        self.adr[0]['status'] = 'candidate'
        self.save()
        self.assertTrue(any('decision not accepted' in x for x in self.holds('C','final_r1_plan')))

    def test_phase_cycle(self):
        self.tasks[2]['phase_prerequisites']['final_r1_plan']['tasks'] = ['D']
        self.tasks[1]['dependencies'].append('C')
        self.save()
        with self.assertRaisesRegex(ValueError,'phase dependency check'):
            ctx.validate()

    def test_dependency_cycle(self):
        self.tasks[0]['dependencies'] = ['D']
        self.save()
        with self.assertRaisesRegex(ValueError,'dependency cycle'):
            ctx.validate()

    def test_reference_failure(self):
        self.tasks[1]['requirements'].append('MISSING')
        self.save()
        with self.assertRaisesRegex(ValueError,'missing requirements'):
            ctx.validate()
        self.assertIn('required scope',ctx.render('C'))

    def test_missing_source(self):
        self.tasks[1]['design_sources'].append({'path':'missing.md','purpose':'missing'})
        self.save()
        with self.assertRaisesRegex(ValueError,'missing source'):
            ctx.render('B')
        self.assertIn('required scope',ctx.render('C'))

    def test_source_escape(self):
        for path in ('../../etc/passwd','/etc/passwd','C:/foo','a/../scope.md','C:\\foo'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                ctx.checked_path(path)

    def test_bad_selector(self):
        self.tasks[1]['design_sources'][1]['scenarios'] = ['S99']
        self.save()
        with self.assertRaisesRegex(ValueError,'missing scenario selector'):
            ctx.render('B')

    def test_duplicate_source(self):
        self.tasks[1]['design_sources'].append(copy.deepcopy(self.tasks[1]['design_sources'][0]))
        self.save()
        with self.assertRaisesRegex(ValueError,'duplicate design source'):
            ctx.validate()

    def test_source_manifest(self):
        packet = ctx.render('B')
        self.assertIn('required scope',packet)
        self.assertNotIn('S01 optional details',packet)
        digest = hashlib.sha256((self.root/'detail.md').read_bytes()).hexdigest()
        self.assertIn(digest,packet)
        self.assertIn('not approval',packet)
        self.assertIn('unknown/uninitialized',packet)
        self.write('detail.md','S01 changed')
        self.assertNotIn(digest,ctx.render('B'))

    def test_diagnostic_invalid(self):
        self.tasks[1]['requirements'].append('MISSING')
        self.save()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ctx.status(),0)
        self.assertIn('INVALID; diagnostic only',out.getvalue())
        self.assertIn('C\tready',out.getvalue())

    def test_diagnostic_bad_json(self):
        self.write('tasks/registry.json','[')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ctx.status(),1)
        self.assertIn('Task registry unreadable',out.getvalue())

    def test_duplicate_identity(self):
        self.tasks.append(copy.deepcopy(self.tasks[0]))
        self.save()
        with self.assertRaisesRegex(ValueError,'duplicate task'):
            ctx.render('C')

    def test_owner_mapping(self):
        self.req[0]['responsible_task'] = 'missing'
        self.save()
        with self.assertRaisesRegex(ValueError,'unassigned requirement owner'):
            ctx.validate()

    def test_historical_acceptance_with_new_hold(self):
        self.tasks[0]['applicability'] = 'review_required'
        self.tasks[0]['blockers'] = ['new P1 after historical acceptance']
        self.save()
        ctx.validate()
        self.assertTrue(self.holds('B'))
        self.assertIn('required scope',ctx.render('C'))

    def test_phase_target_malformed(self):
        self.tasks[1]['status'] = 'accepted'
        self.tasks[1]['evidence'] = [{}]
        self.save()
        self.assertFalse(self.holds('C'))
        self.assertIn('phase validation failed',ctx.render('C'))
        with self.assertRaisesRegex(ValueError,'invalid acceptance'):
            self.holds('C','final_r1_plan')

    def test_phase_to_phase_cycle(self):
        self.tasks[1]['phase_prerequisites'] = {'later':{'tasks':['C'],'decisions':['D1']}}
        self.save()
        self.assertFalse(self.holds('C'))
        with self.assertRaisesRegex(ValueError,'dependency cycle'):
            self.holds('C','final_r1_plan')

    def test_inherited_required_source(self):
        self.write('inherited.md','upstream required constraint')
        self.tasks[0]['design_sources'].append({'path':'inherited.md','purpose':'core','load':'required'})
        self.save()
        self.assertIn('upstream required constraint',ctx.render('B'))
        self.assertNotIn('upstream required constraint',ctx.render('C'))

    def test_unrelated_reference_does_not_block(self):
        self.tasks[0]['design_sources'].append({'path':'missing.md','purpose':'not required by B','load':'reference'})
        self.save()
        self.assertIn('required scope',ctx.render('B'))
        with self.assertRaisesRegex(ValueError,'missing source'):
            ctx.validate()

    def test_git_metadata_excluded(self):
        self.write('.git/config','not a context source')
        with self.assertRaisesRegex(ValueError,'unsafe'):
            ctx.checked_path('.git/config')

    def test_bad_task(self):
        with self.assertRaisesRegex(ValueError,'unknown task'):
            ctx.render('BAD')


class RepositorySmoke(unittest.TestCase):
    def test_actual_repository(self):
        req, adr, tasks, _ = ctx.validate()
        self.assertTrue(req and adr and tasks)
        for key in tasks:
            packet = ctx.render(key)
            self.assertIn('Source fingerprints', packet)
            self.assertIn('not approval', packet)


if __name__ == '__main__':
    unittest.main()
