"""Disposable counterexamples for PRIMS Round 4; no product code or real data."""
import hashlib,json,os,pathlib,sqlite3,subprocess,sys,tempfile

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def emit(case,**kw): print(json.dumps(dict(case=case,**kw),sort_keys=True))
with tempfile.TemporaryDirectory(prefix='prims-a4-') as temp:
    root=pathlib.Path(temp); db=root/'meta.sqlite'; con=sqlite3.connect(db)
    con.execute('PRAGMA journal_mode=WAL');con.execute('PRAGMA synchronous=FULL')
    con.executescript('CREATE TABLE note(id INTEGER PRIMARY KEY, body TEXT); CREATE TABLE receipt(op TEXT PRIMARY KEY, note_id INTEGER NOT NULL REFERENCES note(id)); CREATE TABLE asset(path TEXT PRIMARY KEY,digest TEXT NOT NULL); CREATE TABLE grant_state(id INTEGER PRIMARY KEY,allowed INTEGER NOT NULL); INSERT INTO grant_state VALUES(1,1);');con.commit();con.close()
    child='''import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1]);c.execute("PRAGMA foreign_keys=ON");c.execute("PRAGMA synchronous=FULL");c.execute("BEGIN IMMEDIATE");c.execute("INSERT INTO note VALUES(1,'synthetic')");c.execute("INSERT INTO receipt VALUES('op1',1)")
if sys.argv[2]=='before':os._exit(71)
c.commit();os._exit(72)
'''
    for when,expected in [('before',0),('after',1)]:
        rc=subprocess.run([sys.executable,'-c',child,str(db),when],check=False).returncode
        with sqlite3.connect(db) as c:
            counts=[c.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('note','receipt')]
            assert counts==[expected,expected]
            assert c.execute('PRAGMA quick_check').fetchone()[0]=='ok'
        emit('process_exit_'+when,exit=rc,counts=counts,expected=expected)
    # Retry after lost acknowledgement using committed receipt, not payload equality.
    with sqlite3.connect(db) as c:
        receipt=c.execute('SELECT note_id FROM receipt WHERE op=?',('op1',)).fetchone();assert receipt==(1,)
        assert c.execute('SELECT count(*) FROM note').fetchone()[0]==1
    emit('retry_receipt',note_id=receipt[0],notes=1)
    # A consistent database backup does not freeze an external asset.
    asset=root/'managed.txt';asset.write_text('synthetic version A',encoding='utf-8'); old=digest(asset)
    with sqlite3.connect(db) as c:c.execute('INSERT INTO asset VALUES(?,?)',(asset.name,old))
    backup=root/'backup.sqlite'
    with sqlite3.connect(db) as c,sqlite3.connect(backup) as dst:c.backup(dst)
    asset.write_text('synthetic version B',encoding='utf-8')
    with sqlite3.connect(backup) as dst:
        pinned=dst.execute('SELECT digest FROM asset').fetchone()[0];qc=dst.execute('PRAGMA quick_check').fetchone()[0]
    assert qc=='ok' and pinned!=digest(asset)
    emit('backup_asset_mismatch',db_quick_check=qc,asset_matches=False)
    # Restoring earlier metadata cannot establish current rights.
    with sqlite3.connect(db) as c:c.execute('UPDATE grant_state SET allowed=0 WHERE id=1')
    with sqlite3.connect(db) as c,sqlite3.connect(backup) as dst:
        current=c.execute('SELECT allowed FROM grant_state').fetchone()[0];stale=dst.execute('SELECT allowed FROM grant_state').fetchone()[0]
    assert (current,stale)==(0,1)
    emit('restored_old_grant',current=current,backup=stale)
    # Lexical check at listing time is not a guarantee at use time.
    permitted=root/'allowed';other=root/'other';permitted.mkdir();other.mkdir();(permitted/'entry').write_text('allowed fixture');(other/'entry').write_text('other fixture')
    path=permitted/'entry';assert path.resolve().is_relative_to(permitted.resolve());path.unlink();path.symlink_to(other/'entry')
    assert not path.resolve().is_relative_to(permitted.resolve());emit('path_replaced_between_listing_and_use',initial_check=True,check_at_use=False)
    # Physical DB integrity does not imply semantic equivalence during migration.
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE quantity(value REAL, unit TEXT, field_version INTEGER)');c.execute("INSERT INTO quantity VALUES(300,'K',1)");c.execute("UPDATE quantity SET unit='degC',field_version=2")
        row=c.execute('SELECT value,unit,field_version FROM quantity').fetchone();qc=c.execute('PRAGMA quick_check').fetchone()[0]
    assert row==(300.0,'degC',2) and qc=='ok'
    emit('semantic_migration_corruption',db_quick_check=qc,original='300 K',changed='300 degC',equivalent=False)
print(json.dumps({'python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,'cases':7}))
