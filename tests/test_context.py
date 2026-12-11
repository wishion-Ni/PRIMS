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


def git_blob_oid(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def packet_section(packet, title):
    marker = f'## {title}\n'
    start = packet.index(marker) + len(marker)
    end = packet.find('\n\n## ', start)
    return packet[start:end if end >= 0 else len(packet)]


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.addCleanup(patch.stopall)
        patch.object(ctx, 'ROOT', self.root).start()
        patch.object(ctx, 'git', return_value=None).start()
        patch.object(ctx, 'git_bytes', return_value=None).start()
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

    def test_existing_packet_fields_preserved(self):
        packet = ctx.render('B')
        self.assertEqual(set(json.loads(packet_section(packet,'Snapshot'))),
                         {'head','branch','working_tree','remote_freshness'})
        fingerprints = json.loads(packet_section(packet,'Source fingerprints'))
        manifest = json.loads(packet_section(packet,'Design source manifest'))
        evidence = json.loads(packet_section(packet,'Committed source evidence'))
        self.assertEqual(fingerprints['detail.md'],
                         hashlib.sha256((self.root/'detail.md').read_bytes()).hexdigest())
        self.assertTrue(manifest)
        for entry in manifest:
            self.assertIn('sha256',entry)
            self.assertIn('included',entry)
            self.assertEqual(entry['sha256'],
                             hashlib.sha256((self.root/entry['path']).read_bytes()).hexdigest())
            self.assertEqual(evidence['sources'][entry['path']]['checkout_sha256'],entry['sha256'])
        self.assertIn('## Source: scope.md',packet)
        self.assertNotIn('## Source: detail.md',packet)
        for heading in ('Snapshot','Source fingerprints','Committed source evidence',
                        'Current prerequisite holds','Phase prerequisite holds','Current task',
                        'Dependencies','Required requirements','Relevant decisions',
                        'Design source manifest','On-demand provenance'):
            self.assertIn(f'## {heading}',packet)

    def test_committed_evidence_unavailable(self):
        packet = ctx.render('B')
        fingerprints = json.loads(packet_section(packet,'Source fingerprints'))
        evidence = json.loads(packet_section(packet,'Committed source evidence'))
        self.assertIsNone(evidence['pinned_revision'])
        self.assertIsNone(evidence['observed_revision'])
        self.assertEqual(evidence['revision_ref'],'HEAD')
        self.assertEqual(evidence['git_evidence'],'unavailable')
        self.assertTrue(evidence['sources'])
        for name,item in evidence['sources'].items():
            self.assertEqual(item['git_state'],'unavailable')
            self.assertEqual(item['representation'],'not_compared')
            self.assertIsNone(item['blob_oid'])
            self.assertIsNone(item['committed_sha256'])
            self.assertEqual(item['checkout_sha256'],fingerprints[name])

    def test_snapshot_mismatch_fails_closed(self):
        mismatched = {'head':J,'branch':'other','working_tree':'clean','remote_freshness':'not_checked'}
        with (patch.object(ctx,'resolve_revision',return_value=H),
              patch.object(ctx,'snapshot',return_value=mismatched)):
            with self.assertRaisesRegex(ValueError,'snapshot revision mismatch'):
                ctx.render('B')

    def test_revision_drift_fails_closed(self):
        snap = {'head':H,'branch':'other','working_tree':'clean','remote_freshness':'not_checked'}
        unstable = {'pinned_revision':H,'observed_revision':J,'git_evidence':'unstable','sources':{}}
        with (patch.object(ctx,'resolve_revision',return_value=H),
              patch.object(ctx,'snapshot',return_value=snap),
              patch.object(ctx,'committed_evidence',return_value=unstable)):
            with self.assertRaisesRegex(ValueError,'revision changed or could not be confirmed'):
                ctx.render('B')

    def test_render_binds_one_revision_to_snapshot_and_evidence(self):
        seen = {}
        def fake_snapshot(revision):
            seen['snapshot'] = revision
            return {'head':revision,'branch':'x','working_tree':'clean','remote_freshness':'not_checked'}
        def fake_evidence(names,data,revision):
            seen['evidence'] = revision
            return {'pinned_revision':revision,'observed_revision':revision,
                    'git_evidence':'available','sources':{}}
        with (patch.object(ctx,'resolve_revision',return_value=H) as resolver,
              patch.object(ctx,'snapshot',side_effect=fake_snapshot),
              patch.object(ctx,'committed_evidence',side_effect=fake_evidence)):
            ctx.render('B')
        self.assertEqual(seen, {'snapshot':H,'evidence':H})
        self.assertEqual(resolver.call_count,1)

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


class FakeGit:
    """Deterministic binary Git double; no repository or configuration is touched."""

    def __init__(self, blobs, head='c' * 40, heads=None, tree=True, cat_fail=(), tree_oid=None):
        self.blobs = dict(blobs)
        self.head = head
        self.heads = None if heads is None else list(heads)
        self.tree = tree
        self.cat_fail = set(cat_fail)
        self.calls = []
        self.rev_parse_calls = 0
        self.oids = {name: git_blob_oid(raw) for name, raw in self.blobs.items()}
        self.tree_oids = dict(self.oids)
        self.tree_oids.update(tree_oid or {})

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        if args[:3] == ('rev-parse', '--verify', 'HEAD'):
            value = self.head
            if self.heads is not None:
                value = self.heads[min(self.rev_parse_calls, len(self.heads) - 1)]
                self.rev_parse_calls += 1
            return None if value is None else (value + '\n').encode('ascii')
        if args[:3] == ('ls-tree', '-r', '-z') and len(args) == 4:
            if not self.tree:
                return None
            return b''.join(b'100644 blob ' + self.tree_oids[name].encode('ascii') + b'\t' +
                            name.encode('utf-8') + b'\0' for name in sorted(self.tree_oids))
        if args[:2] == ('cat-file', '--batch'):
            out = []
            for line in (kwargs.get('stdin') or b'').splitlines():
                oid = line.decode('ascii')
                name = next((n for n, current in self.tree_oids.items() if current == oid), None)
                if name is None or name in self.cat_fail:
                    out.append(oid.encode('ascii') + b' missing\n')
                    continue
                raw = self.blobs[name]
                out.append(oid.encode('ascii') + b' blob ' + str(len(raw)).encode('ascii') +
                           b'\n' + raw + b'\n')
            return b''.join(out)
        return None


class CommittedEvidenceTest(unittest.TestCase):
    def evidence(self, blobs, checkout, names=None, **kwargs):
        fake = FakeGit(blobs, **kwargs)
        with patch.object(ctx, 'git_bytes', side_effect=fake):
            return ctx.committed_evidence(
                list(names if names is not None else set(blobs) | set(checkout)), dict(checkout))

    def test_lf_crlf_checkout_representation(self):
        pairs = [
            (b'alpha\nbeta\n', b'alpha\r\nbeta\r\n', 'crlf_only'),
            (b'alpha\r\nbeta\r\n', b'alpha\nbeta\n', 'crlf_only'),
            (b'alpha\nbeta\n', b'alpha\nbeta\n', 'identical'),
        ]
        for committed, checkout, expected in pairs:
            with self.subTest(committed=committed, checkout=checkout):
                item = self.evidence({'a.md': committed}, {'a.md': checkout})['sources']['a.md']
                self.assertEqual(item['git_state'], 'tracked')
                self.assertTrue(item['blob_oid_verified'])
                self.assertEqual(item['committed_sha256'], hashlib.sha256(committed).hexdigest())
                self.assertEqual(item['checkout_sha256'], hashlib.sha256(checkout).hexdigest())
                self.assertEqual(item['representation'], expected)
                if expected == 'identical':
                    self.assertEqual(item['committed_sha256'], item['checkout_sha256'])
                else:
                    self.assertNotEqual(item['committed_sha256'], item['checkout_sha256'])

    def test_genuine_content_modification(self):
        committed, checkout = b'alpha\n', b'beta\n'
        item = self.evidence({'a.md': committed}, {'a.md': checkout})['sources']['a.md']
        self.assertEqual(item['representation'], 'content_modified')
        self.assertEqual(item['committed_sha256'], hashlib.sha256(committed).hexdigest())
        self.assertEqual(item['checkout_sha256'], hashlib.sha256(checkout).hexdigest())
        self.assertNotEqual(item['committed_sha256'], item['checkout_sha256'])

    def test_binary_difference_is_not_normalized(self):
        committed, checkout = b'\x00alpha\r\n', b'\x00alpha\n'
        item = self.evidence({'a.bin': committed}, {'a.bin': checkout})['sources']['a.bin']
        self.assertEqual(item['representation'], 'content_modified')
        self.assertEqual(item['committed_sha256'], hashlib.sha256(committed).hexdigest())
        self.assertEqual(item['checkout_sha256'], hashlib.sha256(checkout).hexdigest())

    def test_untracked_source(self):
        item = self.evidence({}, {'new.md': b'new\n'})['sources']['new.md']
        self.assertEqual(item['git_state'], 'untracked')
        self.assertIsNone(item['blob_oid'])
        self.assertIsNone(item['committed_sha256'])
        self.assertEqual(item['checkout_sha256'], hashlib.sha256(b'new\n').hexdigest())
        self.assertEqual(item['representation'], 'not_compared')

    def test_missing_source(self):
        item = self.evidence({'gone.md': b'old\n'}, {}, names=['gone.md'])['sources']['gone.md']
        self.assertEqual(item['git_state'], 'missing')
        self.assertEqual(item['committed_sha256'], hashlib.sha256(b'old\n').hexdigest())
        self.assertIsNone(item['checkout_sha256'])
        self.assertEqual(item['representation'], 'not_compared')

    def test_unavailable_git_evidence(self):
        result = self.evidence({'a.md': b'a\n'}, {'a.md': b'a\n'}, head=None)
        self.assertIsNone(result['pinned_revision'])
        self.assertEqual(result['git_evidence'], 'unavailable')
        item = result['sources']['a.md']
        self.assertEqual(item['git_state'], 'unavailable')
        self.assertEqual(item['checkout_sha256'], hashlib.sha256(b'a\n').hexdigest())

    def test_unavailable_tree_evidence(self):
        result = self.evidence({'a.md': b'a\n'}, {'a.md': b'a\n'}, tree=False)
        self.assertIsNotNone(result['pinned_revision'])
        self.assertEqual(result['git_evidence'], 'unavailable')
        self.assertEqual(result['sources']['a.md']['git_state'], 'unavailable')

    def test_unavailable_blob_evidence(self):
        result = self.evidence({'a.md': b'a\n', 'b.md': b'b\n'},
                               {'a.md': b'a\n', 'b.md': b'b\n'}, cat_fail={'a.md'})
        self.assertEqual(result['git_evidence'], 'available')
        self.assertEqual(result['sources']['a.md']['git_state'], 'unavailable')
        self.assertIsNotNone(result['sources']['a.md']['blob_oid'])
        self.assertIsNone(result['sources']['a.md']['committed_sha256'])
        self.assertEqual(result['sources']['b.md']['git_state'], 'tracked')
        self.assertEqual(result['sources']['b.md']['representation'], 'identical')

    def test_blob_oid_mismatch_is_unavailable(self):
        result = self.evidence({'a.md': b'a\n'}, {'a.md': b'a\n'}, tree_oid={'a.md': 'd' * 40})
        item = result['sources']['a.md']
        self.assertEqual(item['git_state'], 'unavailable')
        self.assertEqual(item['blob_oid'], 'd' * 40)
        self.assertFalse(item['blob_oid_verified'])
        self.assertIsNone(item['committed_sha256'])

    def test_head_change_between_git_calls_uses_pinned_revision(self):
        pinned, moved, raw = 'a' * 40, 'b' * 40, b'alpha\n'
        fake = FakeGit({'a.md': raw}, heads=[pinned, moved])
        with patch.object(ctx, 'git_bytes', side_effect=fake):
            result = ctx.committed_evidence(['a.md'], {'a.md': raw})
        self.assertEqual(result['pinned_revision'], pinned)
        self.assertEqual(result['observed_revision'], moved)
        self.assertEqual(result['git_evidence'], 'unstable')
        item = result['sources']['a.md']
        self.assertTrue(item['blob_oid_verified'])
        self.assertEqual(item['committed_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(item['representation'], 'identical')
        self.assertIn(('ls-tree', '-r', '-z', pinned), fake.calls)
        self.assertNotIn(('ls-tree', '-r', '-z', 'HEAD'), fake.calls)

    def test_committed_tree_rejects_symbolic_revision(self):
        with patch.object(ctx, 'git_bytes', return_value=b'') as fake:
            self.assertIsNone(ctx.committed_tree('HEAD'))
        fake.assert_not_called()


class BatchParserTest(unittest.TestCase):
    oid = 'a' * 40

    def parse(self, raw, oids=None):
        with patch.object(ctx, 'git_bytes', return_value=raw):
            return ctx.committed_blobs(oids or [self.oid])

    def test_valid_record(self):
        raw = self.oid.encode('ascii') + b' blob 3\nabc\n'
        self.assertEqual(self.parse(raw), {self.oid: b'abc'})

    def test_multiple_records_and_termination(self):
        second = 'b' * 40
        raw = (self.oid.encode('ascii') + b' blob 3\nabc\n' +
               second.encode('ascii') + b' blob 0\n\n')
        self.assertEqual(self.parse(raw, [self.oid, second]),
                         {self.oid: b'abc', second: b''})

    def test_header_identity_mismatch(self):
        raw = ('b' * 40).encode('ascii') + b' blob 3\nabc\n'
        self.assertIsNone(self.parse(raw))

    def test_wrong_object_type(self):
        raw = self.oid.encode('ascii') + b' tree 3\nabc\n'
        self.assertIsNone(self.parse(raw))

    def test_size_mismatch(self):
        raw = self.oid.encode('ascii') + b' blob 9\nabc\n'
        self.assertIsNone(self.parse(raw))

    def test_missing_record_termination(self):
        raw = self.oid.encode('ascii') + b' blob 3\nabc'
        self.assertIsNone(self.parse(raw))

    def test_missing_object_is_omitted(self):
        raw = self.oid.encode('ascii') + b' missing\n'
        self.assertEqual(self.parse(raw), {})


class PinnedCandidateTest(unittest.TestCase):
    projection = 'architecture/DS03_DS11_R1_IMPLEMENTATION_PROJECTION.md'

    def test_gi01_projection_reference_routing(self):
        _, _, tasks, _ = ctx.validate()
        routed = set()
        for key, task in tasks.items():
            for entry in task.get('design_sources', []):
                if entry['path'] == self.projection:
                    routed.add(key)
                    self.assertEqual(entry.get('load', 'reference'), 'reference')
        self.assertEqual(routed, {'DS-03','DS-04','DS-05','DS-07','DS-09','DS-10','DS-11','DS-12'})
        packet = ctx.render('DS-12')
        manifest = json.loads(packet_section(packet, 'Design source manifest'))
        entry = next(e for e in manifest if e['path'] == self.projection)
        self.assertFalse(entry['included'])
        self.assertNotIn(f'## Source: {self.projection}', packet)
        evidence = json.loads(packet_section(packet, 'Committed source evidence'))
        source = evidence['sources'][self.projection]
        self.assertEqual(evidence['git_evidence'], 'available')
        self.assertEqual(source['git_state'], 'tracked')
        self.assertTrue(source['blob_oid_verified'])
        self.assertRegex(source['blob_oid'], r'^[0-9a-f]{40}$')
        self.assertRegex(source['committed_sha256'], r'^[0-9a-f]{64}$')

    def test_adr_0010_visibility_and_ordinary_versus_phase_holds(self):
        _, adr, tasks, _ = ctx.validate()
        self.assertIn('ADR-0010', tasks['DS-12']['decisions'])

        # Isolated synthetic pre-acceptance state; never mutate the live registries.
        candidate_adr = copy.deepcopy(adr)
        candidate_tasks = copy.deepcopy(tasks)
        candidate_adr['ADR-0010']['status'] = 'candidate'
        candidate_tasks['DS-10']['status'] = 'proposed'
        candidate_tasks['DS-10']['blockers'] = ['synthetic pre-acceptance hold']
        self.assertEqual(ctx.prerequisites('DS-12', candidate_tasks, candidate_adr), [])
        candidate_phase = ctx.prerequisites('DS-12', candidate_tasks, candidate_adr, 'final_r1_plan')
        self.assertIn('decision not accepted: ADR-0010', candidate_phase)
        self.assertIn('dependency not currently applicable: DS-10', candidate_phase)

        # Live accepted state and live packet/readiness output.
        self.assertEqual(adr['ADR-0010']['status'], 'accepted')
        self.assertEqual(tasks['DS-10']['status'], 'accepted')
        self.assertEqual(ctx.prerequisites('DS-12', tasks, adr), [])
        self.assertEqual(ctx.prerequisites('DS-12', tasks, adr, 'final_r1_plan'), [])
        packet = ctx.render('DS-12')
        decisions = json.loads(packet_section(packet, 'Relevant decisions'))
        self.assertIn('ADR-0010', [d['id'] for d in decisions])
        self.assertEqual(json.loads(packet_section(packet, 'Current prerequisite holds')), [])
        holds = json.loads(packet_section(packet, 'Phase prerequisite holds'))
        self.assertEqual(holds['final_r1_plan'], [])

    def test_actual_repository_byte_evidence_is_consistent(self):
        packet = ctx.render('DS-12')
        snapshot = json.loads(packet_section(packet, 'Snapshot'))
        fingerprints = json.loads(packet_section(packet, 'Source fingerprints'))
        evidence = json.loads(packet_section(packet, 'Committed source evidence'))
        self.assertEqual(evidence['git_evidence'], 'available')
        revision = ctx.git_bytes('rev-parse', '--verify', 'HEAD').decode('ascii').strip()
        self.assertEqual(evidence['pinned_revision'], revision)
        self.assertEqual(evidence['observed_revision'], revision)
        self.assertEqual(snapshot['head'], revision)
        source = evidence['sources']['architecture/decisions/registry.json']
        self.assertEqual(source['git_state'], 'tracked')
        self.assertTrue(source['blob_oid_verified'])
        self.assertEqual(source['checkout_sha256'],
                         fingerprints['architecture/decisions/registry.json'])
        self.assertIn(source['representation'], {'identical', 'crlf_only'})
        if source['representation'] == 'identical':
            self.assertEqual(source['committed_sha256'], source['checkout_sha256'])
        else:
            self.assertNotEqual(source['committed_sha256'], source['checkout_sha256'])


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
