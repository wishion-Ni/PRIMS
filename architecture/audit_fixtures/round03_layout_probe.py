"""Synthetic metadata layout comparison, not a production schema or workload."""
import json, sqlite3, tempfile, pathlib, time, statistics, platform, sys
N=50000
# Stable synthetic IDs and consistent quantity semantics, one selected domain.
rows=[(i, 'A' if i%5 else 'B', 'PEEM' if i%3 else 'KPFM', 250+i%201, i%11, 'sample-'+str(i%1000)) for i in range(1,N+1)]
expected=[i for i,d,m,t,p,s in rows if d=='A' and m=='PEEM' and 300<=t<=310 and p==3]
layouts={
 'typed': ('CREATE TABLE r(id INTEGER PRIMARY KEY, domain TEXT, method TEXT, temp REAL, power REAL, sample TEXT) STRICT; CREATE INDEX q ON r(domain,method,power,temp);', 'INSERT INTO r VALUES (?,?,?,?,?,?)',rows, 'SELECT id FROM r WHERE domain=? AND method=? AND power=? AND temp BETWEEN ? AND ? ORDER BY id', 'SELECT temp,power,sample FROM r WHERE id=?'),
 'hybrid': ("CREATE TABLE r(id INTEGER PRIMARY KEY, domain TEXT, method TEXT, attrs TEXT CHECK(json_valid(attrs)), temp REAL GENERATED ALWAYS AS (json_extract(attrs,'$.temp')) VIRTUAL, power REAL GENERATED ALWAYS AS (json_extract(attrs,'$.power')) VIRTUAL) STRICT; CREATE INDEX q ON r(domain,method,power,temp);", 'INSERT INTO r(id,domain,method,attrs) VALUES (?,?,?,?)',[(i,d,m,json.dumps({'temp':t,'power':p,'sample':s},separators=(',',':'))) for i,d,m,t,p,s in rows], 'SELECT id FROM r WHERE domain=? AND method=? AND power=? AND temp BETWEEN ? AND ? ORDER BY id', "SELECT temp,power,json_extract(attrs,'$.sample') FROM r WHERE id=?"),
 'json_scan': ("CREATE TABLE r(id INTEGER PRIMARY KEY, domain TEXT, method TEXT, attrs TEXT CHECK(json_valid(attrs))) STRICT; CREATE INDEX q ON r(domain,method);", 'INSERT INTO r VALUES (?,?,?,?)',[(i,d,m,json.dumps({'temp':t,'power':p,'sample':s},separators=(',',':'))) for i,d,m,t,p,s in rows], "SELECT id FROM r WHERE domain=? AND method=? AND json_extract(attrs,'$.power')=? AND json_extract(attrs,'$.temp') BETWEEN ? AND ? ORDER BY id", "SELECT json_extract(attrs,'$.temp'),json_extract(attrs,'$.power'),json_extract(attrs,'$.sample') FROM r WHERE id=?"),
 'typed_eav': ("CREATE TABLE r(id INTEGER PRIMARY KEY,domain TEXT,method TEXT,sample TEXT) STRICT; CREATE TABLE attr(id INTEGER REFERENCES r(id),key TEXT,value REAL,PRIMARY KEY(id,key)) STRICT; CREATE INDEX q ON attr(key,value,id); CREATE INDEX scope ON r(domain,method);", 'INSERT INTO r VALUES (?,?,?,?)',[(i,d,m,s) for i,d,m,t,p,s in rows], "SELECT r.id FROM r JOIN attr a ON a.id=r.id AND a.key='power' JOIN attr b ON b.id=r.id AND b.key='temp' WHERE r.domain=? AND r.method=? AND a.value=? AND b.value BETWEEN ? AND ? ORDER BY r.id", "SELECT a.value,b.value,r.sample FROM r JOIN attr a ON a.id=r.id AND a.key='temp' JOIN attr b ON b.id=r.id AND b.key='power' WHERE r.id=?")}
params=('A','PEEM',3,300,310)
print(json.dumps({'python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'rows':N,'expected':len(expected)}))
def times(fn,n=31):
    a=[]
    for _ in range(n):
        t=time.perf_counter_ns(); fn(); a.append((time.perf_counter_ns()-t)/1e6)
    return round(statistics.median(a),3), round(sorted(a)[int(.95*(n-1))],3)
with tempfile.TemporaryDirectory() as tmp:
    for name,(ddl,insert,values,query,point) in layouts.items():
        path=pathlib.Path(tmp)/(name+'.sqlite'); c=sqlite3.connect(path);c.execute('PRAGMA foreign_keys=ON');c.executescript(ddl);t0=time.perf_counter()
        with c:
            c.executemany(insert,values)
            if name=='typed_eav': c.executemany('INSERT INTO attr VALUES (?,?,?)',((i,k,v) for i,d,m,t,p,s in rows for k,v in [('temp',t),('power',p)]))
        ins=round(time.perf_counter()-t0,3); c.execute('ANALYZE');c.commit()
        actual=[x[0] for x in c.execute(query,params)]; assert actual==expected
        q=times(lambda:c.execute(query,params).fetchall()); pt=times(lambda:c.execute(point,(12345,)).fetchall()); assert c.execute(point,(12345,)).fetchone()==(rows[12344][3],rows[12344][4],rows[12344][5]); size=path.stat().st_size
        with c:
            if name=='typed': c.execute('ALTER TABLE r ADD COLUMN new_field REAL');c.execute('UPDATE r SET new_field=7 WHERE id=1'); value=c.execute('SELECT new_field FROM r WHERE id=1').fetchone()[0]
            elif name=='typed_eav': c.execute("INSERT INTO attr VALUES (1,'new_field',7)");value=c.execute("SELECT value FROM attr WHERE id=1 AND key='new_field'").fetchone()[0]
            else: c.execute("UPDATE r SET attrs=json_set(attrs,'$.new_field',7) WHERE id=1");value=c.execute("SELECT json_extract(attrs,'$.new_field') FROM r WHERE id=1").fetchone()[0]
        assert value==7 and [x[0] for x in c.execute(query,params)]==expected
        print(json.dumps({'layout':name,'bytes':size,'insert_s':ins,'filter_med_p95_ms':q,'point_med_p95_ms':pt,'match':len(actual),'add_field_ok':True,'fk_errors':len(c.execute('PRAGMA foreign_key_check').fetchall())}));c.close()
