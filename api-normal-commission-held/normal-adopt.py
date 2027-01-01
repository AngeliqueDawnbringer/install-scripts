"""Held actual normal-only source adoption transaction, separate optional mode.

This adopts controller source only, under same paused service/four OFDs. No
container start, registry mutation, pointer, timer or vault operation.
"""
import os,re,secrets,stat,contextlib
from pathlib import Path
import normal_plan as N
import normal_receive as R
import normal_runtime as U
import runtime_adapter as L
READY=False
NORMAL_SOURCE_SHA='9c18f4231960924e445c904cc8607f1e4bd72d84043014878e99d318aec991d9'
NORMAL_PACKAGE_SHA='b0f33250f674acb0214828bf14002d7df10c7cda0e6f7deea2322e7e652cf920'
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
def need(ok,name):N.need(ok,name)
def sha(b):return U.sha(b)
def staged_identity(local,folder,data,folder_id,pins):
    local.lineage(folder)
    need(L.identity(folder.lstat())[:6]==folder_id and {p.name for p in folder.iterdir()}==set(data) and set(pins)==set(data),'STAGED_DIRECTORY_IDENTITY')
    for name,value in data.items():
        path=folder/name
        need(L.identity(path.lstat())==pins[name] and local.read(path)==value and L.identity(path.lstat())==pins[name],'STAGED_FILE_IDENTITY')
    need(L.identity(folder.lstat())[:6]==folder_id and {p.name for p in folder.iterdir()}==set(data),'STAGED_DIRECTORY_DRIFT')

def stage_legacy_locked(local,adopter,source,checks):
    # The exact existing adopter exposes stage(), which re-acquires app
    # locks. The ordinary source transaction already owns those four OFDs;
    # copy its package-only verify-or-stage seam, never acquire again.
    dst=adopter.DST
    need(dst==U.L.ROOT/'typed-controller-v1' and adopter.CURRENT==U.SOURCE and adopter.STATE==U.L.STATE,'LEGACY_STAGE_SCOPE')
    data=adopter.package(local,source);checks()
    if local.exists(dst):
        need(adopter.package(local,dst)==data,'LEGACY_STAGE_EXISTING_DRIFT');checks();return
    local.lineage(U.L.ROOT);temp=U.L.ROOT/('.typed-controller-'+secrets.token_hex(16));temp.mkdir(mode=0o700)
    folder_id=L.identity(temp.lstat())[:6];pins={}
    try:
        for name,value in data.items():
            p=temp/name
            with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(value);f.flush();os.fsync(f.fileno());pins[name]=L.identity(os.fstat(f.fileno()))
            need(local.read(p)==value and L.identity(p.lstat())==pins[name],'LEGACY_STAGE_WRITE')
        need(adopter.package(local,temp)==data,'LEGACY_STAGE_PACKAGE')
        local.syncdir(temp/'SHA256SUMS');checks();staged_identity(local,temp,data,folder_id,pins);need(not local.exists(dst),'LEGACY_STAGE_COLLISION')
        adopter.rename_new(temp,dst);local.syncdir(dst)
        need(adopter.package(local,dst)==data,'LEGACY_STAGE_READBACK');staged_identity(local,dst,data,folder_id,pins);checks()
    except BaseException:
        # Exact root-private quarantine retained on failure. Never delete
        # temporary leaves by bytes or after an ambiguous lock/identity.
        raise

def write_new_package(local,adopter,data,checks):
    # Existing exclusive source-directory operation, never replace foreign.
    dst=U.NORMAL_ROOT
    if local.exists(dst):
        need({p.name for p in dst.iterdir()}==set(data) and all(local.read(dst/n)==v for n,v in data.items()),'PREEXISTING_NORMAL_PACKAGE')
        return
    local.lineage(U.L.ROOT);temp=U.L.ROOT/('.normal-controller-'+secrets.token_hex(16));temp.mkdir(mode=0o700)
    folder_id=L.identity(temp.lstat())[:6];pins={}
    try:
        for name,value in data.items():
            need(re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)|SHA256SUMS',name) is not None and type(value) is bytes,'PACKAGE_MEMBER')
            p=temp/name
            with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(value);f.flush();os.fsync(f.fileno());pins[name]=L.identity(os.fstat(f.fileno()))
            need(local.read(p)==value and L.identity(p.lstat())==pins[name],'PACKAGE_WRITE')
        need({p.name for p in temp.iterdir()}==set(data),'PACKAGE_FILE_SET')
        local.syncdir(temp/'SHA256SUMS');checks();staged_identity(local,temp,data,folder_id,pins);need(not local.exists(dst),'PACKAGE_COLLISION')
        adopter.rename_new(temp,dst);local.syncdir(dst)
        need({p.name for p in dst.iterdir()}==set(data) and all(local.read(dst/n)==v for n,v in data.items()),'PACKAGE_READBACK');staged_identity(local,dst,data,folder_id,pins)
    except BaseException:
        # Exact root-private quarantine retained on failure. Never delete
        # temporary leaves by bytes or after an ambiguous lock/identity.
        raise

def marker_identity(local,path,expected_bytes):
    need(path in (U.SOURCE_INTENT,U.SOURCE_COMMITTED,U.SOURCE_WITNESS),'NORMAL_MARKER_SCOPE')
    local.lineage(U.L.ROOT);before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode)==0o600 and before.st_nlink==1 and local.read(path)==expected_bytes,'NORMAL_COMPLETION_CUSTODY')
    expected=L.identity(before);need(L.identity(path.lstat())==expected,'NORMAL_COMPLETION_DRIFT');return expected

def installed_source_identity(local,normal_source):
    # Actual root-private installed controller, not the temporary installer
    # or semantic state that may have caused the late admission failure.
    path=U.SOURCE;local.lineage(U.L.ROOT);before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode)==0o700 and before.st_nlink==1 and local.read(path)==normal_source,'NORMAL_LATE_SOURCE')
    expected=L.identity(before);need(L.identity(path.lstat())==expected,'NORMAL_LATE_SOURCE_DRIFT');return expected

def completion_identity(local,complete):return marker_identity(local,U.SOURCE_COMMITTED,complete)

def revoke_owned_completion(local,normal_source,complete,owner_identity,checks):
    # Atomic exact completion CAS under current retained OFDs. No deletion
    # authority, arbitrary target, cleanup or replacement after custody loss.
    path=U.SOURCE_COMMITTED;local.lineage(U.L.ROOT);checks()
    need(not local.exists(U.SOURCE_INTENT) and completion_identity(local,complete)==owner_identity and local.read(U.SOURCE)==normal_source,'FOREIGN_NORMAL_COMPLETION')
    revoked=L.raw({'schema':'api-normal-controller-source-revoked-v1','completion_sha256':sha(complete),'source_sha256':sha(normal_source)})
    temp=U.L.ROOT/('.api-normal-revoke-'+secrets.token_hex(16))
    with os.fdopen(os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(revoked);f.flush();os.fsync(f.fileno());temp_id=L.identity(os.fstat(f.fileno()))
    need(local.read(temp)==revoked and L.identity(temp.lstat())==temp_id,'NORMAL_REVOKED_TEMP')
    checks();need(not local.exists(U.SOURCE_INTENT) and completion_identity(local,complete)==owner_identity and local.read(U.SOURCE)==normal_source and L.identity(temp.lstat())==temp_id and local.read(temp)==revoked,'NORMAL_COMPLETION_DRIFT')
    parent=os.open(U.L.ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        parent_id=L.identity(os.fstat(parent))[:6]
        need(parent_id==L.identity(U.L.ROOT.lstat())[:6],'NORMAL_REVOKE_PARENT')
        checks();need(parent_id==L.identity(U.L.ROOT.lstat())[:6] and not local.exists(U.SOURCE_INTENT) and completion_identity(local,complete)==owner_identity and L.identity(temp.lstat())==temp_id,'NORMAL_COMPLETION_DRIFT')
        os.replace(temp.name,path.name,src_dir_fd=parent,dst_dir_fd=parent);os.fsync(parent)
        need(parent_id==L.identity(os.fstat(parent))[:6]==L.identity(U.L.ROOT.lstat())[:6] and marker_identity(local,path,revoked)[:-1]==temp_id[:-1],'NORMAL_REVOKED_READBACK');checks()
    finally:os.close(parent)
    # If any preceding operation fails, leave private temporary residue.
    # No finally unlink can remove a foreign same-byte replacement.

def preserve_late_hold(local,normal_source,intent,complete,owner_identity,checks):
    # Executed only while the same canonical four OFDs remain held. Never
    # delete a marker or use a stale lock domain; root-private intent or
    # explicit invalid completion CAS prevents runtime admission.
    if intent is None or complete is None:return
    checks()
    if local.exists(U.SOURCE_INTENT):
        need(local.read(U.SOURCE_INTENT)==intent,'FOREIGN_NORMAL_INTENT')
        return
    if not local.exists(U.SOURCE_COMMITTED):return
    need(owner_identity is not None and local.read(U.SOURCE)==normal_source,'FOREIGN_NORMAL_COMPLETION')
    completion_identity(local,complete) # exact root-private bytes; inode may be foreign
    checks()
    try:
        local.backup(U.SOURCE_INTENT,intent)
        need(local.read(U.SOURCE_INTENT)==intent,'NORMAL_LATE_HOLD');checks()
    except BaseException:
        # If any intent exists, even partial/foreign, runtime must fail
        # closed; never replace it. Otherwise invalidate only the exact
        # invocation-owned completion via the existing atomic bytes CAS.
        checks()
        if not local.exists(U.SOURCE_INTENT):
            revoke_owned_completion(local,normal_source,complete,owner_identity,checks)
        raise

@contextlib.contextmanager
def source_app_locks(adapter,on_failure):
    # Exact incumbent acquisition/fence, no retry or extra lock. Run late
    # recovery while the original descriptors still exist, not after
    # the generator's ExitStack closes them.
    with contextlib.ExitStack() as stack:
        rows=[]
        for path in adapter.LOCKS:
            adapter.dircheck(path.parent);fd=adapter.os.open(path,adapter.os.O_RDWR|adapter.os.O_NOFOLLOW|adapter.os.O_NONBLOCK);stack.callback(adapter.os.close,fd);st=adapter.os.fstat(fd)
            adapter.need(adapter.stat.S_ISREG(st.st_mode) and st.st_uid==st.st_gid==0 and adapter.stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and adapter.identity(st)==adapter.identity(path.lstat()) and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
            adapter.fcntl.flock(fd,adapter.fcntl.LOCK_EX|adapter.fcntl.LOCK_NB);rows.append((path,fd,adapter.identity(st)))
        def fence(paths):
            adapter.need(tuple(map(str,adapter.LOCKS))==tuple(paths))
            for path,fd,expected in rows:adapter.need(adapter.identity(adapter.os.fstat(fd))==adapter.identity(path.lstat())==expected and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
        fds=tuple(fd for _,fd,_ in rows);fence(tuple(map(str,adapter.LOCKS)))
        try:
            yield fds,fence
            fence(tuple(map(str,adapter.LOCKS)))
        except BaseException:
            on_failure(fds,fence)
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
    intent=None;complete=None;old=None;owner_identity=None;intent_identity=None;source_identity=None;before=None;witness=None;witness_identity=None
    def late(fds,fence):
        if intent is None or complete is None:return
        fence(tuple(map(str,adapter.LOCKS)))
        if local.exists(U.SOURCE_INTENT):
            need(local.read(U.SOURCE_INTENT)==intent,'FOREIGN_NORMAL_INTENT');fence(tuple(map(str,adapter.LOCKS)));return
        def checks():
            # Recovery custody is deliberately separate from semantic admission:
            # a failed temp package, timer, state or optional guard must not
            # prevent revoking our exact own installed completion.
            fence(tuple(map(str,adapter.LOCKS)));local.lineage(U.L.ROOT)
            need(source_identity is not None and installed_source_identity(local,normal_source)==source_identity,'NORMAL_LATE_SOURCE_DRIFT')
            fence(tuple(map(str,adapter.LOCKS)))
        preserve_late_hold(local,normal_source,intent,complete,owner_identity,checks)
    with source_app_locks(adapter,late) as (fds,fence):
        def lock():fence(tuple(map(str,adapter.LOCKS)))
        def no_old_optional():U.absent(U.OPTIONAL_INTENT);U.absent(U.OPTIONAL_COMMITTED)
        lock();adopter.paused(local);package_guard();no_old_optional();U.absent(U.SOURCE_INTENT);U.absent(U.SOURCE_COMMITTED);U.absent(U.SOURCE_WITNESS)
        before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
        need(sha(old)==adopter.OLD,'LEGACY_SOURCE')
        def stable(expected):
            lock();adopter.paused(local);package_guard();no_old_optional()
            need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==expected,'NORMAL_SOURCE_STATE_DRIFT')
        def blank():
            stable(old);U.absent(U.SOURCE_INTENT);U.absent(U.SOURCE_COMMITTED);U.absent(U.SOURCE_WITNESS)
        def stored():
            need(local.exists(U.NORMAL_ROOT) and {p.name for p in U.NORMAL_ROOT.iterdir()}==set(normal_package) and all(local.read(U.NORMAL_ROOT/n)==v for n,v in normal_package.items()),'NORMAL_STORED_PACKAGE_DRIFT')
        def pending(expected):
            stable(expected);stored();need(marker_identity(local,U.SOURCE_INTENT,intent)==intent_identity,'NORMAL_INTENT_DRIFT');U.absent(U.SOURCE_COMMITTED);U.absent(U.SOURCE_WITNESS)
        def prove(expected,guard):
            return R.normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,sha(expected),guard)
        blank();packet=prove(old,blank);need(type(expected_stage_packet) is dict and L.raw(packet)==L.raw(expected_stage_packet),'PREFETCH_REPROOF_DRIFT')
        stage_legacy_locked(local,adopter,root,blank);blank()
        write_new_package(local,adopter,normal_package,blank);blank();stored();need(prove(old,blank)==packet,'NORMAL_RECEIVE_DRIFT')
        local.backup(adopter.CURRENT.with_name(adopter.CURRENT.name+'.before-'+sha(old)),old);blank()
        body=dict(mode=U.MODE,source_sha256=NORMAL_SOURCE_SHA,package_sha256=NORMAL_PACKAGE_SHA,receipt_sha256=NORMAL_RECEIPT_SHA,initial_state_sha256=packet['initial_state_sha256'],initial_packet_sha256=sha(L.raw(packet)),boot_id=roll.source_boot_id(),lock_identities=roll.source_lock_identities(fds),edge_source=packet['source'])
        intent=L.raw(dict(body,schema='api-normal-controller-source-intent-v1'))
        local.backup(U.SOURCE_INTENT,intent);intent_identity=marker_identity(local,U.SOURCE_INTENT,intent);pending(old)
        local.replace(adopter.CURRENT,old,normal_source);source_identity=installed_source_identity(local,normal_source);pending(normal_source)
        complete=L.raw(dict(body,schema='api-normal-controller-source-committed-v3',source_identity=list(source_identity)))
        need(prove(normal_source,lambda:pending(normal_source))==packet,'FINAL_NORMAL_RECEIVE_DRIFT')
        pending(normal_source);local.backup(U.SOURCE_COMMITTED,complete);owner_identity=completion_identity(local,complete)
        witness=L.raw({'schema':'api-normal-controller-source-completion-witness-v1','completion_sha256':sha(complete),'completion_identity':list(owner_identity)})
        lock();U.absent(U.SOURCE_WITNESS);local.backup(U.SOURCE_WITNESS,witness);witness_identity=marker_identity(local,U.SOURCE_WITNESS,witness)
        def committed_pending_guard():
            stable(normal_source);stored();need(marker_identity(local,U.SOURCE_INTENT,intent)==intent_identity and completion_identity(local,complete)==owner_identity and marker_identity(local,U.SOURCE_WITNESS,witness)==witness_identity and installed_source_identity(local,normal_source)==source_identity and roll.source_boot_id()==body['boot_id'] and roll.source_lock_identities(fds)==body['lock_identities'],'NORMAL_COMMIT_DRIFT')
        # Full final source/role proof before opening committed marker to
        # runtime. Exact intent still holds admission through this proof.
        need(prove(normal_source,committed_pending_guard)==packet,'FINAL_NORMAL_PROOF');committed_pending_guard()
        # Last authority transition: exact owned intent only, same OFDs.
        lock();need(marker_identity(local,U.SOURCE_INTENT,intent)==intent_identity,'NORMAL_INTENT_DRIFT');U.SOURCE_INTENT.unlink();local.syncdir(U.SOURCE_INTENT);U.absent(U.SOURCE_INTENT)
        stable(normal_source);stored();need(completion_identity(local,complete)==owner_identity and marker_identity(local,U.SOURCE_WITNESS,witness)==witness_identity and installed_source_identity(local,normal_source)==source_identity and roll.source_boot_id()==body['boot_id'] and roll.source_lock_identities(fds)==body['lock_identities'],'NORMAL_COMMIT_DRIFT');lock()
    return {'schema':'api-normal-source-adoption-readback-v1','source_applied':True,'timer_started':False,'activation_authorized':False,'publication_authorized':False}
