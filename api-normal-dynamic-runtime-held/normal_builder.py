"""Held concrete NORMAL builder, separate from optional mount adopter."""
import re,time
from copy import deepcopy
import broker_mounts as B
import normal_plan as N
import normal_target as T
import capacity_profile as P
import normal_authority as A
import stage_builder as S
from signed_authority import verify_key,api_http
from api_route_authority_v3 import API_POLICY
from api_route_contract import HTTP,JOBS,container_name
READY=True
def need(ok,name):N.need(ok,name)
def render_normal(role,opts,layout,slot,profile):
 N.normal_mounts(layout);need(role in B.ROLES and slot in ('blue','green'),'OPTIONS_SCOPE')
 need(type(opts) is list and all(type(x) is str for x in opts),'OPTIONS_TYPE')
 vals=[]
 # Exact canonical legacy options are all flag/value pairs. No short or
 # abbreviated aliases, extra mount mechanism, or argument smuggling.
 allowed={'--network','--user','--pids-limit','--memory','--tmpfs','--log-driver','--log-opt','--group-add','-e','--health-cmd','--mount'}
 need(len(opts)%2==0,'OPTION_PAIRS')
 for flag,value in zip(opts[::2],opts[1::2]):
  need(flag in allowed and not value.startswith('-'),'OPTION_SCOPE')
  if flag=='--tmpfs':need(value=='/tmp:size=16m,mode=1777,noexec,nosuid,nodev','TMPFS_SCOPE')
  if flag=='--mount':vals.append(value)
 expected=[]
 for m in layout[role]['Mounts']:
  src=m['Source'];dst=m['Destination']
  if dst=='/socket':
   need(src==B.API_ROOT+'/sockets/'+role and role in HTTP,'SOCKET_SCOPE');src=B.API_ROOT+'/'+slot+'/'+role
  expected.append('type=bind,src='+src+',dst='+dst+('' if m['RW'] else ',readonly'))
 need(vals==expected and not any(x.startswith('--mount=') for x in opts),'EXACT_LEGACY_MOUNTS')
 need(P.validate(profile,profile['revision'])['compose_blob']==T.COMPOSE_BLOB,'NORMAL_PROFILE')
 return P.render(profile,role,opts)
def normal_incumbent_profile(authority,proof):
 # Already authenticated historical incumbent; no new candidate freshness
 # requirement and no label-only admission. Current source receipt/route/
 # rollback proof remains separate in the normal controller.
 doc,rows,_=authority.signed(proof)
 a,b=(authority.inspect('image',proof['roles'][r]['config']) for r in ('public','broker'))
 labels=[x['Config']['Labels'] for x in (a,b)]
 key='net.dawn.broker-capability'
 if all(key not in x for x in labels):return 'legacy'
 need(all(x.get(key)=='drone0-private-bootstrap-code-support-v1' for x in labels),'INCUMBENT_FEATURE_CODE')
 v={'revision':proof['revision'],'order':[doc['run'],doc['attempt']],'api_manifest':proof['roles']['public']['manifest'],'api_config':proof['roles']['public']['config'],'broker_manifest':proof['roles']['broker']['manifest'],'broker_config':proof['roles']['broker']['config']}
 def verify(target,order):
  d,_,_=authority.signed(proof);need(P.canon(d)==P.canon(doc) and order==tuple(v['order']) and P.canon(target)==P.canon(v),'INCUMBENT_SIGNED_DRIFT');return d
 prof=P.consume(v,a,b,verify);need(prof['compose_blob']==T.COMPOSE_BLOB,'INCUMBENT_NORMAL_COMPOSE')
 for role,row in rows.items():need(P.verify_created(prof,role,row),'INCUMBENT_PROFILE')
 return P.sha(P.canon(prof))
def normal_profile_from_observation(proof,doc,rows,a,b):
 # Same legacy/code-support/profile policy as normal_incumbent_profile.
 # This internal read-only call consumes the authenticated signed observation
 # immediately acquired under retained app OFDs, not a caller JSON receipt.
 labels=[x['Config']['Labels'] for x in (a,b)]
 key='net.dawn.broker-capability'
 if all(key not in x for x in labels):return 'legacy'
 need(all(x.get(key)=='drone0-private-bootstrap-code-support-v1' for x in labels),'INCUMBENT_FEATURE_CODE')
 v={'revision':proof['revision'],'order':[doc['run'],doc['attempt']],'api_manifest':proof['roles']['public']['manifest'],'api_config':proof['roles']['public']['config'],'broker_manifest':proof['roles']['broker']['manifest'],'broker_config':proof['roles']['broker']['config']}
 def verify(target,order):
  need(order==tuple(v['order']) and P.canon(target)==P.canon(v),'INCUMBENT_SIGNED_DRIFT');return doc
 prof=P.consume(v,a,b,verify);need(prof['compose_blob']==T.COMPOSE_BLOB,'INCUMBENT_NORMAL_COMPOSE')
 for role,row in rows.items():need(P.verify_created(prof,role,row),'INCUMBENT_PROFILE')
 return P.sha(P.canon(prof))
def no_enrollment(rows):
 for role,row in rows.items():
  for m in row['Mounts']:
   dst=m.get('Destination');src=m.get('Source')
   need(B.path_ok(dst) and not any(B.overlap(dst,t) for t in B.wanted()),'RESERVED_DESTINATION')
   if m.get('Type')=='bind':
    need(B.path_ok(src) and not B.overlap(src,B.API_ROOT+'/drone0-vault'),'RESERVED_VAULT')
    if role=='broker':need(not any(B.overlap(src,B.API_ROOT+'/'+n) for n in B.NAMES),'RESERVED_BROKER_SOURCE')
 broker=rows['broker'];running=broker['State']['Running'];pid=broker['State']['Pid']
 need(type(running) is bool and type(pid) is int and (pid>0 if running else pid==0),'BROKER_PID')
 return A.namespace_absence(pid) if running else 'stopped-no-namespace'
class NormalBuilder(S.Builder):
 def __init__(self,ops,authority,legacy,receipt,runner):
  super().__init__(ops,authority,legacy,runner=runner)
  self.receipt=receipt;self.initial_order=None;self.normal_slot=None;self.bound=None;self.layout=None;self.dynamic_admission=None
 def note(self,stage,detail=None):
  log=getattr(self.ops,'note',None)
  if callable(log):log(stage,detail)
 def gate(self):
  need(READY is True and T.READY is True,'NORMAL_BUILDER_HELD');self.ops.checked()
 def admitted_dynamic(self):
  if self.dynamic_admission is None:return False
  self.ops.checked();state=self.ops.read();stage=state.get('stage_intent',{});handoff=state.get('stage_recovery_handoff',{})
  need(not(stage and handoff),'DYNAMIC_JOURNAL_AMBIGUOUS')
  if stage.get('schema')=='api-normal-inactive-stage-v2':record=stage['admission']
  else:
   need(handoff.get('schema')=='api-normal-stage-recovery-handoff-v2','DYNAMIC_JOURNAL_MISSING');record=handoff['admission']
  need(P.canon(record)==P.canon(self.dynamic_admission) and record['source_sha256']==self.ops.bound_source[0]['source_sha256'],'DYNAMIC_ADMISSION_DRIFT')
  self.ops.checked();return True
 def verify_normal_release(self,target):
  self.gate()
  if self.initial_order is None:self.initial_order=T.order(self.ops.read()['order'])
  if self.admitted_dynamic():
   import normal_candidate_context as D
   candidate=self.dynamic_admission['candidate'];need(P.canon(candidate)==self.receipt,'DYNAMIC_TARGET_RECEIPT')
   D.reprove(candidate,self.a.inspect,lambda b,s:verify_key(API_POLICY['key'],b,s),self.ops.checked,time.time,fresh=False)
   result=D.target(candidate)
  else:result=T.resolve(self.receipt,self.initial_order,self.a.inspect,lambda b,s:verify_key(API_POLICY['key'],b,s),self.ops.checked,time.time if T.dynamic(self.receipt) else lambda:int(time.time()))
  need(P.canon(result)==P.canon(target),'NORMAL_TARGET_BINDING');self.ops.checked();return True
 def verify_normal_options(self,layout,target):
  self.gate();self.verify_normal_release(target)
  slot=self.ops.read()['previous'];need(slot in ('blue','green') and slot!=self.ops.read()['active'],'TARGET_SLOT')
  need(P.canon(self.legacy.snapshot())==P.canon(N.normal_mounts(layout)),'LEGACY_LAYOUT')
  self.normal_slot=slot;self.layout=deepcopy(layout);self.bound=deepcopy(target)
  for role in B.ROLES:
   opts,cmd=self.legacy.options(role,slot,validate=True)
   self.exact_normal_options(role,opts,layout,target)
  need(P.canon(self.legacy.snapshot())==P.canon(layout) and self.ops.read()['previous']==slot,'OPTION_DRIFT')
  self.ops.checked();return True
 def exact_normal_options(self,role,existing,layout,target):
  self.gate();need(self.normal_slot in ('blue','green') and P.canon(layout)==P.canon(self.layout) and P.canon(target)==P.canon(self.bound),'BOUND_LAYOUT')
  need(P.canon(self.legacy.snapshot())==P.canon(layout),'LEGACY_LAYOUT')
  opts,_=self.legacy.options(role,self.normal_slot,validate=True)
  need(opts==existing,'LEGACY_OPTION_DRIFT')
  out=render_normal(role,opts,layout,self.normal_slot,target['profile']);self.ops.checked();return out
 def create_stopped(self,target,release,retained,options):
  self.gate();need(target==self.normal_slot and P.canon(release)==P.canon(self.bound['release']),'CREATE_TARGET')
  self.verify_normal_release(self.bound);existing=self._named(target)
  need(retained is not None and retained['slot']==target,'RETAINED_REQUIRED')
  state=self.ops.read();selected=self.ops.pair()[0]['api'];_,rows,jobs,_=self.a.signed_inactive_observation(retained,state,selected,staged=True);need(jobs==(False,False) and existing=={r:x['Id'] for r,x in rows.items()},'RETAINED_ID')
  B.verify_mount_rows(self.layout,target,{role:x['Mounts'] for role,x in rows.items()});no_enrollment(rows)
  # Validate all signed commands and option pairs before first removal.
  rendered={}
  for r in B.ROLES:
   opts,_=self.legacy.options(r,target,validate=True)
   actual=self.exact_normal_options(r,opts,self.layout,self.bound);need(options(r,opts)==actual,'OPTIONS_CALLBACK');rendered[r]=actual
  need(P.canon(self.ops.read())==P.canon(state) and self.ops.pair()[0]['api']==selected,'INACTIVE_SELECTION_DRIFT')
  for r in B.ROLES:
   self.note('REMOVE_OWNED_INACTIVE_ROLE',r)
   self.ops.checked();need(P.canon(self.ops.read())==P.canon(state),'INACTIVE_SELECTION_DRIFT')
   cid=existing[r];row=self.a.inspect('container',cid)
   need(row['Id']==cid and row['Image']==retained['roles'][r]['config'] and row['Name']==rows[r]['Name'] and row['Config']['Labels']==rows[r]['Config']['Labels'] and P.canon(row['Mounts'])==P.canon(rows[r]['Mounts']),'RETAINED_CONFIG')
   st=row['State'];running=st.get('Running');pid=st.get('Pid');health=st.get('Health',{}).get('Status')
   need(type(running) is bool and type(pid) is int and st.get('Restarting') is False and ((r in HTTP and running and pid>0 and st.get('Status')=='running' and health in ('healthy','unhealthy','starting')) or (not running and pid==0 and ((r in JOBS and st.get('Status')=='exited') or (r in HTTP and st.get('Status') in ('exited','dead') and health in (None,'unhealthy','starting','healthy'))))),'INACTIVE_PROCESS_STATE')
   if row['State']['Running']:need(r in HTTP,'RETAINED_JOB');self.docker('stop','-t','30',cid)
   self.ops.checked();need(P.canon(self.ops.read())==P.canon(state),'INACTIVE_SELECTION_DRIFT')
   stopped=self.a.inspect('container',cid);need(stopped['Id']==cid and stopped['Image']==row['Image'] and stopped['Name']==row['Name'] and stopped['State']['Running'] is False and stopped['State']['Pid']==0 and stopped['State']['Restarting'] is False and stopped['State'].get('Status') in (('exited',) if r in JOBS else ('exited','dead')),'RETAINED_STOP');self.docker('rm',cid)
  created={}
  for r in B.ROLES:
   self.note('CREATE_INACTIVE_ROLE',r)
   opts,_=self.legacy.options(r,target,validate=True)
   pair=self.exact_normal_options(r,opts,self.layout,self.bound);need(pair==rendered[r],'LATE_OPTIONS')
   opts,cmd=pair;name=container_name(target,r).lstrip('/');config=release['broker_config' if r=='broker' else 'api_config']
   cid=self.docker('create','--pull=never','--restart','no' if r in JOBS else 'unless-stopped','--name',name,'--label','net.dawn.slot=api-'+target,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*opts,config,*cmd,timeout=120).decode().strip()
   need(re.fullmatch('[a-f0-9]{64}',cid) is not None,'CREATED_ID');created[r]=cid
  self.normal_created_rows(target,release,created);return created
 def normal_created_rows(self,target,release,created):
  self.gate();need(target==self.normal_slot and P.canon(release)==P.canon(self.bound['release']) and set(created)==set(B.ROLES) and len(set(created.values()))==len(B.ROLES),'CREATED_SCOPE')
  need(self._named(target)==created,'CREATED_NAMES')
  rows={}
  for role,cid in created.items():
   row=self.a.inspect('container',cid);need(row['Id']==cid and row['Image']==release['broker_config' if role=='broker' else 'api_config'] and row['Name']=='/'+container_name(target,role).lstrip('/') and row['State']['Status']=='created' and row['State']['Running'] is False and row['State']['Pid']==0 and row['Config']['Labels']['net.dawn.slot']=='api-'+target,'CREATED_ROW')
   need(P.verify_created(self.bound['profile'],role,row),'CREATED_PROFILE');rows[role]=row
  B.verify_mount_rows(self.layout,target,{r:x['Mounts'] for r,x in rows.items()});no_enrollment(rows);self.ops.checked();return rows
 def verify_normal_stage(self,new,old,layout,target):
  self.gate();need(P.canon(layout)==P.canon(self.layout) and P.canon(target)==P.canon(self.bound),'STAGE_BOUND');self.verify_normal_release(target)
  for attempt in range(12):
   try:self.a.signed(new,fresh=not self.admitted_dynamic());break
   except (RuntimeError,ValueError):
    self.note('WAIT_SIGNED_HEALTH',attempt+1);time.sleep(5)
  else:raise RuntimeError('NORMAL_STAGE_HEALTH_HOLD')
  def observe():
   _,rows,jobs=self.a.signed(new,fresh=not self.admitted_dynamic());need(jobs==(False,False),'NEW_SINGLETON')
   need(self._named(new['slot'])=={r:x['container_id'] for r,x in new['roles'].items()},'NEW_NAMES')
   B.verify_mount_rows(layout,new['slot'],{r:x['Mounts'] for r,x in rows.items()})
   for role,row in rows.items():need(P.verify_created(target['profile'],role,row),'NEW_PROFILE')
   marker=no_enrollment(rows)
   _,oldrows,oldjobs=self.a.signed(old);need(oldjobs==(True,True),'OLD_SINGLETON')
   B.verify_mount_rows(layout,old['slot'],{r:x['Mounts'] for r,x in oldrows.items()})
   oldmarker=no_enrollment(oldrows);self.ops.checked()
   return (marker,oldmarker)
  a=observe();api_http(new['slot']);self.a.health(old);self.verify_normal_release(target);need(observe()==a,'STAGE_DRIFT');self.ops.checked();return True
if __name__=='__main__':raise SystemExit('HOLD: normal builder not commissioned')
