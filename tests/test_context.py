import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('context_builder', Path(__file__).resolve().parents[1] / 'scripts/context.py')
ctx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctx)

class ContextTest(unittest.TestCase):
    def test_registry(self):
        r, a, t, _ = ctx.validate()
        self.assertEqual((len(r), len(a), len(t)), (26, 12, 13))

    def test_task_specific(self):
        packet = ctx.render('DS-02')
        self.assertIn('REQ-CORE-001', packet)
        self.assertIn('REQ-INS-001', packet)
        self.assertIn('ADR-0006', packet)
        self.assertNotIn('REQ-PUB-002', packet)
        self.assertNotIn('REQ-LIT-001', packet)
        self.assertIn('not approval', packet)
        self.assertIn('Source fingerprints', packet)

    def test_publication_boundary(self):
        packet = ctx.render('DS-02')
        self.assertIn('governance/PUBLICATION_POLICY.md', packet)
        self.assertIn('private quota/budget logs', packet)
        self.assertIn('public-safe intent summaries', packet)

    def test_bad_task(self):
        with self.assertRaises(ValueError):
            ctx.render('BAD')

    def test_no_git(self):
        with patch.object(ctx, 'git', return_value=None):
            self.assertIsNone(ctx.snapshot()['head'])
            self.assertIn('unknown/uninitialized', ctx.render('DS-00'))

    def test_reference_failure(self):
        r,a,t,i = ctx.sources()
        t['DS-00']['requirements'].append('MISSING')
        with patch.object(ctx, 'sources', return_value=(r,a,t,i)):
            with self.assertRaisesRegex(ValueError, 'missing requirements'):
                ctx.validate()

    def test_dependency_cycle(self):
        r,a,t,i = ctx.sources()
        t['DS-01']['dependencies'] = ['DS-02']
        with patch.object(ctx, 'sources', return_value=(r,a,t,i)):
            with self.assertRaisesRegex(ValueError, 'dependency cycle'):
                ctx.validate()

    def test_unapproved_dependency(self):
        r,a,t,i = ctx.sources()
        t['DS-02']['status'] = 'ready'
        with patch.object(ctx, 'sources', return_value=(r,a,t,i)):
            with self.assertRaisesRegex(ValueError, 'unaccepted dependency'):
                ctx.validate()

    def test_source_escape(self):
        with self.assertRaises(ValueError):
            ctx.checked_path('../../etc/passwd')

if __name__ == '__main__':
    unittest.main()
