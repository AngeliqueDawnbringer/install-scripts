"""Held local policy history/state adapter; no runtime entry or authority."""
from __future__ import annotations
import contextlib,hashlib,json,os,secrets,stat
from dataclasses import dataclass
from pathlib import Path
import controller_v1 as C
READY=False
ROLES=frozenset(("api","broker","web","techshift","jeanie","tino","edge","worker","drone"))
SCHEMA="dawn-updater-policy-store-v1"
MAX_BYTES=8*1024*1024
MAX_HISTORY=4096
class StoreHold(RuntimeError):pass
class AmbiguousCommit(StoreHold):pass
class Conflict(StoreHold):pass
def need(ok):
 if not ok:raise StoreHold("POLICY_STATE_CUSTODY_HOLD")
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")
def ident(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def pairs(rows):
 d={}
 for k,v in rows:need(k not in d);d[k]=v
 return d
def reject(*_):raise StoreHold("POLICY_STATE_SCHEMA_HOLD")
def parse(data):
 need(type(data) is bytes and 0<len(data)<=MAX_BYTES)
 try:v=json.loads(data.decode("ascii"),object_pairs_hook=pairs,parse_constant=reject,parse_float=reject)
 except (ValueError,TypeError,UnicodeError,RecursionError):reject()
 need(raw(v)==data);return v
def event_observe(boot,reason,fresh,rollback):
 need(C.sha(boot) and type(reason) is C.Reason and type(fresh) is bool and type(rollback) is bool)
 return dict(op="observe",boot=boot,reason=reason.value,fresh_target=fresh,exact_rollback=rollback)
def event_resolution(r):
 need(type(r) is C.Resolution and r.valid());return dict(op="resolve",reason=r.reason.value,prior_sha256=r.prior_sha256,evidence_sha256=r.evidence_sha256,manual_approval_sha256=r.manual_approval_sha256)
def apply_event(prior,e):
 need(type(e) is dict and type(e.get("reason")) is str)
 try:
  reason=C.Reason(e["reason"])
  if e.get("op")=="observe":
   need(set(e)=={"op","boot","reason","fresh_target","exact_rollback"});d=C.next_retry(prior,e["boot"],reason,fresh_target=e["fresh_target"],exact_rollback=e["exact_rollback"]);return d.record,d
  if e.get("op")=="resolve":
   need(set(e)=={"op","reason","prior_sha256","evidence_sha256","manual_approval_sha256"});r=C.Resolution(reason,e["prior_sha256"],e["evidence_sha256"],e["manual_approval_sha256"]);return C.resolve_hard(prior,r),None
 except (C.Hold,ValueError,TypeError,KeyError):reject()
 reject()
def chain_event(prior,previous,event):
 record,decision=apply_event(prior,event)
 link=dict(schema="dawn-updater-policy-event-v1",previous_event_sha256=previous,before_record_sha256=None if prior is None else C.retry_digest(prior),event=event,after_record_sha256=C.retry_digest(record),decision=None if decision is None else dict(action=decision.action,delay_seconds=decision.delay_seconds))
 return dict(link,event_sha256=sha(raw(link))),record,decision
def replay(role,data):
 v=parse(data);need(type(v) is dict and set(v)=={"schema","role","generation","history","record_sha256","history_sha256"} and v["schema"]==SCHEMA and v["role"]==role)
 events=v["history"];need(type(events) is list and type(v["generation"]) is int and 0<len(events)==v["generation"]<=MAX_HISTORY)
 prior=None;previous=None
 for link in events:
  need(type(link) is dict and set(link)=={"schema","previous_event_sha256","before_record_sha256","event","after_record_sha256","decision","event_sha256"})
  exact,prior,_=chain_event(prior,previous,link["event"]);need(raw(link)==raw(exact));previous=exact["event_sha256"]
 need(type(prior) is C.RetryRecord and C.retry_digest(prior)==v["record_sha256"] and previous==v["history_sha256"]);return tuple(events),prior
@dataclass(frozen=True)
class AnchorHead:
 role:str
 genesis_sha256:str
 generation:int
 file_sha256:str|None
 history_sha256:str|None
 identity:tuple|None
 def valid(self):
  return (type(self.role) is str and self.role in ROLES and C.sha(self.genesis_sha256) and type(self.generation) is int and 0<=self.generation<=MAX_HISTORY and ((self.generation==0 and self.file_sha256 is None and self.history_sha256 is None and self.identity is None) or (self.generation>0 and C.sha(self.file_sha256) and C.sha(self.history_sha256) and type(self.identity) is tuple and len(self.identity)==9 and all(type(v) is int and v>=0 for v in self.identity))))
@dataclass(frozen=True)
class AnchorPending:
 before:AnchorHead
 generation:int
 file_sha256:str
 history_sha256:str
 staged_identity:tuple
 def valid(self):return (type(self.before) is AnchorHead and self.before.valid() and type(self.generation) is int and self.generation==self.before.generation+1<=MAX_HISTORY and C.sha(self.file_sha256) and C.sha(self.history_sha256) and type(self.staged_identity) is tuple and len(self.staged_identity)==8 and all(type(x) is int and x>=0 for x in self.staged_identity))
def anchor_digest(value):
 def head(h):return dict(role=h.role,genesis_sha256=h.genesis_sha256,generation=h.generation,file_sha256=h.file_sha256,history_sha256=h.history_sha256,identity=None if h.identity is None else list(h.identity))
 if type(value) is AnchorHead and value.valid():return sha(raw(dict(schema="policy-anchor-head-v1",head=head(value))))
 if type(value) is AnchorPending and value.valid():return sha(raw(dict(schema="policy-anchor-pending-v1",before=head(value.before),generation=value.generation,file_sha256=value.file_sha256,history_sha256=value.history_sha256,staged_identity=list(value.staged_identity))))
 reject()
@dataclass(frozen=True)
class RecoveryProof:
 pending_sha256:str
 evidence_sha256:str
 disposition:str
 def valid(self):return C.sha(self.pending_sha256) and C.sha(self.evidence_sha256) and self.disposition in ("commit-observed-new","abort-observed-old")
class PendingAnchor(StoreHold):pass
@dataclass(frozen=True)
class Snapshot:
 generation:int
 file_sha256:str|None
 record:C.RetryRecord|None
@dataclass(frozen=True)
class Result:
 snapshot:Snapshot
 decision:C.RetryDecision|None
class Store:
 # Role adapter supplies already provisioned own private directory and
 # existing canonical per-role OFD. No lock/dir creation, no role action.
 def __init__(self,root,role,*,lineage,anchor,genesis_sha256,uid=0,gid=0,clock=None,sleep=None):
  need(type(root) is type(Path()) and root.is_absolute() and type(role) is str and role in ROLES and callable(lineage) and C.sha(genesis_sha256) and C.integer(uid) and C.integer(gid))
  self.root=root;self.role=role;self.lineage=lineage;self.anchor=anchor;self.genesis_sha256=genesis_sha256;self.uid=uid;self.gid=gid;self.clock=clock;self.sleep=sleep;self.name=role+".json";self.lock=root/(role+".lock");self.prefix="."+role+".policy-"
 def dir_proof(self,fd,want=None):
  self.lineage(self.root);s=os.fstat(fd);p=self.root.lstat();i=C.identity(s)
  need(self.root.resolve(strict=True)==self.root and stat.S_ISDIR(s.st_mode) and s.st_uid==self.uid and s.st_gid==self.gid and stat.S_IMODE(s.st_mode)==0o700 and C.identity(p)==i and (want is None or want==i) and not C.ACL&set(os.listxattr(fd)))
  self.lineage(self.root);need(C.identity(os.fstat(fd))==C.identity(self.root.lstat())==i);return i
 @contextlib.contextmanager
 def held(self):
  kw={"lineage":self.lineage,"uid":self.uid,"gid":self.gid}
  if self.clock is not None:kw["clock"]=self.clock
  if self.sleep is not None:kw["sleep"]=self.sleep
  with C.app_locks((self.lock,),**kw) as (_,fence):
   fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_NONBLOCK)
   try:
    i=self.dir_proof(fd)
    def guard():fence();self.dir_proof(fd,i);fence()
    guard();need(not any(n.startswith(self.prefix) for n in os.listdir(fd)));guard();yield fd,guard;guard()
   finally:os.close(fd)
 def named(self,dfd,name):return os.stat(name,dir_fd=dfd,follow_symlinks=False)
 def identity_or_absent(self,dfd,name):
  try:return ident(self.named(dfd,name))
  except FileNotFoundError:return None
 def fd_proof(self,dfd,name,fd,expected=None):
  a=os.fstat(fd);i=ident(a);need(stat.S_ISREG(a.st_mode) and a.st_uid==self.uid and a.st_gid==self.gid and stat.S_IMODE(a.st_mode)==0o600 and a.st_nlink==1 and 0<a.st_size<=MAX_BYTES and self.identity_or_absent(dfd,name)==i and (expected is None or expected==i) and not C.ACL&set(os.listxattr(fd)))
  need(ident(os.fstat(fd))==self.identity_or_absent(dfd,name)==i);return i
 def read_fd(self,dfd,name,fd,guard,expected=None):
  i=self.fd_proof(dfd,name,fd,expected);os.lseek(fd,0,os.SEEK_SET);data=bytearray()
  while len(data)<=MAX_BYTES:
   b=os.read(fd,min(65536,MAX_BYTES+1-len(data)))
   if not b:break
   data.extend(b)
  need(len(data)==i[6]);guard();self.fd_proof(dfd,name,fd,i);need(ident(os.fstat(fd))==self.identity_or_absent(dfd,name)==i);return bytes(data),i
 def capture(self,dfd,guard):
  guard();first=self.identity_or_absent(dfd,self.name)
  if first is None:
   guard();need(self.identity_or_absent(dfd,self.name) is None);return None,None,(),None
  fd=os.open(self.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dfd)
  try:data,i=self.read_fd(dfd,self.name,fd,guard,first)
  finally:os.close(fd)
  events,record=replay(self.role,data);guard();need(self.identity_or_absent(dfd,self.name)==i);return data,i,events,record
 @staticmethod
 def snapshot(data,events,record):return Snapshot(len(events),None if data is None else sha(data),record)
 def anchor_read(self):
  # The separately commissioned role-local anchor adapter must authenticate
  # its immutable genesis and monotonic durable CAS independently of this
  # state file. No caller assertion or state-derived default creates genesis.
  a=self.anchor.read(self.role)
  need((type(a) is AnchorHead and a.valid() and a.role==self.role and a.genesis_sha256==self.genesis_sha256) or (type(a) is AnchorPending and a.valid() and a.before.role==self.role and a.before.genesis_sha256==self.genesis_sha256));return a
 def anchor_head(self,a,capture):
  if type(a) is AnchorPending:raise PendingAnchor("POLICY_STATE_ANCHOR_PENDING")
  data,i,events,_=capture;need(a.generation==len(events) and a.file_sha256==(None if data is None else sha(data)) and a.history_sha256==(None if not events else events[-1]["event_sha256"]) and a.identity==i);return a
 def anchor_assert(self,expected):need(self.anchor_read()==expected)
 def reconcile(self,proof):
  # Only an independently authenticated role-local recovery proof may
  # finish or abort an exact pending anchor. No state-file mutation here.
  need(type(proof) is RecoveryProof and proof.valid())
  attempted=False
  try:
   with self.held() as (dfd,guard):
    pending=self.anchor_read();need(type(pending) is AnchorPending and anchor_digest(pending)==proof.pending_sha256);capture=self.capture(dfd,guard);data,i,events,record=capture
    if proof.disposition=="commit-observed-new":
     need(data is not None and len(events)==pending.generation and sha(data)==pending.file_sha256 and events[-1]["event_sha256"]==pending.history_sha256 and i[:8]==pending.staged_identity)
     # Re-establish file and directory durability before independently
     # committing exact observed new highwater. No replay or new mutation.
     fd=os.open(self.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dfd)
     try:need(self.read_fd(dfd,self.name,fd,guard,i)==(data,i));os.fsync(fd);os.fsync(dfd);need(self.read_fd(dfd,self.name,fd,guard,i)==(data,i))
     finally:os.close(fd)
     head=AnchorHead(self.role,pending.before.genesis_sha256,pending.generation,pending.file_sha256,pending.history_sha256,i)
     self.anchor_assert(pending);attempted=True;need(self.anchor.reconcile(pending,head,proof)==head)
    else:
     head=self.anchor_head(pending.before,capture);self.anchor_assert(pending);attempted=True;need(self.anchor.reconcile(pending,head,proof)==head)
    self.anchor_assert(head);guard();need(self.identity_or_absent(dfd,self.name)==i);root_id=C.identity(os.fstat(dfd));result=self.snapshot(data,events,record)
   self.anchor_assert(head);self.last_name(root_id,i);return result
  except BaseException:
   if attempted:raise AmbiguousCommit('POLICY_ANCHOR_RECONCILE_HOLD') from None
   raise
 def read(self):
  try:
   with self.held() as (dfd,guard):
    observed=self.anchor_read();data,i,events,record=self.capture(dfd,guard);head=self.anchor_head(observed,(data,i,events,record));self.anchor_assert(head);root_id=C.identity(os.fstat(dfd));result=self.snapshot(data,events,record)
   # Conservative post-exit name check after the shared lock primitive
   # completed its final fence. A competing writer may cause safe HOLD.
   self.anchor_assert(head);self.last_name(root_id,i);return result
  except (OSError,ValueError,TypeError,KeyError,AttributeError):raise StoreHold("POLICY_STATE_CUSTODY_HOLD") from None
 def last_name(self,root_id,expected):
  try:
   need(C.identity(self.root.lstat())==root_id and self.root.resolve(strict=True)==self.root)
   try:i=ident((self.root/self.name).lstat())
   except FileNotFoundError:i=None
   need(not any(n.startswith(self.prefix) for n in os.listdir(self.root)) and i==expected and C.identity(self.root.lstat())==root_id)
   try:last=ident((self.root/self.name).lstat())
   except FileNotFoundError:last=None
   need(last==expected and C.identity(self.root.lstat())==root_id)
  except OSError:reject()
 def observe(self,expected,boot,reason,*,fresh_target=False,exact_rollback=False):return self.update(expected,event_observe(boot,reason,fresh_target,exact_rollback))
 def resolve(self,expected,resolution):return self.update(expected,event_resolution(resolution))
 def update(self,expected,event):
  # expected comes from held readback; exact record/file/generation CAS.
  need(type(expected) is Snapshot and type(expected.generation) is int and expected.generation>=0)
  attempted=False
  try:
   with self.held() as (dfd,guard):
    observed=self.anchor_read();data,old,events,record=self.capture(dfd,guard);head=self.anchor_head(observed,(data,old,events,record));self.anchor_assert(head)
    if self.snapshot(data,events,record)!=expected:raise Conflict("POLICY_STATE_CONFLICT")
    link,new_record,decision=chain_event(record,None if not events else events[-1]["event_sha256"],event);new_events=events+(link,);need(len(new_events)<=MAX_HISTORY)
    payload=raw(dict(schema=SCHEMA,role=self.role,generation=len(new_events),history=list(new_events),record_sha256=C.retry_digest(new_record),history_sha256=link["event_sha256"]));need(len(payload)<=MAX_BYTES);need(replay(self.role,payload)==(new_events,new_record))
    name=self.prefix+secrets.token_hex(16);fd=os.open(name,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=dfd)
    try:
     view=memoryview(payload)
     while view:
      n=os.write(fd,view);need(n>0);view=view[n:]
     os.fsync(fd);staged=self.read_fd(dfd,name,fd,guard);need(staged[0]==payload)
     # Reprove exact prior bytes/identity and staged ownership, then last
     # plain canonical destination CAS. No cleanup of any ambiguous leaf.
     need(self.capture(dfd,guard)==(data,old,events,record));need(self.read_fd(dfd,name,fd,guard,staged[1])==staged)
     guard();need({n for n in os.listdir(dfd) if n.startswith(self.prefix)}=={name});need(ident(os.fstat(fd))==self.identity_or_absent(dfd,name)==staged[1]);need(self.identity_or_absent(dfd,self.name)==old)
     pending=AnchorPending(head,len(new_events),sha(payload),link["event_sha256"],staged[1][:8]);need(pending.valid());self.anchor_assert(head)
     # Independent monotonic anchor records exact pending transition before
     # the local state rename. Any uncertain anchor operation stays held.
     attempted=True;need(self.anchor.begin(head,pending)==pending);self.anchor_assert(pending)
     guard();need({n for n in os.listdir(dfd) if n.startswith(self.prefix)}=={name});self.anchor_assert(pending);need(ident(os.fstat(fd))==self.identity_or_absent(dfd,name)==staged[1]);need(self.identity_or_absent(dfd,self.name)==old)
     os.replace(name,self.name,src_dir_fd=dfd,dst_dir_fd=dfd)
     # rename changes ctime; exact staged object identity and bytes remain.
     after=os.fstat(fd);need(C.identity(after)==staged[1][:6] and after.st_size==len(payload));os.fsync(dfd)
     final=self.read_fd(dfd,self.name,fd,guard,ident(after));need(final[0]==payload and replay(self.role,final[0])==(new_events,new_record))
     guard();need(not any(n.startswith(self.prefix) for n in os.listdir(dfd)));need(ident(os.fstat(fd))==self.identity_or_absent(dfd,self.name)==final[1]);newhead=AnchorHead(self.role,head.genesis_sha256,len(new_events),sha(payload),link["event_sha256"],final[1]);need(newhead.valid());self.anchor_assert(pending);need(self.anchor.commit(pending,newhead)==newhead);self.anchor_assert(newhead);guard();need(ident(os.fstat(fd))==self.identity_or_absent(dfd,self.name)==final[1]);root_id=C.identity(os.fstat(dfd));result=Result(self.snapshot(payload,new_events,new_record),decision)
    finally:os.close(fd)
   self.anchor_assert(newhead);self.last_name(root_id,final[1]);return result
  except BaseException as exc:
   if attempted:raise AmbiguousCommit("POLICY_STATE_POST_REPLACE_HOLD") from None
   if isinstance(exc,(OSError,ValueError,TypeError,KeyError,AttributeError)) and not isinstance(exc,(StoreHold,C.Hold)):raise StoreHold("POLICY_STATE_CUSTODY_HOLD") from None
   raise
