"""AC01 seed checks. --seed only reads the pack. --through runs local developer code."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent

def check(value, label):
    if not value:
        raise ValueError(label)

def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))

def load_seed():
    check((HERE/'SEED.sha256').resolve()==HERE/'SEED.sha256', 'seed alias')
    index = (HERE/'SEED.sha256').read_text('utf-8').splitlines()
    files = {p.relative_to(HERE).as_posix() for p in (HERE/'cases').glob('*.json')}
    pins = {}
    for line in index:
        digest, name = line.split('  ', 1)
        check(name not in pins, 'duplicate pin')
        pins[name] = digest
    check(set(pins) == files | {'verify.py','SPEC.md','AGENTS.md','TASK.md','README.md','handoff.py','.gitattributes','.gitignore'} and len(files) == 11, 'seed inventory')
    for name, expected in pins.items():
        path = HERE/name
        check(path.resolve() == path and path.is_file(), 'not a local file')
        check(hashlib.sha256(path.read_bytes()).hexdigest() == expected, 'drift '+name)
    rows = []
    for name in sorted(files):
        case = json.loads((HERE/name).read_text('utf-8'))
        a, b = case['input'], case['expected']
        check(a['snapshot'] == b['snapshot'] == case['id'] == Path(name).stem, name)
        check(a['run'] == b['run'] and b['expected'] == len(a['plan']) == len(b['slots']), name)
        check([r['slot'] for r in a['plan']] == [r['slot'] for r in b['slots']], name)
        check(b['verified'] == sum(r['state']=='verified' for r in b['slots']), name)
        check((b['coverage']=='complete') == (b['expected']==b['verified']), name)
        check(b['coverage'] in {'partial','complete','unknown'}, name)
        rows.append(case)
    check([sum(c['stage']==i for c in rows) for i in (1,2,3)] == [2,4,5], 'stage split')
    return rows

def evaluate(rows, inspect, through):
    count = 0
    for case in rows:
        if case['stage'] > through:
            continue
        given = copy.deepcopy(case['input'])
        before = canonical(given)
        for _ in range(2):
            actual = inspect(given)
            check(canonical(given)==before, case['id']+' mutated input')
            check(canonical(actual)==canonical(case['expected']), case['id']+' wrong report')
        count += 1
    return count

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    opts = cli.add_mutually_exclusive_group(required=True)
    opts.add_argument('--seed',action='store_true')
    opts.add_argument('--through',type=int,choices=[1,2,3])
    args = cli.parse_args()
    rows = load_seed()
    if args.seed:
        print('SEED OK: 11 examples. No implementation tested.')
        return
    src = HERE/'acquisition.py'
    if not src.is_file() or src.resolve()!=src:
        sys.exit('NOT RUN: implement acquisition.py first')
    sys.path.insert(0,str(HERE))
    from acquisition import inspect_manifest
    print('Examples passed:', evaluate(rows,inspect_manifest,args.through))

if __name__ == '__main__':
    main()
