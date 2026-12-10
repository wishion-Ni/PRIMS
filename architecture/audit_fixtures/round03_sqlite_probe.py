"""Round 3 synthetic SQLite metadata probe; NOT production schema or product tests.
Run with stdlib Python in a disposable environment; creates only temporary synthetic DBs.
The same experiment was run in Linux CPython 3.13.5 / SQLite 3.46.1.
No actual file enumeration, application UI, authorization, version history, or managed-file backup.
"""
import sqlite3,sys,platform,os,tempfile,time,statistics,json
print(json.dumps({'python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'cpu_count':os.cpu_count()}))
with tempfile.TemporaryDirectory(prefix='prims-r3-') as d:
 p=os.path.join(d,'synthetic.sqlite'); c=sqlite3.connect(p); c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA synchronous=FULL'); c.executescript('''CREATE TABLE record(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, domain TEXT NOT NULL, label TEXT NOT NULL); CREATE TABLE revision(id INTEGER PRIMARY KEY, record_id INTEGER NOT NULL REFERENCES record(id), note TEXT NOT NULL); CREATE TABLE dataset(id INTEGER PRIMARY KEY REFERENCES record(id), sample_id INTEGER NOT NULL REFERENCES record(id)); CREATE TABLE file_ref(id INTEGER PRIMARY KEY, root TEXT NOT NULL, native_path TEXT NOT NULL, availability TEXT NOT NULL, UNIQUE(root,native_path)); CREATE TABLE member(dataset_id INTEGER NOT NULL REFERENCES dataset(id), file_id INTEGER NOT NULL REFERENCES file_ref(id), role TEXT NOT NULL, PRIMARY KEY(dataset_id,file_id)); CREATE TABLE relation(id INTEGER PRIMARY KEY, source_revision INTEGER NOT NULL REFERENCES revision(id), target_revision INTEGER NOT NULL REFERENCES revision(id), kind TEXT NOT NULL); CREATE INDEX dataset_sample ON dataset(sample_id); CREATE INDEX member_reverse ON member(file_id); CREATE INDEX rel_from ON relation(source_revision,kind); CREATE INDEX rel_to ON relation(target_revision,kind); CREATE VIRTUAL TABLE note_fts USING fts5(note);''')
 def timed(fn,n=31):
  times=[]; value=None
  for _ in range(n):
   t=time.perf_counter_ns(); value=fn();times.append((time.perf_counter_ns()-t)/1e6)
  return {'median_ms':round(statistics.median(times),3),'p95_ms':round(sorted(times)[int(.95*(len(times)-1))],3),'result_count':len(value) if isinstance(value,list) else value}
 for count in [10000,100000,500000]:
  existing=c.execute('SELECT count(*) FROM file_ref').fetchone()[0]; start=time.perf_counter()
  with c:
   for first in range(existing,count,500):
    g=first//500+1; sid=2*g-1; did=2*g; c.executemany('INSERT INTO record VALUES (?,?,?,?)',[(sid,'sample','synthetic',f'sample-{g}'),(did,'dataset','synthetic',f'dataset-{g}')]);c.executemany('INSERT INTO revision VALUES (?,?,?)',[(sid,sid,f'synthetic sample {g}'),(did,did,f'run {g} marker rarekeyword{g}')]);c.execute('INSERT INTO dataset VALUES (?,?)',(did,sid));c.execute('INSERT INTO relation VALUES (?,?,?,?)',(g,did,sid,'uses'));c.execute('INSERT INTO note_fts(rowid,note) VALUES (?,?)',(did,f'run {g} marker rarekeyword{g}')); ids=range(first+1,first+501); c.executemany('INSERT INTO file_ref VALUES (?,?,?,?)',((i,'synthetic-root',f'run/{g:05d}/image-{i:08d}.dat','observed') for i in ids));c.executemany('INSERT INTO member VALUES (?,?,?)',((did,i,'signal') for i in ids))
  elapsed=time.perf_counter()-start;c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); g=count//500;did=2*g;sid=did-1
  membership=timed(lambda:c.execute('SELECT f.id,f.native_path FROM dataset d JOIN member m ON m.dataset_id=d.id JOIN file_ref f ON f.id=m.file_id WHERE d.sample_id=? ORDER BY f.id',(sid,)).fetchall()); point=timed(lambda:c.execute('SELECT id FROM file_ref WHERE root=? AND native_path=?',('synthetic-root',f'run/{g:05d}/image-{count:08d}.dat')).fetchall()); fts=timed(lambda:c.execute('SELECT rowid FROM note_fts WHERE note_fts MATCH ?',(f'rarekeyword{g}',)).fetchall()); reverse=timed(lambda:c.execute('SELECT dataset_id FROM member WHERE file_id=?',(count,)).fetchall());
  print(json.dumps({'refs':count,'datasets':g,'inserted_increment':count-existing,'increment_insert_seconds':round(elapsed,3),'db_bytes':os.path.getsize(p),'lookup_path':point,'lookup_sample_members':membership,'reverse_member':reverse,'fts_exact_term':fts,'foreign_key_errors':len(c.execute('PRAGMA foreign_key_check').fetchall())}));
 times=[]
 for k in range(5):
  t=time.perf_counter()
  with c: c.executemany('INSERT INTO file_ref VALUES (?,?,?,?)',((500001+k*500+i,'extra',f'fixture/{k}/{i}','observed') for i in range(500)))
  times.append((time.perf_counter()-t)*1000)
 backup=os.path.join(d,'backup.sqlite'); t=time.perf_counter(); dst=sqlite3.connect(backup); c.backup(dst); dur=time.perf_counter()-t; checks={'file_refs':dst.execute('SELECT count(*) FROM file_ref').fetchone()[0],'members':dst.execute('SELECT count(*) FROM member').fetchone()[0],'integrity':dst.execute('PRAGMA quick_check').fetchone()[0],'fk_errors':len(dst.execute('PRAGMA foreign_key_check').fetchall())}; print(json.dumps({'batch_500_metadata_insert_ms_median':round(statistics.median(times),3),'backup_seconds':round(dur,3),'backup_bytes':os.path.getsize(backup),'backup_checks':checks}));dst.close();c.close()
