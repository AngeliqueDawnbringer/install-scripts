"""Held, reusable updater behavior V1. No entrypoint or automatic authority.
Role adapters must authenticate signed source, local state and actual runtime.
This module is not an installer and cannot be invoked to apply a release.
"""
from __future__ import annotations
import contextlib,errno,fcntl,math,os,re,stat,time,hashlib,json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
READY=False
ABI=1
LOCK_WAIT=10
LOCK_BUDGET=300
BACKOFF=(120,300,600,900,1800,3600,7200,14400,28800,43200,86400,172800)
ACL=frozenset(("system.posix_acl_access","system.posix_acl_default","security.capability"))
class Reason(str,Enum):
 LOCK_BUSY_TIMEOUT="LOCK_BUSY_TIMEOUT"
 LOCK_CUSTODY="LOCK_CUSTODY"
 CLOCK_CUSTODY="CLOCK_CUSTODY"
 SOURCE_CUSTODY="SOURCE_CUSTODY"
 UNKNOWN_STATE="UNKNOWN_STATE"
 MANUAL_HOLD="MANUAL_HOLD"
 INTEGRITY_HOLD="INTEGRITY_HOLD"
 HEALTH_ROLLED_BACK="HEALTH_ROLLED_BACK"
 TRANSPORT_UNAVAILABLE="TRANSPORT_UNAVAILABLE"
class Hold(RuntimeError):
 def __init__(self,reason):
  if type(reason) is not Reason:raise TypeError("invalid reason")
  self.reason=reason;super().__init__(reason.value)
class Deferred(Hold):
 exit_code=75
class _Busy(Exception):pass
def need(ok,reason):
 if not ok:raise Hold(reason)
def sha(v):return type(v) is str and re.fullmatch(r"(?!0+$)[a-f0-9]{64}",v) is not None
def integer(v):return type(v) is int and v>=0
def identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink)
class Clock:
 def __init__(self,read):self.read=read;self.last=None;self.start=self.now()
 def now(self):
  x=self.read();need(type(x) in (float,int) and math.isfinite(x) and x>=0 and (self.last is None or x>=self.last),Reason.CLOCK_CUSTODY);self.last=x;return x
 def remaining(self):return LOCK_BUDGET-(self.now()-self.start)
@contextlib.contextmanager
def app_locks(paths,*,lineage,uid=0,gid=0,clock=time.monotonic,sleep=time.sleep,report=lambda *_:None):
 # Existing finite per-role lock set only. No path creation/truncation,
 # no inherited peer locks, no retry after body or integrity failure.
 need(type(paths) is tuple and 0<len(paths)<=16 and len(set(paths))==len(paths) and all(type(p) is type(Path()) and p.is_absolute() for p in paths),Reason.LOCK_CUSTODY)
 need(integer(uid) and integer(gid) and callable(lineage),Reason.LOCK_CUSTODY)
 known={};C=Clock(clock);busy=False
 def pathproof(p,want=None):
  lineage(p.parent);a=p.lstat();i=identity(a)
  need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_gid==gid and stat.S_IMODE(a.st_mode)==0o600 and a.st_nlink==1 and (want is None or want==i),Reason.LOCK_CUSTODY)
  need(not ACL&set(os.listxattr(p,follow_symlinks=False)),Reason.LOCK_CUSTODY)
  lineage(p.parent);need(identity(p.lstat())==i,Reason.LOCK_CUSTODY);return i
 def proof_known():
  for p,i in known.items():pathproof(p,i)
  need(all(identity(p.lstat())==i for p,i in known.items()),Reason.LOCK_CUSTODY)
 def proof_fd(p,fd,i):
  need(identity(os.fstat(fd))==pathproof(p,i) and not ACL&set(os.listxattr(fd)),Reason.LOCK_CUSTODY)
  need(identity(os.fstat(fd))==identity(p.lstat())==i,Reason.LOCK_CUSTODY)
 def safe(call):
  try:return call()
  except Hold:raise
  except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError):raise Hold(Reason.LOCK_CUSTODY) from None
 def expire(fence=None):
  need(busy,Reason.LOCK_CUSTODY);safe(proof_known)
  if fence is not None:safe(fence)
  raise Deferred(Reason.LOCK_BUSY_TIMEOUT)
 @contextlib.contextmanager
 def once():
  with contextlib.ExitStack() as stack:
   proof_known();rows=[]
   for p in paths:
    i=pathproof(p,known.get(p));fd=os.open(p,os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK);stack.callback(os.close,fd);proof_fd(p,fd,i);known[p]=i;proof_known()
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError as exc:
     if exc.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise
     proof_fd(p,fd,i);proof_known()
     for q,prev,j in rows:proof_fd(q,prev,j)
     raise _Busy() from None
    rows.append((p,fd,i))
   def fence():
    proof_known()
    for p,fd,i in rows:proof_fd(p,fd,i)
   fence();yield tuple(fd for _,fd,_ in rows),fence
 with contextlib.ExitStack() as stack:
  while True:
   if C.remaining()<=0:expire()
   try:held=stack.enter_context(once())
   except _Busy:
    busy=True;remain=C.remaining()
    if remain<=0:expire()
    wait=min(LOCK_WAIT,remain);report(int(wait),int(remain));sleep(wait)
    if C.remaining()<=0:expire()
    continue
   except Hold:raise
   except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError):raise Hold(Reason.LOCK_CUSTODY) from None
   if C.remaining()<=0:expire(held[1])
   break
  yield held
  safe(held[1])
HARD_REASONS=frozenset((Reason.INTEGRITY_HOLD,Reason.MANUAL_HOLD,Reason.UNKNOWN_STATE,Reason.LOCK_CUSTODY,Reason.CLOCK_CUSTODY,Reason.SOURCE_CUSTODY))
@dataclass(frozen=True)
class Resolution:
 reason:Reason
 prior_sha256:str
 evidence_sha256:str
 manual_approval_sha256:str|None=None
 def valid(self):
  return type(self.reason) is Reason and self.reason in HARD_REASONS and sha(self.prior_sha256) and sha(self.evidence_sha256) and (sha(self.manual_approval_sha256) if self.reason is Reason.MANUAL_HOLD else self.manual_approval_sha256 is None)
@dataclass(frozen=True)
class RetryRecord:
 boot:str
 step:int
 total:int
 reason:Reason
 observed:frozenset[Reason]
 unresolved:frozenset[Reason]
 resolutions:tuple[Resolution,...]=()
 def valid(self):
  return (sha(self.boot) and integer(self.step) and self.step<len(BACKOFF) and integer(self.total) and self.total>=1 and type(self.reason) is Reason
          and type(self.observed) is frozenset and all(type(x) is Reason for x in self.observed) and self.reason in self.observed and len(self.observed)<=len(Reason)
          and type(self.unresolved) is frozenset and all(type(x) is Reason for x in self.unresolved) and self.unresolved<=self.observed&HARD_REASONS and self.total>=len(self.observed) and self.step<self.total
          and type(self.resolutions) is tuple and len(self.resolutions)<=len(HARD_REASONS) and all(type(x) is Resolution and x.valid() and x.reason in self.observed for x in self.resolutions)
          and tuple(x.reason.value for x in self.resolutions)==tuple(sorted({x.reason.value for x in self.resolutions}))
          and (self.observed&HARD_REASONS)-self.unresolved<={x.reason for x in self.resolutions})
def retry_digest(record):
 need(type(record) is RetryRecord and record.valid(),Reason.INTEGRITY_HOLD)
 data={"schema":"dawn-updater-retry-v1","boot":record.boot,"step":record.step,"total":record.total,"reason":record.reason.value,"observed":sorted(x.value for x in record.observed),"unresolved":sorted(x.value for x in record.unresolved),"resolutions":[{"reason":x.reason.value,"prior_sha256":x.prior_sha256,"evidence_sha256":x.evidence_sha256,"manual_approval_sha256":x.manual_approval_sha256} for x in record.resolutions]}
 return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def resolve_hard(prior,resolution):
 # Only a role adapter may authenticate a reason-specific proof and, for
 # MANUAL_HOLD, explicit approval. This pure projection checks exact
 # binding, not signature/approval authenticity or mutation authority.
 need(type(prior) is RetryRecord and prior.valid() and type(resolution) is Resolution and resolution.valid() and resolution.reason in prior.unresolved and resolution.prior_sha256==retry_digest(prior),Reason.INTEGRITY_HOLD)
 latest={x.reason:x for x in prior.resolutions};latest[resolution.reason]=resolution
 result=RetryRecord(prior.boot,prior.step,prior.total,prior.reason,prior.observed,prior.unresolved-{resolution.reason},tuple(latest[k] for k in sorted(latest,key=lambda x:x.value)))
 need(result.valid(),Reason.INTEGRITY_HOLD);return result
@dataclass(frozen=True)
class RetryDecision:
 record:RetryRecord
 delay_seconds:int
 action:str
 def __post_init__(self):need(self.action in ("read-only-reevaluate","retry-eligible-after-fresh-admission"),Reason.INTEGRITY_HOLD)
def next_retry(prior,boot,reason,*,fresh_target=False,exact_rollback=False):
 # No retry authorizes mutation. Existing durable adapter must validate
 # persisted typed state with root-private atomic custody before calling.
 need(sha(boot) and type(reason) is Reason and type(fresh_target) is bool and type(exact_rollback) is bool,Reason.INTEGRITY_HOLD)
 if prior is not None:need(type(prior) is RetryRecord and prior.valid(),Reason.INTEGRITY_HOLD)
 step=0 if prior is None or boot!=prior.boot else min(prior.step+1,len(BACKOFF)-1)
 total=1 if prior is None else prior.total+1
 observed=(frozenset() if prior is None else prior.observed)|{reason}
 unresolved=(frozenset() if prior is None else prior.unresolved)|({reason} if reason in HARD_REASONS else set())
 record=RetryRecord(boot,step,total,reason,observed,unresolved,() if prior is None else prior.resolutions)
 need(record.valid(),Reason.INTEGRITY_HOLD)
 # No elapsed time, success observation, softer reason or reboot erases a
 # different unresolved hard veto. Resolution never grants apply authority.
 eligible=not unresolved and ((reason in (Reason.LOCK_BUSY_TIMEOUT,Reason.TRANSPORT_UNAVAILABLE) and fresh_target) or (reason is Reason.HEALTH_ROLLED_BACK and fresh_target and exact_rollback))
 return RetryDecision(record,BACKOFF[step],"retry-eligible-after-fresh-admission" if eligible else "read-only-reevaluate")
@dataclass(frozen=True)
class SourceIdentity:
 source:str
 package:str
 marker:str
 witness:str
 state:str
 def valid(self):return all(sha(x) for x in (self.source,self.package,self.marker,self.witness,self.state))
def source_outcome(first,last,expected):
 # These are *already authenticated* role-adapter readbacks, not a way
 # to authenticate source from supplied strings. Exact repeated custody.
 need(all(type(v) is SourceIdentity and v.valid() for v in (first,last,expected)),Reason.SOURCE_CUSTODY)
 need(first==last==expected,Reason.SOURCE_CUSTODY)
 return "SOURCE_ALREADY_CURRENT"
@dataclass(frozen=True)
class RoleIdentity:
 container:str
 image_config:str
 running:bool
 def valid(self):return sha(self.container) and sha(self.image_config) and type(self.running) is bool
class Presence(str,Enum):ABSENT="absent";UNKNOWN="unknown"
class Reconcile(str,Enum):EXACT="exact";MISSING="missing";FOREIGN="foreign";UNKNOWN="unknown"
def reconcile_roles(expected,observed):
 # Pure classification only; never authorizes a repair/delete/start.
 need(type(expected) is dict and type(observed) is dict and 0<len(expected)<=32 and all(type(k) is str and re.fullmatch(r"[a-z][a-z0-9-]{0,31}",k) and type(v) is RoleIdentity and v.valid() for k,v in expected.items()),Reason.UNKNOWN_STATE)
 need(set(observed)<=set(expected),Reason.UNKNOWN_STATE)
 need(len({v.container for v in expected.values()})==len(expected),Reason.UNKNOWN_STATE)
 out={}
 for k,v in expected.items():
  x=observed.get(k,Presence.UNKNOWN)
  if x is Presence.UNKNOWN:out[k]=Reconcile.UNKNOWN
  elif x is Presence.ABSENT:out[k]=Reconcile.MISSING
  elif type(x) is RoleIdentity and x.valid():out[k]=Reconcile.EXACT if x==v else Reconcile.FOREIGN
  else:raise Hold(Reason.UNKNOWN_STATE)
 return out
