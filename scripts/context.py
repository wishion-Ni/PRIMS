#!/usr/bin/env python3
"""Read-only task context builder. No network, model or third-party dependency."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
STATES = {'proposed','ready','in_progress','review','revision','accepted','blocked','deferred','canceled'}


def load(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def unique(rows, label):
    result = {}
    for item in rows:
        key = item['id']
        if key in result:
            raise ValueError(f'duplicate {label}: {key}')
        result[key] = item
    return result


def sources():
    req = unique(load('governance/requirements.json'), 'requirement')
    adr = unique(load('architecture/decisions/registry.json'), 'decision')
    tasks = unique(load('tasks/registry.json'), 'task')
    idx = load('context/index.json')
    return req, adr, tasks, idx


def validate():
    req, adr, tasks, idx = sources()
    intent = (ROOT / idx['history_source']).read_text(encoding='utf-8')
    for r in req.values():
        if f"## {r['source']} " not in intent:
            raise ValueError(f"missing intent source: {r['id']}")
    for t in tasks.values():
        if t['status'] not in STATES:
            raise ValueError(f"invalid state: {t['id']}")
        for key, registry in [('requirements', req), ('decisions', adr), ('dependencies', tasks)]:
            if len(t[key]) != len(set(t[key])):
                raise ValueError(f"duplicate {key}: {t['id']}")
            for ref in t[key]:
                if ref not in registry:
                    raise ValueError(f"missing {key} reference {ref}: {t['id']}")
        if not t['acceptance']:
            raise ValueError(f"missing acceptance: {t['id']}")
        if t['status'] in {'ready','in_progress','review','revision','accepted'}:
            if any(tasks[d]['status'] != 'accepted' for d in t['dependencies']):
                raise ValueError(f"active task has unaccepted dependency: {t['id']}")
        if t['status'] == 'accepted' and not t['evidence']:
            raise ValueError(f"accepted task lacks evidence: {t['id']}")
    done, visiting = set(), set()
    def visit(key):
        if key in visiting:
            raise ValueError(f'dependency cycle: {key}')
        if key in done:
            return
        visiting.add(key)
        for d in tasks[key]['dependencies']:
            visit(d)
        visiting.remove(key)
        done.add(key)
    for key in tasks:
        visit(key)
    covered = {r for t in tasks.values() for r in t['requirements']}
    if set(req) - covered:
        raise ValueError(f'unmapped requirements: {sorted(set(req) - covered)}')
    paths = idx['mandatory_sources'] + [idx['history_source']]
    for values in idx['topic_sources'].values():
        paths.extend(values)
    for name in paths:
        checked_path(name)
    return req, adr, tasks, idx


def checked_path(name):
    p = (ROOT / name).resolve()
    if ROOT not in p.parents or not p.is_file():
        raise ValueError(f'unsafe or missing source: {name}')
    return p


def git(*args):
    try:
        r = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def snapshot():
    # Do not expose remote URLs (which may contain credentials).
    head = git('rev-parse', 'HEAD')
    if not head:
        return {'head': None, 'branch': None, 'working_tree': 'unknown/uninitialized', 'remote_freshness': 'not_checked'}
    status = git('status', '--porcelain')
    return {'head': head, 'branch': git('rev-parse', '--abbrev-ref', 'HEAD'), 'working_tree': 'unknown' if status is None else 'dirty' if status else 'clean', 'remote_freshness': 'not_checked'}


def render(task_id):
    req, adr, tasks, idx = validate()
    if task_id not in tasks:
        raise ValueError(f'unknown task: {task_id}')
    task = tasks[task_id]
    topics = {req[r]['topic'] for r in task['requirements']}
    selected = list(idx['mandatory_sources'])
    for topic in sorted(topics):
        selected.extend(idx['topic_sources'].get(topic, []))
    selected = list(dict.fromkeys(selected))
    # Source digests cover full authoritative registries, even when output is filtered.
    hash_paths = selected + ['tasks/registry.json', 'governance/requirements.json', 'architecture/decisions/registry.json', 'context/index.json', idx['history_source']]
    digests = {name: hashlib.sha256(checked_path(name).read_bytes()).hexdigest() for name in dict.fromkeys(hash_paths)}
    def dump(obj):
        return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)
    parts = [f'# PRIMS task context: {task_id}', 'This is a generated view, not approval. Check permissions, dependency state, and remote freshness before acting. Candidate records are not accepted policy.', '## Snapshot\n' + dump(snapshot()), '## Source fingerprints\n' + dump(digests), '## Current task\n' + dump(task), '## Dependencies\n' + dump([{ 'id': d, 'status': tasks[d]['status']} for d in task['dependencies']]), '## Required requirements\n' + dump([req[r] for r in task['requirements']]), '## Relevant decisions\n' + dump([adr[d] for d in task['decisions']])]
    for name in selected:
        parts.append(f'## Source: {name}\n' + checked_path(name).read_text(encoding='utf-8').strip())
    parts.append(f'## On-demand provenance\nRead {idx["history_source"]} for public-safe intent summaries if ambiguity arises; consult authorized private originals through the owner if required. Do not invent missing information or publish private sources. Inspect only relevant code/interfaces when available.')
    return '\n\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('validate')
    sub.add_parser('status')
    build = sub.add_parser('build')
    build.add_argument('task_id')
    args = parser.parse_args()
    try:
        if args.command == 'validate':
            req, adr, tasks, _ = validate()
            print(f'OK: {len(req)} requirements, {len(adr)} decisions, {len(tasks)} tasks; references and dependency graph validated.')
        elif args.command == 'status':
            _, _, tasks, _ = validate()
            print(json.dumps(snapshot(), ensure_ascii=False))
            for t in tasks.values():
                print(f"{t['id']}\t{t['status']}\t{t['title']}\t{t['next_action']}")
        else:
            packet = render(args.task_id)
            print(packet, end='')
            print(f'Context: {len(packet.encode("utf-8"))} UTF-8 bytes (not model tokens); no truncation.', file=sys.stderr)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
