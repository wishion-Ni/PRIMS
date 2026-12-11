#!/usr/bin/env python3
"""Read-only context, diagnostics and prerequisite checks; never execution authority."""
import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
STATES = {'proposed','ready','in_progress','review','revision','accepted','blocked','deferred','canceled'}
CLAIMED = {'in_progress','review','revision'}
APPLICABILITY = {'current','review_required','superseded'}
ERRORS = (ValueError, KeyError, OSError, TypeError, AttributeError)
_UNSET = object()


def checked_path(name):
    if not isinstance(name, str) or not name or '\\' in name:
        raise ValueError('invalid source path')
    rel = Path(name)
    if rel.is_absolute() or PureWindowsPath(name).drive or '..' in rel.parts:
        raise ValueError(f'unsafe source: {name}')
    root = ROOT.resolve()
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file() or '.git' in p.relative_to(root).parts:
        raise ValueError(f'unsafe or missing source: {name}')
    return p


def load(path):
    return json.loads(checked_path(path).read_text(encoding='utf-8'))


def unique(rows, label):
    result = {}
    for item in rows:
        key = item['id']
        if not isinstance(key, str) or not key or key in result:
            raise ValueError(f'invalid or duplicate {label}: {key}')
        result[key] = item
    return result


def sources():
    return (unique(load('governance/requirements.json'), 'requirement'),
            unique(load('architecture/decisions/registry.json'), 'decision'),
            unique(load('tasks/registry.json'), 'task'), load('context/index.json'))


def sha(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{40,64}', value) is not None


def closure(tasks, keys, include_phases=False):
    done, visiting = set(), set()
    def visit(key):
        if key in visiting:
            raise ValueError(f'dependency cycle: {key}')
        if key not in tasks:
            raise ValueError(f'missing dependencies reference: {key}')
        if key in done:
            return
        visiting.add(key)
        deps = list(tasks[key]['dependencies'])
        if include_phases:
            for spec in tasks[key].get('phase_prerequisites', {}).values():
                deps.extend(spec['tasks'])
        for dep in deps:
            visit(dep)
        visiting.remove(key)
        done.add(key)
    for key in keys:
        visit(key)
    return done


def refs(row, key, registry):
    values = row[key]
    if not isinstance(values, list) or len(values) != len(set(values)):
        raise ValueError(f'invalid or duplicate {key}: {row["id"]}')
    for ref in values:
        if ref not in registry:
            raise ValueError(f'missing {key} reference {ref}: {row["id"]}')


def design_sources(task, required_only=False):
    entries = task.get('design_sources', [])
    if required_only:
        entries = [e for e in entries if e.get('load') == 'required']
    seen = set()
    for entry in entries:
        name = entry['path']
        p = checked_path(name)
        if p in seen:
            raise ValueError(f'duplicate design source: {task["id"]}: {name}')
        seen.add(p)
        if entry.get('load', 'reference') not in {'required', 'reference'}:
            raise ValueError(f'invalid source load mode: {name}')
        if not isinstance(entry.get('purpose'), str) or not entry['purpose'].strip():
            raise ValueError(f'missing source purpose: {name}')
        selectors = entry.get('scenarios', [])
        if not isinstance(selectors, list) or any(not isinstance(s, str) or not re.fullmatch(r'[A-Z][0-9]{2,3}', s) for s in selectors):
            raise ValueError(f'invalid scenario selectors: {name}')
        if selectors:
            content = p.read_text(encoding='utf-8')
            if any(not re.search(r'\b' + s + r'\b', content) for s in selectors):
                raise ValueError(f'missing scenario selector: {name}')
    return entries


def validate(task_id=None, phase=None):
    return validate_records(*sources(), task_id=task_id, phase=phase)


def validate_records(req, adr, tasks, idx, task_id=None, phase=None):
    """Structural checks, globally or for a selected task's ordinary dependency closure.

    Historical acceptance is not current readiness. Phase readiness is checked separately.
    Registry parse/duplicate-ID errors remain global because authority is ambiguous.
    """
    if task_id is not None and task_id not in tasks:
        raise ValueError(f'unknown task: {task_id}')
    keys = closure(tasks, tasks if task_id is None else [task_id])
    if phase is not None:
        if task_id is None or phase not in tasks[task_id].get('phase_prerequisites', {}):
            raise ValueError(f'unknown phase: {task_id}: {phase}')
        keys.update(closure(tasks, [task_id], include_phases=True))
    intent = checked_path(idx['history_source']).read_text(encoding='utf-8')
    used_req = set(req) if task_id is None else {r for k in keys for r in tasks[k]['requirements']}
    used_adr = set(adr) if task_id is None else {a for k in keys for a in tasks[k]['decisions']}
    for k in sorted(keys):
        t = tasks[k]
        if t['status'] not in STATES or t.get('applicability', 'current') not in APPLICABILITY:
            raise ValueError(f'invalid state: {k}')
        for field, registry in [('requirements', req), ('decisions', adr), ('dependencies', tasks)]:
            refs(t, field, registry)
        if not t['acceptance'] or not isinstance(t['blockers'], list):
            raise ValueError(f'invalid acceptance or blockers: {k}')
        if t['status'] in CLAIMED and (not isinstance(t.get('owner'), str) or not t['owner'].strip()
                or not isinstance(t.get('attempt'), str) or not t['attempt'].strip() or not sha(t.get('baseline'))):
            raise ValueError(f'missing active claim: {k}')
        if t['status'] == 'accepted':
            a = t.get('acceptance_record', {})
            if ((t['blockers'] and t.get('applicability', 'current') == 'current') or not sha(a.get('reviewed_head')) or not sha(a.get('integrated_head'))
                    or not isinstance(a.get('approval_kind'), str) or not a['approval_kind']
                    or not any(isinstance(e, dict) and e.get('kind') == a['approval_kind']
                               and (e.get('reviewed_head') or e.get('reviewed_baseline')) == a['reviewed_head']
                               and isinstance(e.get('decision'), str) and e['decision'].strip()
                               for e in t.get('evidence', []))):
                raise ValueError(f'invalid acceptance evidence or unresolved blockers: {k}')
        phase_specs = t.get('phase_prerequisites', {}) if task_id is None or phase is not None else {}
        for phase_name, phase_spec in phase_specs.items():
            if not phase_name or not isinstance(phase_spec, dict):
                raise ValueError(f'invalid phase: {k}')
            for field, registry in [('tasks', tasks), ('decisions', adr)]:
                refs({'id': k, field: phase_spec[field]}, field, registry)
            if k in phase_spec['tasks']:
                raise ValueError(f'self phase prerequisite: {k}')
        design_sources(t, required_only=task_id is not None and k != task_id)
    if task_id is None or phase is not None:
        try:
            closure(tasks, keys, include_phases=True)
        except ValueError as exc:
            raise ValueError(f'phase dependency check: {exc}') from exc
    for rid in sorted(used_req):
        r = req[rid]
        for source in [r['source'], *r.get('additional_sources', [])]:
            if f'## {source} ' not in intent:
                raise ValueError(f'missing intent source: {rid}')
        if r.get('responsible_task') not in tasks or rid not in tasks[r['responsible_task']]['requirements']:
            raise ValueError(f'unassigned requirement owner: {rid}')
    for aid in sorted(used_adr):
        a = adr[aid]
        if a.get('responsible_task') not in tasks or aid not in tasks[a['responsible_task']]['decisions']:
            raise ValueError(f'unassigned decision owner: {aid}')
    if task_id is None:
        covered = {r for t in tasks.values() for r in t['requirements']}
        if set(req) - covered:
            raise ValueError(f'unmapped requirements: {sorted(set(req) - covered)}')
    names = idx['mandatory_sources'] + [idx['history_source']]
    if task_id is None:
        for values in idx['topic_sources'].values():
            names.extend(values)
    else:
        for topic in {req[r]['topic'] for r in tasks[task_id]['requirements']}:
            names.extend(idx['topic_sources'].get(topic, []))
    for name in names:
        checked_path(name)
    return req, adr, tasks, idx


def prerequisites(task_id, tasks, adr, phase=None):
    """Report current holds; not a claim, approval, merge gate service or proof of rights."""
    t = tasks[task_id]
    ids = set(t['dependencies'])
    decisions = []
    if phase is not None:
        spec = t.get('phase_prerequisites', {}).get(phase)
        if spec is None:
            raise ValueError(f'unknown phase: {task_id}: {phase}')
        ids.update(spec['tasks'])
        decisions = spec['decisions']
    reasons = []
    for key in sorted(closure(tasks, ids, include_phases=phase is not None)):
        d = tasks[key]
        if d['status'] != 'accepted' or d.get('applicability', 'current') != 'current' or d['blockers']:
            reasons.append(f'dependency not currently applicable: {key}')
    if t.get('applicability', 'current') != 'current':
        reasons.append(f'task applicability: {t["applicability"]}')
    if t['status'] in {'blocked','deferred','canceled'}:
        reasons.append(f'task state: {t["status"]}')
    if t['blockers']:
        reasons.append(f'task has recorded blockers: {task_id}')
    for key in decisions:
        if adr[key]['status'] != 'accepted':
            reasons.append(f'decision not accepted: {key}')
    return reasons


def git(*args):
    try:
        r = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_bytes(*args, stdin=None):
    """Run Git with binary stdout capture; None when unavailable.

    Blob bytes are never decoded or newline-normalized here, so committed
    content is compared exactly as stored by Git.
    """
    try:
        r = subprocess.run(['git', '-C', str(ROOT), *args], input=stdin, capture_output=True, timeout=5)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def committed_tree(revision):
    """Map blob paths at one exact revision to OIDs; None when unavailable."""
    if not sha(revision):
        return None
    raw = git_bytes('ls-tree', '-r', '-z', revision)
    if raw is None:
        return None
    entries = {}
    for record in raw.split(b'\0'):
        if not record:
            continue
        try:
            meta, path = record.split(b'\t', 1)
            _, kind, oid = meta.split(b' ', 2)
            name = path.decode('utf-8')
        except (ValueError, UnicodeDecodeError):
            continue
        if kind == b'blob':
            try:
                oid_text = oid.decode('ascii')
            except UnicodeDecodeError:
                return None
            if not sha(oid_text):
                return None
            entries[name] = oid_text
    return entries


def committed_blobs(oids):
    """Return {oid: bytes} from one binary `git cat-file --batch` call, or None.

    Each record's header must name the requested object as a blob, its declared
    size must fit, and its terminating newline must be present. A clearly
    reported `missing` record is left out so that one source can be marked
    unavailable without discarding the others.
    """
    if not oids:
        return {}
    try:
        payload = b''.join(oid.encode('ascii') + b'\n' for oid in oids)
    except (UnicodeEncodeError, AttributeError):
        return None
    raw = git_bytes('cat-file', '--batch', stdin=payload)
    if raw is None:
        return None
    blobs = {}
    pos = 0
    for oid in oids:
        end = raw.find(b'\n', pos)
        if end < 0:
            return None
        header = raw[pos:end].split(b' ')
        pos = end + 1
        expected = oid.encode('ascii')
        if len(header) == 2 and header[0] == expected and header[1] == b'missing':
            continue
        if len(header) != 3 or header[0] != expected or header[1] != b'blob':
            return None
        try:
            size = int(header[2])
        except ValueError:
            return None
        if size < 0:
            return None
        end = pos + size
        if end >= len(raw) or raw[end:end + 1] != b'\n':
            return None
        blobs[oid] = raw[pos:end]
        pos = end + 1
    return blobs


def text_like(raw):
    """Conservative text test so line-ending reasoning is not applied to opaque binary."""
    if b'\x00' in raw:
        return False
    try:
        raw.decode('utf-8')
        return True
    except UnicodeDecodeError:
        return False


def byte_relation(committed, checkout):
    """Classify the exact relation between committed and checkout bytes.

    The comparison never rewrites either side in place. A CRLF/LF-only
    difference is labeled as a representation difference, not equality.
    """
    if committed == checkout:
        return 'identical'
    if text_like(committed) and text_like(checkout):
        if committed.replace(b'\r\n', b'\n') == checkout.replace(b'\r\n', b'\n'):
            return 'crlf_only'
    return 'content_modified'


def resolve_revision():
    """Resolve HEAD once to an immutable commit id, or None when unavailable."""
    raw = git_bytes('rev-parse', '--verify', 'HEAD')
    if raw is None:
        return None
    try:
        candidate = raw.decode('ascii').strip()
    except UnicodeDecodeError:
        return None
    return candidate if sha(candidate) else None


def committed_evidence(names, data, revision=_UNSET):
    """Labeled pinned-commit evidence for packet sources; diagnostic, not authority.

    Existing working-tree SHA-256 values are preserved elsewhere and repeated
    here only as explicitly labeled checkout evidence. One exact revision is
    used for the tree and every blob; HEAD is re-resolved afterwards so callers
    can detect revision drift instead of silently mixing revisions. Missing,
    untracked, modified or unavailable source states are reported instead of
    raising or inventing a committed digest.
    """
    names = list(dict.fromkeys(names))
    if revision is _UNSET:
        revision = resolve_revision()
    elif not sha(revision):
        revision = None
    tree = committed_tree(revision) if revision is not None else None
    sources = {}
    tracked = []
    for name in names:
        work = data.get(name)
        item = {
            'git_state': 'unavailable',
            'blob_oid': None,
            'blob_oid_verified': None,
            'committed_bytes': None,
            'committed_sha256': None,
            'checkout_bytes': None if work is None else len(work),
            'checkout_sha256': None if work is None else hashlib.sha256(work).hexdigest(),
            'representation': 'not_compared',
        }
        sources[name] = item
        if revision is None or tree is None:
            continue
        found = tree.get(name)
        if found is None:
            item['git_state'] = 'untracked' if work is not None else 'missing'
            continue
        item['git_state'] = 'tracked'
        item['blob_oid'] = found
        tracked.append(name)
    blobs = committed_blobs([sources[name]['blob_oid'] for name in tracked]) if tracked else {}
    if blobs is None:
        blobs = {}
        for name in tracked:
            sources[name]['git_state'] = 'unavailable'
    for name in tracked:
        item = sources[name]
        committed = blobs.get(item['blob_oid'])
        if committed is None:
            item['git_state'] = 'unavailable'
            continue
        item['blob_oid_verified'] = hashlib.sha1(
            b'blob ' + str(len(committed)).encode('ascii') + b'\0' + committed).hexdigest() == item['blob_oid']
        if not item['blob_oid_verified']:
            item['git_state'] = 'unavailable'
            continue
        item['committed_bytes'] = len(committed)
        item['committed_sha256'] = hashlib.sha256(committed).hexdigest()
        work = data.get(name)
        if work is None:
            item['git_state'] = 'missing'
        else:
            item['representation'] = byte_relation(committed, work)
    observed = resolve_revision() if revision is not None else None
    if revision is None or tree is None:
        state = 'unavailable'
    elif observed != revision:
        state = 'unstable'
    else:
        state = 'available'
    return {
        'pinned_revision': revision,
        'revision_ref': 'HEAD',
        'observed_revision': observed,
        'git_evidence': state,
        'sources': sources,
    }


def snapshot(revision=_UNSET):
    head = git('rev-parse', 'HEAD') if revision is _UNSET else revision
    if not head:
        return {'head': None, 'branch': None, 'working_tree': 'unknown/uninitialized', 'remote_freshness': 'not_checked'}
    status = git('status', '--porcelain')
    return {'head': head, 'branch': git('rev-parse', '--abbrev-ref', 'HEAD'), 'working_tree': 'unknown' if status is None else 'dirty' if status else 'clean', 'remote_freshness': 'not_checked'}


def render(task_id):
    req, adr, tasks, idx = validate(task_id)
    revision = resolve_revision()
    task = tasks[task_id]
    selected = list(idx['mandatory_sources'])
    for topic in sorted({req[r]['topic'] for r in task['requirements']}):
        selected.extend(idx['topic_sources'].get(topic, []))
    entries = [dict(e) for e in design_sources(task)]
    by_path = {e['path']: e for e in entries}
    for key in sorted(closure(tasks, task['dependencies'])):
        for e in design_sources(tasks[key], required_only=True):
            if e['path'] in by_path:
                by_path[e['path']]['load'] = 'required'
            else:
                entry = dict(e)
                entries.append(entry)
                by_path[entry['path']] = entry
    selected.extend(e['path'] for e in entries if e.get('load') == 'required')
    selected = list(dict.fromkeys(selected))
    # Read each source once; embedded text and digest refer to the same bytes.
    names = list(dict.fromkeys(selected + [e['path'] for e in entries] +
        ['tasks/registry.json','governance/requirements.json','architecture/decisions/registry.json','context/index.json',idx['history_source']]))
    data = {name: checked_path(name).read_bytes() for name in names}
    digests = {name: hashlib.sha256(raw).hexdigest() for name, raw in data.items()}
    # Detect registry change between validation and packet assembly.
    for name, obj in [('tasks/registry.json', tasks), ('governance/requirements.json', req), ('architecture/decisions/registry.json', adr)]:
        if unique(json.loads(data[name]), name) != obj:
            raise ValueError(f'registry changed during context build: {name}')
    if json.loads(data['context/index.json']) != idx:
        raise ValueError('context index changed during build')
    snap = snapshot(revision)
    if revision is not None and snap.get('head') != revision:
        raise ValueError(f'snapshot revision mismatch during context build: {snap.get("head")} != {revision}')
    def dump(obj):
        return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)
    manifest = [{**e, 'sha256': digests[e['path']], 'included': e['path'] in selected} for e in entries]
    # Committed evidence is additive; the working-tree digests above keep their existing meaning.
    evidence = committed_evidence(names, data, revision)
    if evidence.get('git_evidence') == 'unstable':
        raise ValueError('Git revision changed or could not be confirmed during context build: '
                         f'{evidence.get("pinned_revision")} -> {evidence.get("observed_revision")}')
    phase_holds = {}
    for ph in task.get('phase_prerequisites', {}):
        try:
            validate_records(req, adr, tasks, idx, task_id, ph)
            phase_holds[ph] = prerequisites(task_id, tasks, adr, ph)
        except ERRORS as exc:
            phase_holds[ph] = [f'phase validation failed: {exc}']
    parts = [f'# PRIMS task context: {task_id}',
        'Generated view, not approval. Structural checks scoped to this task and ordinary dependencies; remote freshness not checked. Do not start/integrate held work. Read-only review/repair may continue under separate scope. Retrieve non-included relevant references and verify their SHA-256 before relying on them; without access, context is incomplete for that operation.',
        '## Snapshot\n' + dump(snap), '## Source fingerprints\n' + dump(digests),
        '## Committed source evidence\n' + dump(evidence),
        '## Current prerequisite holds\n' + dump(prerequisites(task_id, tasks, adr)),
        '## Phase prerequisite holds\n' + dump(phase_holds),
        '## Current task\n' + dump(task),
        '## Dependencies\n' + dump([{'id': d, 'status': tasks[d]['status'], 'applicability': tasks[d].get('applicability','current')} for d in task['dependencies']]),
        '## Required requirements\n' + dump([req[r] for r in task['requirements']]),
        '## Relevant decisions\n' + dump([adr[d] for d in task['decisions']]),
        '## Design source manifest\n' + dump(manifest)]
    for name in selected:
        parts.append(f'## Source: {name}\n' + data[name].decode('utf-8').strip())
    parts.append(f'## On-demand provenance\nRead {idx["history_source"]} if needed; consult authorized private originals through the owner. No source omission grants authority. Use a clean pinned checkout for integration; dirty snapshots are diagnostic only.')
    return '\n\n'.join(parts) + '\n'


def status():
    """Diagnostic even if registry fails; not a successful validation."""
    print(json.dumps(snapshot(), ensure_ascii=False))
    try:
        _, adr, tasks, _ = validate()
        print('Structural validation: OK (not authorization)')
        for key in tasks:
            holds = prerequisites(key, tasks, adr)
            if holds:
                print(f'{key} prerequisite holds: ' + '; '.join(holds))
    except ERRORS as exc:
        print(f'Structural validation: INVALID; diagnostic only: {exc}')
    try:
        rows = load('tasks/registry.json')
        if not isinstance(rows, list):
            raise ValueError('task registry not a list')
        for t in rows:
            if isinstance(t, dict):
                print('\t'.join(str(t.get(k, '?')) for k in ('id','status','title','next_action')))
            else:
                print('INVALID task row')
    except ERRORS as exc:
        print(f'Task registry unreadable: {exc}')
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('validate')
    sub.add_parser('status')
    build = sub.add_parser('build')
    build.add_argument('task_id')
    check = sub.add_parser('check')
    check.add_argument('task_id')
    check.add_argument('--phase')
    args = parser.parse_args()
    try:
        if args.command == 'validate':
            req, adr, tasks, _ = validate()
            print(f'OK: {len(req)} requirements, {len(adr)} decisions, {len(tasks)} tasks; structural checks only, not readiness or approval.')
        elif args.command == 'status':
            return status()
        elif args.command == 'check':
            _, adr, tasks, _ = validate(args.task_id, args.phase)
            holds = prerequisites(args.task_id, tasks, adr, args.phase)
            print(json.dumps({'task': args.task_id, 'state': tasks[args.task_id]['status'], 'phase': args.phase, 'holds': holds, 'authorization': 'not assessed'}, ensure_ascii=False))
            return 1 if holds else 0
        else:
            packet = render(args.task_id)
            print(packet, end='')
            print(f'Context: {len(packet.encode("utf-8"))} UTF-8 bytes (not model tokens); no truncation.', file=sys.stderr)
    except ERRORS as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
