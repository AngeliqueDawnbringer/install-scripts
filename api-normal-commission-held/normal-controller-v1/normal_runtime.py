"""Held actual LocalOps normal-only runtime seam and source admission.

The independently signed target and normal controller package pins are
uncommissioned. No optional owner scope, vault, or feature activation.
"""
import hashlib,os,re,stat
from copy import deepcopy
from pathlib import Path
import normal_plan as N
import normal_receive as R
import normal_target as T
import normal_authority as A
import normal_apply as Q
import first_target as F
import runtime_adapter as L
import controller as C
READY=False
NORMAL_ROOT=L.ROOT/'normal-controller-v1'
SOURCE=L.ROOT/'roll.py'
SOURCE_INTENT=L.ROOT/'api-normal-controller-source-intent.json'
SOURCE_COMMITTED=L.ROOT/'api-normal-controller-source-committed.json'
SOURCE_WITNESS=L.ROOT/'api-normal-controller-source-completion-witness.json'
OPTIONAL_INTENT=L.ROOT/'api-controller-source-intent.json'
OPTIONAL_COMMITTED=L.ROOT/'api-controller-source-committed.json'
MODE='normal-existing-v1'
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(x):return type(x) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',x) is not None
def absent(path):
    # No read of any old optional marker contents. Metadata-only denial.
    try:path.lstat()
    except FileNotFoundError:return
    N.need(False,'SOURCE_JOURNAL_PRESENT')
def pins(roll):
    # Package hash lives in distinct controller launcher, not a member of its
    # own hash. The launcher source hash is independently stored by adopter
    # in the root-owned committed marker. Avoid a circular self hash.
    p=(roll.NORMAL_PACKAGE_SHA,roll.NORMAL_RECEIPT_SHA,roll.NORMAL_SELF_SHA)
    N.need(READY is True and all(hx(x) for x in p),'COMMITTED_NORMAL_PINS')
    return p
def read_package(roll):
    package_sha,receipt_sha,_=pins(roll)
    manifest=roll.trusted_read(NORMAL_ROOT/'SHA256SUMS')
    N.need(sha(manifest)==package_sha,'NORMAL_PACKAGE_SHA')
    members={}
    for line in manifest.decode('ascii').splitlines():
        digest,name=line.split('  ',1)
        N.need(hx(digest) and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)',name) and name not in members,'NORMAL_PACKAGE_MEMBER')
        members[name]=digest
    N.need(set(members)=={'normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py'},'NORMAL_PACKAGE_CLOSURE')
    N.need({p.name for p in NORMAL_ROOT.iterdir()}==set(members)|{'SHA256SUMS'},'NORMAL_PACKAGE_FILE_SET')
    files={n:roll.trusted_read(NORMAL_ROOT/n) for n in members}
    N.need(all(sha(files[n])==members[n] for n in members) and sha(files['normal-target-receipt.json'])==receipt_sha,'NORMAL_PACKAGE_BYTES')
    N.need(roll.trusted_read(NORMAL_ROOT/'SHA256SUMS')==manifest,'NORMAL_PACKAGE_DRIFT')
    return files

def current_completion(raw):
    # Independent root-private witness avoids a recursive marker self pin.
    # Exact completion bytes and its actual inode must both remain bound.
    before=SOURCE_COMMITTED.lstat();seen=L.identity(before)
    N.need(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode)==0o600 and before.st_nlink==1 and L.read(SOURCE_COMMITTED,65536)==raw and L.identity(SOURCE_COMMITTED.lstat())==seen,'NORMAL_COMMITTED_MARKER_CUSTODY')
    witness_before=SOURCE_WITNESS.lstat();witness_id=L.identity(witness_before)
    N.need(stat.S_ISREG(witness_before.st_mode) and stat.S_IMODE(witness_before.st_mode)==0o600 and witness_before.st_nlink==1,'NORMAL_COMPLETION_WITNESS_CUSTODY')
    witness=L.read(SOURCE_WITNESS,65536)
    expected={'schema':'api-normal-controller-source-completion-witness-v1','completion_sha256':sha(raw),'completion_identity':list(seen)}
    N.need(witness==L.raw(expected) and L.identity(SOURCE_WITNESS.lstat())==witness_id and L.identity(SOURCE_COMMITTED.lstat())==seen,'NORMAL_COMPLETION_WITNESS')
    return witness,seen,witness_id

def current_source_identity(roll,source_sha):
    # Source marker must authorize the actual installed inode, not only
    # identical bytes written by an unrelated replacement.
    before=SOURCE.lstat()
    N.need(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode)==0o700 and before.st_nlink==1 and sha(roll.trusted_read(SOURCE))==source_sha,'CURRENT_NORMAL_SOURCE')
    expected=L.identity(before)
    N.need(L.identity(SOURCE.lstat())==expected,'NORMAL_SOURCE_IDENTITY_DRIFT')
    return list(expected)

def validate_committed(raw,roll,fds,package,packet):
    N.need(type(raw) is bytes and 0<len(raw)<=65536,'NORMAL_COMMITTED_BYTES')
    package_sha,receipt_sha,source_sha=pins(roll)
    obj=L.strict(raw)
    fields={'schema','mode','source_sha256','source_identity','package_sha256','receipt_sha256','initial_state_sha256','initial_packet_sha256','boot_id','lock_identities','edge_source'}
    N.need(type(obj) is dict and set(obj)==fields and L.raw(obj)==raw and obj['schema']=='api-normal-controller-source-committed-v3' and obj['mode']==MODE,'NORMAL_COMMITTED_SCHEMA')
    N.need(obj['source_sha256']==source_sha and obj['package_sha256']==package_sha and obj['receipt_sha256']==receipt_sha and hx(obj['initial_state_sha256']) and hx(obj['initial_packet_sha256']),'NORMAL_COMMITTED_PINS')
    N.need(type(obj['source_identity']) is list and len(obj['source_identity'])==9 and all(type(x) is int for x in obj['source_identity']) and obj['source_identity']==current_source_identity(roll,source_sha),'NORMAL_COMMITTED_SOURCE_IDENTITY')
    # Explicit first source commission boot only. Later reboot needs its
    # own reviewed no-vault boot reattestation; never treat old OFDs as current.
    N.need(obj['boot_id']==roll.source_boot_id() and obj['lock_identities']==roll.source_lock_identities(fds),'NORMAL_BOOT_LOCKS')
    if packet is not None:
        N.need(type(packet) is dict and packet.get('mode')==N.NORMAL and packet.get('schema')=='api-normal-stage-authority-v1' and packet.get('target',{}).get('receipt_sha256')==receipt_sha,'NORMAL_PACKET')
    F.source(obj['edge_source'])
    N.need(sha(package['normal-target-receipt.json'])==receipt_sha,'NORMAL_RECEIPT')
    return obj

class NormalOps(L.LocalOps):
    # Existing typed call/job/finalize implementation inherited byte-exact.
    # No optional Authority constructor is used by this class.
    def __init__(self,fds,fence,authority,roll,base,fresh,legacy,runner):
        super().__init__(fds,fence,authority,runner=runner)
        self.roll=roll;self.base=base;self.fresh=fresh;self.legacy=legacy
        self.builder=None;self.bound_source=None
    def committed(self,packet=None):
        self.checked()
        N.need(READY is True and T.READY is True,'NORMAL_SOURCE_NOT_COMMISSIONED')
        for path in (SOURCE_INTENT,OPTIONAL_INTENT,OPTIONAL_COMMITTED):absent(path)
        _,_,source_sha=pins(self.roll)
        before_identity=current_source_identity(self.roll,source_sha)
        package=read_package(self.roll);receipt=L.read(SOURCE_COMMITTED,65536)
        N.need(stat.S_IMODE(SOURCE_COMMITTED.lstat().st_mode)==0o600,'NORMAL_MARKER_MODE');completion=current_completion(receipt)
        obj=validate_committed(receipt,self.roll,self.fds,package,packet)
        N.need(L.read(SOURCE_COMMITTED,65536)==receipt and read_package(self.roll)==package and current_source_identity(self.roll,source_sha)==before_identity==obj['source_identity'] and current_completion(receipt)==completion,'NORMAL_SOURCE_DRIFT')
        for path in (SOURCE_INTENT,OPTIONAL_INTENT,OPTIONAL_COMMITTED):absent(path)
        self.checked();return obj,package
    def verify_normal_committed_source(self,packet=None):
        obj,package=self.committed(packet)
        if packet is not None:
            N.need(sha(L.raw(packet))==obj['initial_packet_sha256'] and packet['initial_state_sha256']==obj['initial_state_sha256'],'NORMAL_INITIAL_BINDING')
        actual=self.fresh.fresh_edge_identity(L);expected=self.base.source_proof(actual)
        N.need(expected['manifest_sha256']==obj['edge_source']['manifest_sha256'] and expected['marker_sha256']==obj['edge_source']['marker_sha256'] and expected['water_sha256']==obj['edge_source']['water_sha256'],'NORMAL_EDGE_SOURCE')
        self.bound_source=(obj,package,actual)
        self.checked();return True
    def observe_normal_pair(self):
        self.checked();N.need(self.builder is not None and self.bound_source is not None,'NORMAL_SCOPE')
        obj,package,edge=self.bound_source
        N.need(self.committed()==(obj,package) and self.fresh.fresh_edge_identity(L)==edge,'NORMAL_SOURCE_DRIFT')
        s=self.read();N.normal_stable(s)
        pair=self.pair();vector=pair[0];N.need(C.compatible_pair(*pair) and vector['api']==s['active'],'NORMAL_FRONT')
        active=self.builder.retained(s['active'],s,active=True);retained=R.retained_diagnostic(self.builder,s['previous'],s,vector['api'])
        N.need(active is not None and retained is not None,'NORMAL_PAIR')
        self.builder.verify_active(active);act=self.authority.signed_observation(active);ina=self.authority.signed_inactive_observation(retained,s,vector['api']);doc,_,aj,_=act;_,_,rj,_=ina
        N.need(aj==(True,True) and rj==(False,False) and T.order([doc['run'],doc['attempt']])<=T.order(s['order']),'NORMAL_JOB_ORDER')
        ident=R.normal_pair_identity(self.base,L,pair);expected=self.base.source_proof(edge)
        snap=self.authority.broker_snapshot();enrollment=self.authority.enrollment_observation(active,retained,act,ina)
        def mounts(signed):return {role:sorted(row['Mounts'],key=lambda x:x['Destination']) for role,row in signed[1].items()}
        out={'state':s,'active':active,'retained':retained,'source':dict(manifest_sha256=expected['manifest_sha256'],marker_sha256=expected['marker_sha256'],water_sha256=expected['water_sha256'],pair_sha256=sha(ident),package_sha256=self.fresh.PACKAGE),'snapshot':snap,'active_mounts':mounts(act),'retained_mounts':mounts(ina),'selected':vector['api'],'active_jobs':[True,True],'retained_jobs':[False,False],'enrollment':enrollment}
        N.normal_observation(out)
        N.need(self.read()==s and R.normal_pair_identity(self.base,L,self.pair())==ident and self.fresh.fresh_edge_identity(L)==edge and self.committed()==(obj,package),'NORMAL_FINAL_DRIFT')
        self.checked();return deepcopy(out)
