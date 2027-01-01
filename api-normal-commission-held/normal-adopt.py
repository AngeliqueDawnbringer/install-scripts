"""Held actual normal-only source adoption transaction, separate optional mode.

This adopts controller source only, under same paused service/four OFDs. No
container start, registry mutation, pointer, timer or vault operation.
"""
import os,re,secrets,stat
from pathlib import Path
import normal_plan as N
import normal_receive as R
import normal_runtime as U
import runtime_adapter as L
READY=False
NORMAL_SOURCE_SHA='7541454b0100eefc6ddffbc9cec80638031032bd2cd012de763e3a738562e605'
NORMAL_PACKAGE_SHA='71a7a2888fc779031c680b7510f55b0c1e0ebadcd330ad35855f8d955ac66a5d'
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
def need(ok,name):N.need(ok,name)
def sha(b):return U.sha(b)
def write_new_package(local,adopter,data,checks):
    # Existing exclusive source-directory operation, never replace foreign.
    dst=U.NORMAL_ROOT
    if local.exists(dst):
        need({p.name for p in dst.iterdir()}==set(data) and all(local.read(dst/n)==v for n,v in data.items()),'PREEXISTING_NORMAL_PACKAGE')
        return
    local.lineage(U.L.ROOT);temp=U.L.ROOT/('.normal-controller-'+secrets.token_hex(16));temp.mkdir(mode=0o700)
    created=[]
    try:
        for name,value in data.items():
            need(re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)|SHA256SUMS',name) is not None and type(value) is bytes,'PACKAGE_MEMBER')
            p=temp/name
            with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(value);f.flush();os.fsync(f.fileno())
            created.append(p);need(local.read(p)==value,'PACKAGE_WRITE')
        need({p.name for p in temp.iterdir()}==set(data),'PACKAGE_FILE_SET')
        local.syncdir(temp/'SHA256SUMS');checks();need(not local.exists(dst),'PACKAGE_COLLISION')
        adopter.rename_new(temp,dst);local.syncdir(dst)
        need({p.name for p in dst.iterdir()}==set(data) and all(local.read(dst/n)==v for n,v in data.items()),'PACKAGE_READBACK')
    finally:
        if temp.exists():
            for p in created:
                if p.exists() and local.read(p)==data[p.name]:p.unlink()
            if not any(temp.iterdir()):temp.rmdir()

def preserve_late_hold(local,normal_source,intent,complete):
    # Context exit may fail after both committed marker and intent unlink.
    # Only the exact source and exact marker created by this invocation
    # permit sticky reestablishment. Foreign markers/source are untouched.
    if intent is None or complete is None:return
    if local.exists(U.SOURCE_INTENT):
        need(local.read(U.SOURCE_INTENT)==intent,'FOREIGN_NORMAL_INTENT')
        return
    if not local.exists(U.SOURCE_COMMITTED):return
    local.lineage(U.L.ROOT)
    need(local.read(U.SOURCE_COMMITTED)==complete and stat.S_IMODE(U.SOURCE_COMMITTED.lstat().st_mode)==0o600 and local.read(U.SOURCE)==normal_source,'FOREIGN_NORMAL_COMPLETION')
    try:
        local.backup(U.SOURCE_INTENT,intent)
        need(local.read(U.SOURCE_INTENT)==intent,'NORMAL_LATE_HOLD')
    except BaseException:
        # If our exclusive intent cannot be restored, revoke only our
        # exact committed marker with the existing root-safe remove_exact.
        if not local.exists(U.SOURCE_INTENT):
            need(local.read(U.SOURCE_COMMITTED)==complete and local.read(U.SOURCE)==normal_source,'FOREIGN_NORMAL_COMPLETION')
            local.remove_exact(U.SOURCE_COMMITTED,complete)
        raise

def commission(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,normal_source,normal_package,expected_stage_packet):
    # Fixed exact pins supplied ONLY by future independently reviewed package.
    # No generic raw user input; literal off in current proposed source.
    need(READY is True and R.READY is True and U.READY is True and all(U.hx(x) for x in (NORMAL_SOURCE_SHA,NORMAL_PACKAGE_SHA,NORMAL_RECEIPT_SHA)),'NORMAL_ADOPT_NOT_COMMISSIONED')
    need(type(normal_source) is bytes and sha(normal_source)==NORMAL_SOURCE_SHA and type(normal_package) is dict and sha(normal_package['SHA256SUMS'])==NORMAL_PACKAGE_SHA and sha(receipt)==NORMAL_RECEIPT_SHA and normal_package['normal-target-receipt.json']==receipt,'EXACT_NORMAL_SOURCE_PACKAGE')
    manifest=normal_package['SHA256SUMS'];pins={}
    for line in manifest.decode('ascii').splitlines():
        digest,name=line.split('  ',1);need(U.hx(digest) and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)',name) and name not in pins,'MANIFEST')
        pins[name]=digest
    need(set(pins)=={'normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py'} and set(normal_package)==set(pins)|{'SHA256SUMS'} and all(sha(normal_package[n])==v for n,v in pins.items()),'PACKAGE_CLOSURE')
    intent=None;complete=None;old=None
    try:
        with adapter.held_app_locks() as (fds,fence):
            def lock():fence(tuple(map(str,adapter.LOCKS)))
            def no_old_optional():U.absent(U.OPTIONAL_INTENT);U.absent(U.OPTIONAL_COMMITTED)
            lock();adopter.paused(local);package_guard();no_old_optional();U.absent(U.SOURCE_INTENT);U.absent(U.SOURCE_COMMITTED)
            before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
            need(sha(old)==adopter.OLD,'LEGACY_SOURCE')
            def stable(expected):
                lock();adopter.paused(local);package_guard();no_old_optional()
                need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==expected,'NORMAL_SOURCE_STATE_DRIFT')
            def blank():
                stable(old);U.absent(U.SOURCE_INTENT);U.absent(U.SOURCE_COMMITTED)
            def stored():
                need(local.exists(U.NORMAL_ROOT) and {p.name for p in U.NORMAL_ROOT.iterdir()}==set(normal_package) and all(local.read(U.NORMAL_ROOT/n)==v for n,v in normal_package.items()),'NORMAL_STORED_PACKAGE_DRIFT')
            def pending(expected):
                stable(expected);stored();need(local.read(U.SOURCE_INTENT)==intent,'NORMAL_INTENT_DRIFT');U.absent(U.SOURCE_COMMITTED)
            def prove(expected,guard):
                return R.normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,sha(expected),guard)
            blank();packet=prove(old,blank);need(type(expected_stage_packet) is dict and L.raw(packet)==L.raw(expected_stage_packet),'PREFETCH_REPROOF_DRIFT')
            adopter.stage_locked(local,root,'--stage',lock);blank()
            write_new_package(local,adopter,normal_package,blank);blank();stored();need(prove(old,blank)==packet,'NORMAL_RECEIVE_DRIFT')
            local.backup(adopter.CURRENT.with_name(adopter.CURRENT.name+'.before-'+sha(old)),old);blank()
            body=dict(mode=U.MODE,source_sha256=NORMAL_SOURCE_SHA,package_sha256=NORMAL_PACKAGE_SHA,receipt_sha256=NORMAL_RECEIPT_SHA,initial_state_sha256=packet['initial_state_sha256'],initial_packet_sha256=sha(L.raw(packet)),boot_id=roll.source_boot_id(),lock_identities=roll.source_lock_identities(fds),edge_source=packet['source'])
            intent=L.raw(dict(body,schema='api-normal-controller-source-intent-v1'));complete=L.raw(dict(body,schema='api-normal-controller-source-committed-v1'))
            local.backup(U.SOURCE_INTENT,intent);pending(old)
            try:
                local.replace(adopter.CURRENT,old,normal_source);pending(normal_source)
                need(prove(normal_source,lambda:pending(normal_source))==packet,'FINAL_NORMAL_RECEIVE_DRIFT')
                pending(normal_source);local.backup(U.SOURCE_COMMITTED,complete)
                need(local.read(U.SOURCE_COMMITTED)==complete and stat.S_IMODE(U.SOURCE_COMMITTED.lstat().st_mode)==0o600,'NORMAL_MARKER_CUSTODY')
                stable(normal_source);need(local.read(U.SOURCE_INTENT)==intent,'NORMAL_INTENT_DRIFT')
                U.SOURCE_INTENT.unlink();local.syncdir(U.SOURCE_INTENT);U.absent(U.SOURCE_INTENT)
                def committed_guard():
                    stable(normal_source);stored();U.absent(U.SOURCE_INTENT);need(local.read(U.SOURCE_COMMITTED)==complete and roll.source_boot_id()==body['boot_id'] and roll.source_lock_identities(fds)==body['lock_identities'],'NORMAL_COMMIT_DRIFT')
                need(prove(normal_source,committed_guard)==packet,'FINAL_NORMAL_PROOF');committed_guard()
            except BaseException:
                # Never silently adopt/replay/clean unknown source or journal.
                # Sticky exact intent survives failures, including final unlink.
                if not local.exists(U.SOURCE_INTENT):
                    local.backup(U.SOURCE_INTENT,intent)
                need(local.read(U.SOURCE_INTENT)==intent,'NORMAL_INTENT_STICKY_HOLD')
                raise
    except BaseException:
        preserve_late_hold(local,normal_source,intent,complete)
        raise
    return {'schema':'api-normal-source-adoption-readback-v1','source_applied':True,'timer_started':False,'activation_authorized':False,'publication_authorized':False}
