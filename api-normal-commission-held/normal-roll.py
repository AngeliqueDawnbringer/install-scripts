"""Held distinct installed ordinary API controller entry, fixed first target.

No optional authority/feature, no mutable production pointer pull. This
launcher is not commissioned or installed by the current proposal.
"""
import hashlib,json,os,pathlib,re,stat,subprocess,sys,time,types
P=pathlib.Path
ROOT=P('/var/lib/dawn-rollout/api');SOURCE=ROOT/'roll.py';PACKAGE=ROOT/'normal-controller-v1';LEGACY=ROOT/'typed-controller-v1'
READY=False
NORMAL_PACKAGE_SHA='a02cd7d0bc72b281dc8502286fe49776622e91dd3d3ed6d163b00400e5772735'
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
NORMAL_SELF_SHA=None
LEGACY_LOADER_SHA='53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088'
def need(ok):
    if not ok:raise RuntimeError('API_NORMAL_RUNTIME_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v) is not None
def trusted_read(path,cap=1048576):
    # Existing verified root-file trust rules, copied in the distinct loader
    # because normal source bytes must be read before any module imports.
    path=P(path);need(path.is_absolute() and path.resolve(strict=True)==path)
    for p in path.parents:
        q=p.lstat();need(stat.S_ISDIR(q.st_mode) and q.st_uid==0 and not q.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(p,follow_symlinks=False)))
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=cap and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f.fileno())));b=f.read(cap+1);z=os.fstat(f.fileno())
    i=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
    need(len(b)==a.st_size and i(a)==i(z)==i(path.lstat()));return b
def load(name,path,b):
    need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(b,str(path),'exec'),m.__dict__);return m
def load_all():
    need(READY is True and hx(NORMAL_PACKAGE_SHA) and hx(NORMAL_RECEIPT_SHA) and P(__file__).absolute()==SOURCE)
    source=trusted_read(SOURCE);manifest=trusted_read(PACKAGE/'SHA256SUMS');need(sha(manifest)==NORMAL_PACKAGE_SHA)
    pins={}
    for line in manifest.decode('ascii').splitlines():
        digest,name=line.split('  ',1);need(hx(digest) and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)',name) and name not in pins);pins[name]=digest
    expected={'normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py'}
    need(set(pins)==expected and {p.name for p in PACKAGE.iterdir()}==expected|{'SHA256SUMS'})
    files={n:trusted_read(PACKAGE/n) for n in pins};need(all(sha(files[n])==v for n,v in pins.items()) and sha(files['normal-target-receipt.json'])==NORMAL_RECEIPT_SHA and sha(files['legacy-loader.py'])==LEGACY_LOADER_SHA)
    old=load('api_normal_original_loader',PACKAGE/'legacy-loader.py',files['legacy-loader.py'])
    legacy,L,authority,builder,_=old.load_package(LEGACY)
    base=load('api_normal_original_base',PACKAGE/'legacy-receive-base.py',files['legacy-receive-base.py'])
    fresh=load('api_normal_original_fresh',PACKAGE/'legacy-receive-fresh.py',files['legacy-receive-fresh.py'])
    for n in ('capacity_profile','receive_target','first_target','normal_plan','normal_authority','normal_target','normal_builder','normal_receive','normal_apply','normal_runtime'):
        load(n,PACKAGE/(n+'.py'),files[n+'.py'])
    def guard():
        need(trusted_read(SOURCE)==source and trusted_read(PACKAGE/'SHA256SUMS')==manifest and {p.name for p in PACKAGE.iterdir()}==expected|{'SHA256SUMS'} and all(trusted_read(PACKAGE/n)==v for n,v in files.items()))
    guard()
    # Existing root-owned marker independently binds launcher SHA. This is
    # not a self-referential package pin: loader is outside PACKAGE.
    old.NORMAL_PACKAGE_SHA=NORMAL_PACKAGE_SHA;old.NORMAL_RECEIPT_SHA=NORMAL_RECEIPT_SHA;old.NORMAL_SELF_SHA=sha(source)
    return old,legacy,L,authority,base,fresh,files,guard
def execute():
    old,legacy,L,authority_module,base,fresh,files,guard=load_all()
    import normal_authority as A,normal_builder as B,normal_runtime as U,normal_target as T,normal_apply as Q,normal_plan as N,first_target as F,controller as C,capacity_profile as P
    need(U.READY is True and Q.READY is True and B.READY is True and T.READY is True)
    receipt=files['normal-target-receipt.json']
    import normal_receive as W
    with W.stable_app_locks(L) as (fds,fence):
        auth=A.build_authority(authority_module,fence,subprocess.run)
        ops=U.NormalOps(fds,fence,auth,old,base,fresh,legacy,subprocess.run)
        builder=B.NormalBuilder(ops,auth,legacy,receipt,subprocess.run);ops.builder=builder
        guard();ops.verify_normal_committed_source()
        state=ops.read()
        # Pending existing typed route recovery: only exact source-bound
        # retained request, signed roles and existing checkpoint implementation.
        if 'route_handoff' in state:
            q=state['route_handoff'];a=auth.signed(q['old'])[0];b=auth.signed(q['new'])[0]
            from route_core_v3 import request as validate_request
            from api_route_authority_v3 import POLICY
            validate_request(q,'prepare',POLICY)
            # Recovery authenticates the exact previously admitted immutable
            # target without treating its historical receipt as fresh
            # authorization for a new stage. Current signed jobs/Edge state
            # and typed checkpoint still govern recovery.
            rv,d,v=T.evidence(receipt,lambda b,s:authority_module.verify_key(authority_module.API_POLICY['key'],b,s),T.strict(receipt)['observed_at'])
            new=q['new']
            need(q['app']=='api' and q['rollback'] is False and all(new[k]==v[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')) and [b['run'],b['attempt']]==v['order'])
            for role,row in new['roles'].items():
                prefix='broker' if role=='broker' else 'api'
                need(row['manifest']==v[prefix+'_manifest'] and row['config']==v[prefix+'_config'])
            need(L.raw(L.strict(L.read(L.REQUEST)))==L.raw(q))
            guard();result=C.recover(ops,((a['run'],a['attempt']),(b['run'],b['attempt'])));ops.finish_request(q);guard()
            return dict(outcome='RECOVERED_TYPED_ROUTE',active=result['active'])
        initial=ops.observe_normal_pair();layout=N.normal_observation(initial)
        verify=lambda b,s:authority_module.verify_key(authority_module.API_POLICY['key'],b,s)
        order=T.order(initial['state']['order']);target_order=T.order(T.CONTROL_ORDER)
        if order==target_order:
            _,_,v=T.evidence(receipt,verify,T.strict(receipt)['observed_at'])
            need(initial['active']['carrier_ref']==v['carrier_ref'] and initial['active']['carrier_config']==v['carrier_config'] and initial['active']['revision']==v['revision'])
            need(initial['enrollment']=={'state':'not-commissioned','active_marker':False,'retained_marker':False});guard()
            return dict(outcome='NO_CHANGE_EXACT_PINNED_TARGET',active=initial['state']['active'])
        need(order<target_order)
        target=T.resolve(receipt,order,auth.inspect,verify,ops.checked,lambda:int(time.time()))
        packet={'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(initial['state']),'source':initial['source'],'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
        guard();ops.verify_normal_committed_source(packet)
        result=Q.stage_and_promote(packet,ops,builder,C,P.verify_created);guard()
        return dict(outcome='NORMAL_UPDATE_COMPLETE',active=result['active'])
def main():
    if READY is not True:raise SystemExit('HOLD_API_NORMAL_RUNTIME_NOT_COMMISSIONED')
    need(os.geteuid()==0 and sys.argv[1:] in (['api'],['api','--verbose'],['api','--debug']))
    os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
    print(json.dumps(execute(),sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False),flush=True)
if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('HOLD_API_NORMAL_RUNTIME; source/target/route proof or recovery required') from None
