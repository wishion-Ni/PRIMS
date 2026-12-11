import bootstrap as b
import contextlib, io, tempfile, subprocess, sys
from pathlib import Path

def g(cwd,*args):
    return subprocess.check_output(['git','-C',str(cwd),*args],stderr=subprocess.STDOUT,text=True).strip()
def invoke(base,*args):
    old=sys.argv;sys.argv=['bootstrap','--base',str(base),*args]
    try:
        with contextlib.redirect_stdout(io.StringIO()): b.main()
    finally: sys.argv=old

def fail(base,*args,contains):
    try: invoke(base,*args)
    except RuntimeError as e:
        assert contains in str(e),str(e)
    else: raise AssertionError('expected refusal')

with tempfile.TemporaryDirectory() as t:
    t=Path(t); source=t/'source'; source.mkdir(); g(source,'init','-b','main');g(source,'config','user.name','Synthetic');g(source,'config','user.email','synthetic@example.invalid');(source/'README').write_text('synthetic\n');g(source,'add','README');g(source,'commit','-m','main'); b.MAIN=g(source,'rev-parse','HEAD');g(source,'switch','-c','task/DS-03-DS-11');(source/'README').write_text('candidate\n');g(source,'commit','-am','candidate');b.CANDIDATE=g(source,'rev-parse','HEAD');g(source,'switch','main');b.URL=str(source);b.REMOTES={b.URL}
    base=t/'development'; fail(base,contains='No repository'); print('PASS explicit clone permission')
    invoke(base,'--allow-clone'); assert not base.exists(); print('PASS preview no writes')
    invoke(base,'--allow-clone','--apply'); root=base/'PRIMS'; assert all(g(base/'PRIMS-WT'/s,'rev-parse','HEAD')==b.CANDIDATE for s in b.SLOTS); assert g(root,'rev-parse','HEAD')==b.MAIN; print('PASS create six detached slots and disjoint folders')
    invoke(base,'--apply'); assert g(root,'status','--porcelain')==''; print('PASS idempotent re-run')
    slot=base/'PRIMS-WT'/b.SLOTS[0]; (slot/'untouched.txt').write_text('preserve');fail(base,'--apply',contains='Existing slot dirty');assert (slot/'untouched.txt').read_text()=='preserve'; print('PASS dirty slot refused without overwrite'); (slot/'untouched.txt').unlink()
    nested=base/'PRIMS-Lab'/'fixtures';g(nested,'init');fail(base,'--apply',contains='overlaps a Git worktree'); print('PASS nested unrelated Git repository refused')
    import shutil;shutil.rmtree(nested/'.git'); g(source,'commit','--allow-empty','-m','drift');fail(base,'--apply',contains='Remote baseline drift'); print('PASS remote drift refused')
