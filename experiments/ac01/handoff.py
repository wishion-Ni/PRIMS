"""Collect only the AC01 text delta in a local ZIP. No uploads or Git access."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import zipfile

HERE = Path(__file__).resolve().parent
ROOT_FILES = ('acquisition.py', 'cli.py', 'compare.py', 'report.py', 'HANDOFF.md', 'CHECKPOINT.md')
DIRS = ('tests', 'examples', 'docs', 'bench')
TYPES = ('.py', '.md', '.json', '.jsonl', '.csv', '.txt')
LIMIT = 1024 * 1024


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def local(path, folder=False):
    info = path.lstat()
    kind = stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(kind and not getattr(info, 'st_file_attributes', 0) & 1024 and path.resolve() == path,
            'only ordinary local files and directories')
    return info


def collect():
    items = {}
    seen = set()
    total = 0

    def add(path):
        nonlocal total
        name = path.relative_to(HERE).as_posix()
        require(name.casefold() not in seen and path.suffix in TYPES and len(items) < 512,
                'unexpected file, duplicate or count limit')
        size = local(path).st_size
        total += size
        require(size <= LIMIT and total <= 6 * LIMIT, 'size limit')
        raw = path.read_bytes()
        require(len(raw) == size and b'\0' not in raw, 'changed size or non-text')
        raw.decode('utf-8')
        seen.add(name.casefold())
        items[name] = raw

    def walk(folder, depth):
        require(depth < 7, 'nesting limit')
        local(folder, True)
        for child in sorted(folder.iterdir()):
            if child.name == '__pycache__':
                continue
            require(re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}', child.name)
                    and not child.name.endswith('.') and not re.match(r'(?i)^(?:con|aux|prn|nul|com[1-9]|lpt[1-9])(?:\.|$)', child.name), 'nonportable name')
            if stat.S_ISDIR(child.lstat().st_mode):
                walk(child, depth + 1)
            else:
                add(child)

    for name in ROOT_FILES:
        if os.path.lexists(HERE/name):
            add(HERE/name)
    for name in DIRS:
        if os.path.lexists(HERE/name):
            walk(HERE/name, 0)
    require('CHECKPOINT.md' in items and 'acquisition.py' in items, 'no implementation checkpoint yet')
    return items


def build(items):
    local(HERE/'SEED.sha256')
    record = {'task': 'AC01-A01', 'seed_sha256': sha((HERE/'SEED.sha256').read_bytes()),
              'files': {k: sha(v) for k, v in items.items()}}
    data = dict(items)
    data['DELIVERY.json'] = (json.dumps(record, sort_keys=True, indent=2) + '\n').encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, raw in sorted(data.items()):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, raw, compress_type=zipfile.ZIP_DEFLATED)
    content = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        require(set(archive.namelist()) == set(data) and all(archive.read(k) == v for k,v in data.items()),
                'archive readback')
    return content


def main():
    items = collect()
    content = build(items)
    out = HERE/'out'
    out.mkdir(exist_ok=True)
    local(out, True)
    path = out/('AC01-' + sha(content)[:16] + '.zip')
    if os.path.lexists(path):
        require(local(path).st_size == len(content) and path.read_bytes() == content, 'file conflict')
    else:
        with path.open('xb') as handle:
            handle.write(content)
    require(local(path).st_size == len(content) and sha(path.read_bytes()) == sha(content), 'readback')
    print('LOCAL ONLY. Inspect content for private data before sharing. No tests or publication implied.')
    print(*sorted(items), sep='\n')
    print('out/' + path.name, sha(content))


if __name__ == '__main__':
    main()
