"""Held local fixture allocator. No Docker, sudo, registry or production code."""
import os,stat,hashlib,json,re,time,secrets,fcntl,socket,struct
from pathlib import Path
MARK='.edge-fixture-reserved'
ENGINE='/srv/dawn-image-build/.local/share/docker'
SCRATCH='/srv/dawn-edge-fixture-leases'
STATE='/var/lib/dawn-edge-fixture-ledger'
TICKETS='/etc/dawn-edge-fixture-allocator/tickets'
SOCKET='/run/dawn-edge-fixture-allocator/control.sock'
# Actual runner peer primary UID/GID and trusted reviewed-provider ticket issuer
# not commissioned. No environment override.
READY=False
class Hold(Exception):pass
def need(ok,reason):
 if not ok:raise Hold(reason)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def parse(raw):
 def pairs(rows):
  need(len(dict(rows))==len(rows),'INVALID_REQUEST');return dict(rows)
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'INVALID_REQUEST'))
def hex64(s):return type(s) is str and re.fullmatch('[a-f0-9]{64}',s) is not None
def integer(x):return type(x) is int and x>0
def identity(st):return (st.st_dev,st.st_ino,st.st_uid,st.st_gid,stat.S_IMODE(st.st_mode))
def file_identity(st):return (*identity(st),st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
DIR=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_NONBLOCK
FILE=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
def safe_dir(path,expected):
 p=Path(path);need(p.is_absolute() and p.resolve(strict=True)==p,'DIRECTORY_IDENTITY')
 fd=os.open(p,DIR)
 try:
  st=os.fstat(fd);need(identity(st)==expected==identity(p.lstat()) and stat.S_ISDIR(st.st_mode),'DIRECTORY_IDENTITY')
  need(not os.listxattr(fd),'DIRECTORY_XATTR')
  return fd
 except BaseException:os.close(fd);raise
def read(fd,name,limit,uid,gid,mode,expected=None):
 need(type(name) is str and '/' not in name and name not in ('.','..'),'LEAF_NAME')
 f=os.open(name,FILE,dir_fd=fd)
 try:
  a=os.fstat(f);need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and a.st_uid==uid and a.st_gid==gid and stat.S_IMODE(a.st_mode)==mode and 0<a.st_size<=limit and not os.listxattr(f),'LEAF_METADATA')
  need(expected is None or list(identity(a))==expected,'LEAF_IDENTITY');raw=os.read(f,limit+1);b=os.fstat(f);c=os.stat(name,dir_fd=fd,follow_symlinks=False)
  need(file_identity(a)==file_identity(b)==file_identity(c) and len(raw)==a.st_size,'LEAF_RACE');return raw
 finally:os.close(f)
def create(fd,name,raw):
 f=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
 try:
  need(os.write(f,raw)==len(raw),'SHORT_WRITE');os.fsync(f);st=os.fstat(f);need(st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600,'LEAF_METADATA')
 finally:os.close(f)
 os.fsync(fd);return identity(st)
def replace(fd,name,raw):
 tmp='.tmp-'+secrets.token_hex(16);create(fd,tmp,raw)
 try:os.replace(tmp,name,src_dir_fd=fd,dst_dir_fd=fd);os.fsync(fd)
 finally:
  try:os.unlink(tmp,dir_fd=fd)
  except FileNotFoundError:pass
def ticket(raw,now,action):
 v=parse(raw);need(canonical(v)==raw and type(v) is dict,'TICKET_CANONICAL')
 keys={'schema','action','repo','branch','head','base','tree','fixture','runner','run','attempt','issued','expires','previous_lease','previous_evidence','allocation','lease','evidence'}
 need(set(v)==keys and v['schema']=='edge-fixture-trusted-ticket-v1' and v['action']==action and v['repo']=='AngeliqueDawnbringer/dawnbringer-edge' and v['branch']=='review/edge-api-runtime-successor-physical' and v['runner']=='drone1-dawn-edge','TICKET_SCOPE')
 need(all(hex64(v[k]) for k in ('head','base','tree','fixture')) and integer(v['run']) and integer(v['attempt']) and v['attempt']<=5 and integer(v['issued']) and integer(v['expires']) and v['issued']<=now<v['expires']<=v['issued']+900,'TICKET_TIME')
 if action=='reserve':need(hex64(v['allocation']) and v['lease'] is None and v['evidence'] is None and ((v['attempt']==1 and v['previous_lease'] is None and v['previous_evidence'] is None) or (v['attempt']>1 and hex64(v['previous_lease']) and hex64(v['previous_evidence']))),'TICKET_RETRY')
 else:need(v['allocation'] is None and hex64(v['lease']) and hex64(v['evidence']) and v['previous_lease'] is None and v['previous_evidence'] is None,'TICKET_COMPLETION')
 return v
class OfflineTickets:
 """Locally cached, root-owned immutable grants from separately commissioned
 trusted admission. No network. Caller supplies only digest, never claims."""
 def __init__(self,path,identity_pin,file_gid):
  need(identity_pin[2]==0 and identity_pin[3]==file_gid and identity_pin[4]==0o700 and file_gid==0,'TICKET_STORE_POLICY')
  self.path=Path(path);self.identity=identity_pin;self.gid=file_gid
 def __call__(self,digest):
  need(hex64(digest),'INVALID_REQUEST')
  d=safe_dir(self.path,self.identity)
  try:return read(d,digest+'.json',16384,0,self.gid,0o600)
  finally:os.close(d)
class Allocator:
 """Core accepts a trusted ticket loader; production loader must authenticate
 root-owned spool. Tests use disposable fixture ticket bytes, never CI strings."""
 def __init__(self,parent,state,parent_id,state_id,peer,tickets,clock=lambda:int(time.time()),child_owner=(1002,1002)):
  self.parent=Path(parent);self.state=Path(state);self.parent_id=parent_id;self.state_id=state_id;self.peer=peer;self.tickets=tickets;self.clock=clock;self.child_owner=child_owner
  need(os.geteuid()==0 and os.getegid()==0 and parent_id[2]==0 and parent_id[3]==child_owner[1] and parent_id[4]==0o710 and state_id[2:]==(0,0,0o700),'OWNER_IDENTITY')
  need(type(peer) is tuple and len(peer)==2 and all(integer(x) for x in peer) and peer[0]!=state_id[2] and peer[1]!=state_id[3] and peer[0]!=child_owner[0] and peer[1]!=child_owner[1],'PEER_STATE_CUSTODY')
 def request(self,peer,request):
  need(peer==self.peer,'PEER_NOT_AUTHORIZED')
  need(type(request) is dict,'INVALID_REQUEST')
  allocation=request=={'action':'allocate'}
  if not allocation:
   need(set(request)=={'action','ticket'} and request['action'] in ('reserve','consume','complete','quarantine') and hex64(request['ticket']),'INVALID_REQUEST')
   raw=self.tickets(request['ticket']);need(type(raw) is bytes and sha(raw)==request['ticket'],'TICKET_IDENTITY')
  p=safe_dir(self.parent,self.parent_id);d=safe_dir(self.state,self.state_id)
  try:
   lock=os.open('allocator.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600,dir_fd=d)
   try:
    st=os.fstat(lock);need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and identity(st)[2:]==(self.state_id[2],self.state_id[3],0o600) and not os.listxattr(lock),'LOCK_IDENTITY');
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise Hold('ALLOCATOR_BUSY') from None
    need(identity(os.stat('allocator.lock',dir_fd=d,follow_symlinks=False))==identity(st),'LOCK_RACE')
    now=self.clock_fence(d)
    if not allocation:v=ticket(raw,now,request['action'])
    out=self.allocate(p,d,now) if allocation else self.apply(p,d,v,request['ticket'],now)
    # Include fsync/CAS time. If the operation consumed a lease or changed
    # state, keep durable result sticky but never return an expired readiness.
    late=self.clock_fence(d)
    need(allocation or late<v['expires'],'TICKET_EXPIRED_AFTER_WRITE')
    if out.get('status') in ('allocated','reserved','consumed'):
     need(late<out['expires'],'LEASE_EXPIRED_AFTER_WRITE')
    out['observed_at']=late;out['ticket_expires']=None if allocation else v['expires']
    return out
   finally:os.close(lock)
  finally:os.close(d);os.close(p)
 def clock_fence(self,d):
  # Persist trusted nondecreasing wall time under allocator lock. Bounded
  # re-read after each fsync. Rollback across restarts is a sticky HOLD.
  name='clock.json'
  try:
   record=self.load(d,name);need(type(record) is dict and set(record)=={'schema','last'} and record['schema']=='edge-fixture-clock-v1' and integer(record['last']),'CLOCK_LEDGER')
   last=record['last']
  except FileNotFoundError:last=None
  for _ in range(3):
   now=self.clock();need(integer(now) and (last is None or now>=last),'CLOCK_ROLLBACK')
   if last is None:create(d,name,canonical({'schema':'edge-fixture-clock-v1','last':now}))
   elif now>last:replace(d,name,canonical({'schema':'edge-fixture-clock-v1','last':now}))
   last=now;fresh=self.clock();need(integer(fresh) and fresh>=last,'CLOCK_ROLLBACK')
   if fresh==last:return last
  # Preserve the last observed greater time even if fencing cannot settle.
  replace(d,name,canonical({'schema':'edge-fixture-clock-v1','last':fresh}))
  raise Hold('CLOCK_UNSTABLE')
 def delivery_fence(self,out):
  # Persist the final delivery observation under the same canonical lock.
  # A late expired receipt must not revive after a clock rollback.
  d=safe_dir(self.state,self.state_id)
  try:
   lock=os.open('allocator.lock',os.O_RDWR|os.O_NOFOLLOW,dir_fd=d)
   try:
    st=os.fstat(lock);need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and identity(st)[2:]==(self.state_id[2],self.state_id[3],0o600) and not os.listxattr(lock),'LOCK_IDENTITY')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise Hold('ALLOCATOR_BUSY') from None
    need(identity(os.stat('allocator.lock',dir_fd=d,follow_symlinks=False))==identity(st),'LOCK_RACE')
    now=self.clock_fence(d);need(now>=out['observed_at'],'CLOCK_ROLLBACK')
    need(out['ticket_expires'] is None or now<out['ticket_expires'],'TICKET_EXPIRED_AFTER_WRITE')
    if out.get('status') in ('allocated','reserved','consumed'):need(now<out['expires'],'LEASE_EXPIRED_AFTER_WRITE')
    return dict(out,observed_at=now)
   finally:os.close(lock)
  finally:os.close(d)
 def load(self,d,name):
  raw=read(d,name,65536,*self.state_id[2:4],0o600);v=parse(raw);need(canonical(v)==raw,'LEDGER_CANONICAL');return v
 def absent(self,d,name):
  try:os.stat(name,dir_fd=d,follow_symlinks=False)
  except FileNotFoundError:return True
  return False
 def claims(self,d):
  # Canonical immutable first-write claim is the reciprocal index: one
  # allocation per run/attempt and one run/attempt per allocation. Scan
  # every durable claim under allocator.lock, not just completed run rows.
  names=os.listdir(d);need(len(names)<=512,'LEDGER_LIMIT')
  allocations={};runs={}
  for n in names:
   if not n.startswith('claim-'):continue
   need(re.fullmatch(r'claim-[a-f0-9]{64}\.json',n) is not None,'CLAIM_INDEX_INVALID')
   q=self.load(d,n)
   need(type(q) is dict and set(q)=={'schema','allocation','run','attempt','reservation_ticket','child'} and q['schema']=='edge-fixture-allocation-claim-v1','CLAIM_INDEX_INVALID')
   aid=q['allocation'];run=(q['run'],q['attempt'])
   need(hex64(aid) and n=='claim-'+aid+'.json' and integer(run[0]) and integer(run[1]) and run[1]<=5 and hex64(q['reservation_ticket']) and type(q['child']) is str and re.fullmatch(r'api\.[a-f0-9]{32}',q['child']),'CLAIM_INDEX_INVALID')
   need(aid not in allocations and run not in runs,'CLAIM_INDEX_CONFLICT')
   allocations[aid]=q;runs[run]=q
  return allocations,runs
 def allocate(self,p,d,now):
  # This is scratch custody only, never permission to execute a test.
  claims,_=self.claims(d)
  names=os.listdir(d);need(len(names)<=512,'LEDGER_LIMIT')
  allocations=[]
  for n in names:
   if not re.fullmatch(r'alloc-[a-f0-9]{64}\.json',n):continue
   rec=self.load(d,n)
   # Expired unassigned marker-only allocations can be retired; assigned,
   # failed, uncertain and cleanup-intent entries are never reclaimed here.
   if rec['status']=='allocated' and now>=rec['expires'] and rec['allocation'] not in claims:
    self.expire_unused(p,d,n,rec)
   allocations.append(rec)
  need(sum(x['status'] not in ('complete','expired') for x in allocations)<4,'ALLOCATION_QUOTA')
  need(sum(now-3600<x['issued']<=now for x in allocations)<8,'ALLOCATION_RATE_LIMIT')
  nonce=secrets.token_hex(16);child='api.'+nonce;rec={'schema':'edge-fixture-allocation-v1','nonce':nonce,'child':child,'issued':now,'expires':now+900,'status':'allocating','execution_authorized':False}
  aid=sha(canonical(rec));rec['allocation']=aid;name='alloc-'+aid+'.json'
  create(d,name,canonical(rec));os.mkdir(child,0o700,dir_fd=p);os.fsync(p);c=os.open(child,DIR,dir_fd=p)
  try:
   st=os.fstat(c);need(identity(st)[0]==self.parent_id[0] and identity(st)[2:]==(0,0,0o700) and identity(st)==identity(os.stat(child,dir_fd=p,follow_symlinks=False)) and not os.listdir(c) and not os.listxattr(c),'CHILD_IDENTITY')
   # Root service never touches child content. fchown only this new exact
   # directory, after durable allocation record and held nofollow dirfd.
   os.fchown(c,*self.child_owner);os.fsync(c);os.fsync(p)
   st2=os.fstat(c);need(identity(st2)[:2]==identity(st)[:2] and identity(st2)[2:]==(*self.child_owner,0o700) and identity(st2)==identity(os.stat(child,dir_fd=p,follow_symlinks=False)) and not os.listdir(c) and not os.listxattr(c),'CHILD_IDENTITY')
   rec['identity']=list(identity(st2));rec['status']='allocated';replace(d,name,canonical(rec))
  finally:os.close(c)
  return rec
 def expire_unused(self,p,d,name,rec):
  claims,_=self.claims(d);need(rec['allocation'] not in claims and self.absent(d,'claim-'+rec['allocation']+'.json'),'ALLOCATION_CLAIMED')
  need(re.fullmatch(r'api\.[a-f0-9]{32}',rec['child']) and rec['child']=='api.'+rec['nonce'] and name=='alloc-'+rec['allocation']+'.json','ALLOCATION_IDENTITY')
  c=os.open(rec['child'],DIR,dir_fd=p)
  try:
   need(list(identity(os.fstat(c)))==rec['identity']==list(identity(os.stat(rec['child'],dir_fd=p,follow_symlinks=False))) and not os.listxattr(c),'CHILD_IDENTITY')
   need(not os.listdir(c),'CHILD_NOT_CLEAN')
   rec['status']='expiry-cleanup-intent';replace(d,name,canonical(rec))
   need(not os.listdir(c) and list(identity(os.fstat(c)))==rec['identity']==list(identity(os.stat(rec['child'],dir_fd=p,follow_symlinks=False))),'CHILD_IDENTITY')
   os.rmdir(rec['child'],dir_fd=p);os.fsync(p);rec['status']='expired';replace(d,name,canonical(rec))
  finally:os.close(c)
 def apply(self,p,d,v,tid,now):
  name='run-'+str(v['run'])+'-'+str(v['attempt'])+'.json';action=v['action']
  claims,runs=self.claims(d)
  if action=='reserve':
   need(v['allocation'] not in claims and (v['run'],v['attempt']) not in runs,'ALLOCATION_OR_RUN_CLAIMED')
   if v['attempt']>1:
    old=self.load(d,'run-'+str(v['run'])+'-'+str(v['attempt']-1)+'.json')
    need(old['status'] in ('complete','quarantine') and old['lease']==v['previous_lease'] and old['evidence']==v['previous_evidence'] and all(old[k]==v[k] for k in ('head','base','tree','fixture','runner')),'PREVIOUS_ATTEMPT_UNRESOLVED')
   alloc_name='alloc-'+v['allocation']+'.json';alloc=self.load(d,alloc_name)
   need(alloc['status']=='allocated' and now<alloc['expires'] and alloc['allocation']==v['allocation'],'ALLOCATION_STATE')
   rec={'schema':'edge-fixture-lease-v1','run':v['run'],'attempt':v['attempt'],'head':v['head'],'base':v['base'],'tree':v['tree'],'fixture':v['fixture'],'runner':v['runner'],'allocation':v['allocation'],'nonce':alloc['nonce'],'child':alloc['child'],'reservation_ticket':tid,'issued':now,'expires':min(v['expires'],alloc['expires']),'status':'reserving','evidence':None}
   # Durable exclusive run reservation and allocation assignment before any
   # physical child can start. Interruption is sticky, never repeat.
   # Immutable allocation claim first: a partial/ambiguous leaf is also
   # a claim. Even crash before run record or allocation status update
   # prevents any other run and expiry cleanup from touching this child.
   claim_name='claim-'+v['allocation']+'.json'
   need(self.absent(d,name) and self.absent(d,claim_name),'ALLOCATION_CLAIMED')
   claim={'schema':'edge-fixture-allocation-claim-v1','allocation':v['allocation'],'run':v['run'],'attempt':v['attempt'],'reservation_ticket':tid,'child':rec['child']}
   create(d,claim_name,canonical(claim));alloc['status']='assigned';replace(d,alloc_name,canonical(alloc));create(d,name,canonical(rec));c=os.open(rec['child'],DIR,dir_fd=p)
   try:
    st=os.fstat(c);need(list(identity(st))==alloc['identity']==list(identity(os.stat(rec['child'],dir_fd=p,follow_symlinks=False))) and not os.listdir(c) and not os.listxattr(c),'CHILD_IDENTITY')
    rec['identity']=list(identity(st));rec['lease']=sha(canonical(rec));rec['status']='reserved';replace(d,name,canonical(rec))
   finally:os.close(c)
   return self.public(rec)
  rec=self.load(d,name);need(rec['lease']==v['lease'] and all(rec[k]==v[k] for k in ('head','base','tree','fixture','runner','run','attempt')),'LEASE_IDENTITY')
  claim=claims.get(rec['allocation']);need(claim is not None and runs.get((rec['run'],rec['attempt']))==claim,'ALLOCATION_CLAIM_IDENTITY')
  need(canonical(claim)==canonical({'schema':'edge-fixture-allocation-claim-v1','allocation':rec['allocation'],'run':rec['run'],'attempt':rec['attempt'],'reservation_ticket':rec['reservation_ticket'],'child':rec['child']}),'ALLOCATION_CLAIM_IDENTITY')
  if action=='quarantine':
   need(rec['status'] in ('reserved','consumed'),'LEASE_STATE');rec['status']='quarantine';rec['evidence']=v['evidence'];replace(d,name,canonical(rec));return self.public(rec)
  c=os.open(rec['child'],DIR,dir_fd=p)
  try:
   need(list(identity(os.fstat(c)))==rec['identity']==list(identity(os.stat(rec['child'],dir_fd=p,follow_symlinks=False))) and not os.listxattr(c),'CHILD_IDENTITY')
   # Before native start and after independently reviewed cleanup, the
   # exact child is empty. Marker/content belongs to the disposable fixture,
   # never trusted or deleted by the root allocator.
   need(not os.listdir(c),'CHILD_NOT_CLEAN')
   if action=='consume':
    need(rec['status']=='reserved' and now<rec['expires'],'LEASE_STATE');rec['status']='consumed';rec['evidence']=v['evidence'];replace(d,name,canonical(rec));return self.public(rec)
   need(action=='complete' and rec['status']=='consumed','LEASE_STATE')
   # Terminal cleanup intent durable first. If interrupted, do not replay.
   rec['status']='cleanup-intent';rec['evidence']=v['evidence'];replace(d,name,canonical(rec))
   need(not os.listdir(c) and list(identity(os.fstat(c)))==rec['identity']==list(identity(os.stat(rec['child'],dir_fd=p,follow_symlinks=False))),'CHILD_IDENTITY')
   os.rmdir(rec['child'],dir_fd=p);os.fsync(p);rec['status']='complete';replace(d,name,canonical(rec));an='alloc-'+rec['allocation']+'.json';alloc=self.load(d,an);need(alloc['status']=='assigned','ALLOCATION_STATE');alloc['status']='complete';replace(d,an,canonical(alloc));return self.public(rec)
  finally:os.close(c)
 def public(self,rec):
  return {k:rec[k] for k in ('schema','run','attempt','head','base','tree','fixture','runner','allocation','nonce','child','issued','expires','identity','lease','marker_identity','marker_sha256','status','evidence') if k in rec}|{'execution_authorized':False,'publication_authorized':False,'signing_authorized':False,'activation_authorized':False}
def handle(conn,allocator):
 pid,uid,gid=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));conn.settimeout(5)
 try:
  need((uid,gid)==allocator.peer,'PEER_NOT_AUTHORIZED')
  raw=bytearray()
  while len(raw)<=4096 and not raw.endswith(b'\n'):
   b=conn.recv(4097-len(raw));need(bool(b),'INVALID_REQUEST');raw.extend(b)
  need(0<len(raw)<=4096 and raw.endswith(b'\n') and raw.count(10)==1,'INVALID_REQUEST')
  r=allocator.request((uid,gid),parse(bytes(raw[:-1])))
  # Last delivery fence; the client still receives no execution authority.
  r=allocator.delivery_fence(r)
  out={'status':'ok','lease':r}
 except Hold as exc:out={'status':'hold','reason':str(exc)}
 except Exception:out={'status':'hold','reason':'LOCAL_EVIDENCE_OR_IO'}
 conn.sendall(canonical(out)+b'\n')
def serve(listener,allocator):
 # A future commissioned systemd socket owns the only listening endpoint.
 # No binds, no network, no daemon communication inside this service loop.
 need(listener.family==socket.AF_UNIX and listener.type==socket.SOCK_STREAM and listener.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN)==1,'LOCAL_SOCKET_IDENTITY')
 while True:
  conn,_=listener.accept()
  with conn:
   try:handle(conn,allocator)
   except OSError:pass # failed delivery cannot replay consumed state
def production_policy(parent,state,parent_pin,state_pin,child_owner,peer):
 need(str(parent)==SCRATCH and str(state)==STATE and parent_pin[2:]==(0,1002,0o710) and state_pin[2:]==(0,0,0o700) and child_owner==(1002,1002) and peer==(1001,1001),'PROTECTED_POLICY')
 need(os.geteuid()==os.getegid()==0,'SERVICE_IDENTITY')
 return True
def main():
 import argparse
 p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--verbose',action='store_true');g.add_argument('--debug',action='store_true');a=p.parse_args()
 if a.verbose or a.debug:print('Fixture allocator: offline local admission; no trusted issuer or peer commissioned.')
 # Commissioning is deliberately not wired: actual peer UID/GID and trusted
 # provider ticket issuer are missing. Never accept caller-supplied run claims.
 need(READY is True,'COMMISSIONING_REQUIRED')
 raise Hold('PROTECTED_LEDGER_DAEMON_DENIAL_AND_ISSUER_NOT_CONFIGURED')
if __name__=='__main__':
 try:main()
 except Hold as e:raise SystemExit('Fixture allocator HOLD: '+str(e))
