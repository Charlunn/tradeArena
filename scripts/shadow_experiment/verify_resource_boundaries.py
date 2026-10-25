"""Reuses an existing authoritative fixture; never changes it or service entrypoints."""
import sys,json,shutil
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.shadow_experiment import checkpoint as cp
from scripts.shadow_experiment.run import fingerprint,RID
from arena import server

class PrefixCaptured(Exception):pass

def run(source,out):
 out.mkdir(parents=True,exist_ok=False);expected=json.loads((source/'expected.json').read_text());original=(source/(RID+'.json')).read_bytes();holder=[]
 def capture(r):holder.append(r);raise PrefixCaptured()
 try:cp.read(source/(RID+'.json'),source/'shadow.json',out,capture)
 except PrefixCaptured:pass
 assert len(holder)==1;r=holder[0];assert fingerprint(r)==expected['prefix_hash']
 prefix_dir=out/'prefix';prefix_dir.mkdir();server.save_room(RID,r,directory=prefix_dir,index_decisions=False)
 target=out/'new-shadow.json';cp.write(r,prefix_dir/(RID+'.json'),target);wire=target.read_bytes();n=len(wire)
 # Exact inclusive outer-file budget works in BOTH real write/read paths.
 exact=replace(cp.WRAPPER_BUDGET,max_bytes=n)
 with patch.object(cp,'WRAPPER_BUDGET',exact):cp.write(r,prefix_dir/(RID+'.json'),target)
 assert target.read_bytes()==wire
 final=out/'final';final.mkdir();(final/(RID+'.json')).write_bytes(original)
 def check(r):assert fingerprint(r)==expected['prefix_hash']
 with patch.object(cp,'WRAPPER_BUDGET',exact):recovered=cp.read(final/(RID+'.json'),target,final,check)
 assert fingerprint(recovered)==expected['final_hash']
 with patch.object(cp,'WRAPPER_BUDGET',replace(exact,max_bytes=n-1)):
  try:cp.write(r,prefix_dir/(RID+'.json'),target);raise AssertionError('oversize writer accepted')
  except ValueError:pass
  assert target.read_bytes()==wire and not target.with_suffix('.tmp').exists()
  with patch.object(cp.server,'_room_from_archive',side_effect=AssertionError('candidate created before byte rejection')):
   try:cp.read(final/(RID+'.json'),target,final);raise AssertionError('oversize reader accepted')
   except ValueError:pass
 assert (source/(RID+'.json')).read_bytes()==original
 (out/'result.json').write_text(json.dumps({'status':'passed','original_prefix_equal':True,'new_writer_original_tail_equal':True,'inclusive_outer_file_bytes':n,'one_byte_under_limit_rejects_writer_and_reader':True,'rejected_writer_preserves_prior_file':True,'rejected_reader_never_constructs_candidate':True,'source_archive_unchanged':True},indent=2));print('writer/reader exact boundaries and tail passed')
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]))
