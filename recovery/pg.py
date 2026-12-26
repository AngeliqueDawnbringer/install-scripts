import datetime,fcntl,hashlib,json,os,re,secrets,shutil,subprocess as sp,sys,time
from pathlib import Path
from zoneinfo import ZoneInfo
os.umask(0o077)
os.environ.clear()
os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',STATE='/var/lib/dawn-api',WEB_STATE='/var/lib/dawn-web',WEB_ORIGIN='https://new.dawnbringer.net')
D=Path('/var/lib/dawn-rollout')
TZ=ZoneInfo('Europe/Stockholm')
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def docker(*a,timeout=90,**kw):
    return sp.check_output(['docker',*a],timeout=timeout,text=True,**kw).strip()
def inspect(n):return json.loads(docker('container','inspect',n))[0]
def save(p,data):
    t=p.with_suffix('.tmp')
    with t.open('w') as f:
        json.dump(data,f,sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(t,p)
    fd=os.open(p.parent,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def window(now):
    t=now.astimezone(TZ)
    return t.hour==3 and t.minute<40
def now():return datetime.datetime.now(TZ)
def eligible(a,b):
    return 17<=a//10000<=b//10000<=19 and b>=a
def pg(r,c,*a,user='postgres',offline=False):
    secret='/pg-admin' if r=='api' else '/run/secrets/admin'
    return ['exec','-i',c,'sh','-ec','export PGPASSWORD=$(cat "$1"); shift; exec "$@"','sh',secret,*a,'-U',user,'-h','/tmp' if offline else '/var/run/postgresql']
def sql(r,c,q,user='postgres',offline=False,db=None):
    return docker(*pg(r,c,'psql','-XAtq','-v','ON_ERROR_STOP=1','-d',db or 'dawnbringer_'+r,'-c',q,user=user,offline=offline))
SQL="""BEGIN READ ONLY;
SELECT json_build_object(
'version_num',current_setting('server_version_num')::integer,
'data_directory',current_setting('data_directory'),
'standard_conforming_strings',current_setting('standard_conforming_strings'),
'database_bytes',pg_database_size(current_database()),
'database',current_database(),
'databases',(SELECT coalesce(json_agg(datname ORDER BY datname),'[]'::json) FROM pg_database WHERE NOT datistemplate),
'encoding',pg_encoding_to_char(encoding),'collate',datcollate,'ctype',datctype,
'extensions',(SELECT coalesce(json_agg(json_build_array(extname,extversion) ORDER BY extname),'[]'::json) FROM pg_extension),
'nondefault_tablespaces',(SELECT count(*) FROM pg_tablespace WHERE spcname NOT IN ('pg_default','pg_global')),
'dump_tables',(SELECT coalesce(json_agg(json_build_array(n.nspname,c.relname) ORDER BY n.nspname,c.relname),'[]'::json) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind='r' AND c.relpersistence<>'t' AND n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema' AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=c.oid AND d.deptype='e')),
'roles',(SELECT coalesce(json_agg(json_build_array(rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolbypassrls) ORDER BY rolname),'[]'::json) FROM pg_roles WHERE rolname NOT LIKE 'pg_%'),
'column_acl',(SELECT coalesce(json_agg(json_build_array(n.nspname,c.relname,att.attname,(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(att.attacl) a)) ORDER BY n.nspname,c.relname,att.attname),'[]'::json) FROM pg_attribute att JOIN pg_class c ON c.oid=att.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE att.attnum>0 AND NOT att.attisdropped AND att.attacl IS NOT NULL AND n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'),
'object_acl',(SELECT coalesce(json_agg(json_build_array(n.nspname,c.relname,c.relkind,pg_get_userbyid(c.relowner),(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(coalesce(c.relacl,CASE WHEN c.relkind='S' THEN acldefault('s',c.relowner) ELSE acldefault('r',c.relowner) END)) a)) ORDER BY n.nspname,c.relname,c.relkind),'[]'::json) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'),
'schema_acl',(SELECT coalesce(json_agg(json_build_array(nspname,pg_get_userbyid(nspowner),(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(coalesce(nspacl,acldefault('n',nspowner))) a)) ORDER BY nspname),'[]'::json) FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname<>'information_schema'),
'function_acl',(SELECT coalesce(json_agg(json_build_array(n.nspname,p.proname,pg_get_function_identity_arguments(p.oid),pg_get_userbyid(p.proowner),(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a),p.prosecdef) ORDER BY n.nspname,p.proname,pg_get_function_identity_arguments(p.oid)),'[]'::json) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'),
'default_acl',(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(defaclrole),coalesce(n.nspname,''),defaclobjtype,(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(defaclacl) a)) ORDER BY pg_get_userbyid(defaclrole),coalesce(n.nspname,''),defaclobjtype),'[]'::json) FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace),
'database_acl',(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(a.grantor),CASE WHEN a.grantee=0 THEN NULL ELSE pg_get_userbyid(a.grantee) END,a.privilege_type,a.is_grantable) ORDER BY pg_get_userbyid(a.grantor) COLLATE "C",a.grantee=0,pg_get_userbyid(a.grantee) COLLATE "C",a.privilege_type COLLATE "C",a.is_grantable),'[]'::json) FROM aclexplode(coalesce(datacl,acldefault('d',datdba))) a),
'membership',(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(roleid),pg_get_userbyid(member),admin_option,inherit_option,set_option) ORDER BY pg_get_userbyid(roleid),pg_get_userbyid(member)),'[]'::json) FROM pg_auth_members WHERE pg_get_userbyid(member) NOT LIKE 'pg_%')
) FROM pg_database WHERE datname=current_database();
COMMIT;"""
ACL_KEYS=('object_acl','column_acl','schema_acl','function_acl','default_acl','database_acl','membership')

def snapshot(r,c,offline=False):
    o=json.loads(sql(r,c,SQL,offline=offline))
    need(sorted(o['databases'])==['dawnbringer_'+r,'postgres'] and not o['nondefault_tablespaces'],'Unexpected databases or tablespaces')
    need(o['dump_tables'] and all(re.fullmatch('[a-zA-Z_][a-zA-Z_0-9]*',x) for pair in o['dump_tables'] for x in pair),'Table inventory')
    if r=='api':need(all(['api',x] in o['dump_tables'] for x in ('reports','jobs','workers')),'Missing API tables')
    else:need(sql(r,c,"SET ROLE web_reader; SELECT web.read_content('settings','')?'headline'",offline=offline)=='t','Reader test')
    need(sql(r,c,"select not pg_is_in_recovery() and not exists(select from pg_replication_slots) and not exists(select from pg_subscription) and not exists(select from pg_prepared_xacts)",offline=offline)=='t','Replication or prepared transactions')
    return o
def counts(r,c,s,offline):
    return sql(r,c,' UNION ALL '.join('SELECT count(*) FROM ONLY "'+a+'"."'+b+'"' for a,b in s['dump_tables']),offline=offline)
def validate(s,t,user):
    t['roles']=[x for x in t['roles'] if x[0]!=user]
    for k in ('roles','databases','dump_tables','encoding','collate','ctype','extensions',*ACL_KEYS):
        if k in ACL_KEYS or k in ('dump_tables','roles','extensions','databases'):
            left=sorted(s[k],key=lambda row:json.dumps(row,sort_keys=True))
            right=sorted(t[k],key=lambda row:json.dumps(row,sort_keys=True))
            if left!=right:
                # Limited diagnostic, no user rows, credentials, or raw dumps.
                missing=[x for x in left if x not in right]
                extra=[x for x in right if x not in left]
                print('ACL/metadata difference',k,'source only',len(missing),'target only',len(extra),flush=True)
                for label,rows in [('source',missing),('target',extra)]:
                    for row in rows[:2]:print(label,json.dumps(row,ensure_ascii=True)[:360],flush=True)
                raise RuntimeError('Restored '+k+' mismatch')
        else:need(s[k]==t[k],'Restored '+k+' mismatch')
    need(eligible(s['version_num'],t['version_num']),'Wrong database version')
def mount(major):return '/var/lib/postgresql/data' if major==17 else '/var/lib/postgresql'
def wait(r,c,user='postgres',offline=False):
    for i in range(90):
        try:
            if docker('exec',c,'cat','/proc/1/comm')=='postgres' and sql(r,c,'select 1',user,offline,'postgres')=='1':return
        except sp.CalledProcessError:pass
        time.sleep(1)
    raise RuntimeError('Database readiness')
def backup(r,c,p,offline):
    with p.open('xb') as f:
        sp.run(['docker',*pg(r,c,'pg_dumpall',offline=offline)],stdout=f,stderr=sp.DEVNULL,timeout=480,check=True)
        f.flush()
        os.fsync(f.fileno())
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def restore(r,c,s,image,major,work,final):
    nonce=secrets.token_hex(10)
    user='restore_'+nonce
    vol='dawn-'+r+'-pg'+str(major)+'-'+nonce
    secret='/pg-admin' if r=='api' else '/run/secrets/admin'
    src=next(m['Source'] for m in inspect(c)['Mounts'] if m['Destination']==secret and not m['RW'])
    p=work/'cluster.sql'
    checksum=backup(r,c,p,final)
    docker('volume','create','--label','net.dawn.restore='+nonce,vol)
    test=None
    ok=False
    try:
        args='--auth-host=scram-sha-256 --auth-local='+('scram-sha-256' if r=='api' else 'trust')
        test=docker('run','--pull=never','-d','--network','none','--name',vol,'-v',vol+':'+mount(major),'-v',src+':'+secret+':ro','-e','POSTGRES_PASSWORD_FILE='+secret,'-e','POSTGRES_DB=postgres','-e','POSTGRES_USER='+user,'-e','POSTGRES_INITDB_ARGS='+args,image,'-c','listen_addresses=')
        wait(r,test,user)
        with p.open('rb') as f:
            sp.run(['docker',*pg(r,test,'psql','-Xq','-v','ON_ERROR_STOP=1','-d','postgres',user=user)],stdin=f,stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True,timeout=600)
        with p.open('rb') as f:need(hashlib.file_digest(f,'sha256').hexdigest()==checksum,'Backup drift')
        sql(r,test,'ALTER ROLE '+user+' NOLOGIN PASSWORD NULL')
        t=snapshot(r,test)
        expected=mount(major)+('/'+str(major)+'/docker' if major>=18 else '')
        need(t['version_num']//10000==major and t['data_directory']==expected,'Unexpected major version or PGDATA')
        validate(s,t,user)
        if final:need(counts(r,c,s,True)==counts(r,test,t,False),'Row counts changed')
        docker('stop','-t','60',test)
        need(inspect(test)['State']['ExitCode']==0,'Unclean target shutdown')
        ok=True
        return vol,t['version_num'],checksum
    finally:
        if test:docker('rm','-f',test)
        if not (ok and final) and docker('volume','inspect','-f','{{index .Labels "net.dawn.restore"}}',vol)==nonce:
            docker('volume','rm',vol)
def model(r,c,major):
    labels=c['Config']['Labels']
    service='db-'+r
    project='dawn-web' if r=='web' else 'dawn-api-db'
    need(labels['com.docker.compose.project']==project and labels['com.docker.compose.service']==service,'Wrong project')
    files=labels['com.docker.compose.project.config_files'].split(',')
    need(len(files)==1,'Unknown overrides')
    path=Path(files[0]).resolve(strict=True)
    need(path.is_relative_to('/opt/dawn-'+r) or path.is_relative_to(D/'pg-history'),'Untrusted project')
    need(path.stat().st_uid==0 and (path.stat().st_mode&0o022)==0,'Unsafe project permissions')
    m=json.loads(docker('compose','--env-file','/dev/null','-p',project,'-f',str(path),'config','--format','json'))
    spec=m['services'][service]
    need(not spec.get('ports') and not spec.get('privileged') and not spec.get('build') and not spec.get('entrypoint') and spec.get('healthcheck'),'Unsafe database specification')
    need((r=='web' and set(spec['networks'])=={'data'} and m['networks']['data']['name']=='dawn-web_data' and m['networks']['data']['internal']) or (r=='api' and spec.get('network_mode')=='none'),'Database isolation')
    m['services']={service:spec}
    vs=[v for v in spec['volumes'] if v['type']=='volume']
    need(len(vs)==1 and vs[0]['target']==mount(major),'Data volume layout')
    v=vs[0]
    name=m['volumes'][v['source']]['name']
    need(any(x.get('Name')==name and x['Destination']==mount(major) and x['RW'] for x in c['Mounts']),'Volume mismatch')
    paths={x['Destination']:x['Source'] for x in c['Mounts'] if x['Type']=='bind'}
    for x in spec['volumes']:
        if x!=v:need(x['type']=='bind' and paths.get(x['target'])==x['source'],'Bind mount mismatch')
    for x in spec.get('secrets',[]):
        need(m['secrets'][x['source']]['file']==paths.get('/run/secrets/'+x['source']),'Secret mismatch')
    m['volumes']={v['source']:{'external':True,'name':name}}
    return m,v
def start(path,service):
    docker('compose','--env-file','/dev/null','-f',str(path),'up','-d','--pull','never','--no-build','--no-deps','--wait','--wait-timeout','100',service,timeout=180)

def live(r):
    name={'web':'dawn-web-db-web-1','api':'dawn-api-db-db-api-1'}[r]
    c=inspect(name)
    need(c['State']['Health']['Status']=='healthy','Unhealthy primary')
    return name,c
def release(r,apply):
    name,c=live(r)
    cid=c['Id']
    s=snapshot(r,cid)
    version=s['version_num']
    major=version//10000
    need(major in (17,18,19),'Unreviewed source major')
    m,v=model(r,c,major)
    svc='db-'+r
    spec=m['services'][svc]
    oldvol=m['volumes'][v['source']]['name']
    spec['image']='dawn-pg-'+r+':rollback-'+c['Image'][7:23]
    docker('tag',c['Image'],spec['image'])
    # Resolve each channel once. Use only its immutable digest afterwards.
    def pull(tag):
        ref='docker.io/library/postgres:'+tag
        docker('pull',ref,timeout=300)
        img=json.loads(docker('image','inspect',ref))[0]
        pin=next(x for x in img['RepoDigests'] if re.fullmatch(r'(?:docker.io/library/)?postgres@sha256:[a-f0-9]{64}',x))
        need(docker('image','inspect','-f','{{.Id}}',pin)==img['Id'],'Image drift')
        return img['Id'],pin
    target=major
    ident,ref=pull(str(major)+('-bookworm' if major==17 else '-trixie'))
    if ident==c['Image'] and major<19:
        target=19
        ident,ref=pull('19-trixie')
    receipt=D/('pg-'+r+'.json')
    info=dict(at=int(time.time()),version=version,running=c['Image'],candidate=ref)
    if ident==c['Image']:
        save(receipt,dict(info,status='current'))
        return False
    need(shutil.disk_usage(D).free>max(5*1024**3,6*s['database_bytes']),'Space')
    history=D/'pg-history'
    history.mkdir(exist_ok=True,mode=0o700)
    save(receipt,dict(info,status='testing'))
    with __import__('tempfile').TemporaryDirectory(dir=history) as t:
        _,ver,_=restore(r,cid,s,ref,target,Path(t),False)
    save(receipt,dict(info,status='rehearsed',candidate_version=ver))
    print(r,version,'->',ver,'rehearsal passed',flush=True)
    if not apply or not window(now()):return False

    handles=[]
    for key in ('dawn-patch','dawn-new','dawn-api-bootstrap','dawn-api-admin'):
        handles.append(open('/run/'+key+'.lock','a'))
        fcntl.flock(handles[-1],fcntl.LOCK_EX)
    need(window(now()) and live(r)[1]['Id']==cid,'Window closed or primary changed')
    m2,v2=model(r,c,major)
    m2['services'][svc]['image']=spec['image']
    need(m2==m and v2==v,'Model changed')
    need(docker('ps','-q','--no-trunc','--filter','volume='+oldvol)==cid,'Shared volume')
    work=history/(r+'-'+str(time.time_ns()))
    work.mkdir(mode=0o700)
    before=work/'before.json'
    after=work/'after.json'
    # Escape Compose dollar interpolation in rendered commands.
    def render(path):save(path,json.loads(json.dumps(m).replace('$$','$').replace('$','$$')))
    render(before)
    save(work/'inspect.json',c)
    txn=D/'pg-transaction.json'
    state=dict(role=r,day=now().date().isoformat(),path=str(work),old=oldvol,ref=ref)
    save(txn,dict(state,phase='stopping'))
    isolated='offline-'+work.name
    exposed=False
    try:
        docker('stop','-t','80',cid,timeout=100)
        need(not inspect(cid)['State']['Running'] and inspect(cid)['State']['ExitCode']==0,'Primary did not stop cleanly')
        need(not docker('ps','-q','--filter','volume='+oldvol),'Old volume still in use')
        private=docker('run','--name',isolated,'-d','--network','none','--volumes-from',cid,c['Image'],'-c','listen_addresses=','-c','unix_socket_directories=/tmp','-c','default_transaction_read_only=on')
        try:
            wait(r,private,offline=True)
            stable=snapshot(r,private,True)
            vol,dst,checksum=restore(r,private,stable,ref,target,work,True)
            need(dst==ver,'Target drift')
        finally:
            docker('stop','-t','60',private)
            docker('rm',private)
        v['target']=mount(target)
        m['volumes'][v['source']]['name']=vol
        spec['image']=ref
        render(after)
        need(now().hour==3 and now().date().isoformat()==state['day'],'Window ended')
        rendered=json.loads(docker('compose','--env-file','/dev/null','-f',str(after),'config','--format','json'))
        need(rendered['services'][svc]['healthcheck']==spec['healthcheck'],'Healthcheck interpolation changed')
        state.update(new=vol,sha256=checksum)
        save(txn,dict(state,phase='opening'))
        exposed=True
        start(after,svc)
        _,new=live(r)
        need(new['Image']==ident and any(x.get('Name')==vol for x in new['Mounts']),'Unexpected primary')
        need(snapshot(r,new['Id'])['version_num']==dst,'Wrong running version')
        save(receipt,dict(info,status='current',version=dst,running=ident,previous=c['Image'],backup_sha256=checksum))
        save(txn,dict(state,phase='committed'))
        print(r,'promoted',dst)
        return True
    except Exception:
        if not exposed:
            recover(dict(state,phase='stopping'))
        raise
def recover(state):
    if state['phase']=='stopping':
        path=Path(state['path'])
        old=json.loads((path/'inspect.json').read_text())
        cid=old['Id']
        iso='offline-'+path.name
        ids=docker('ps','-aq','--no-trunc','--filter','name=^/'+iso+'$')
        if ids:
            need(inspect(ids)['Image']==old['Image'] and inspect(ids)['HostConfig']['NetworkMode']=='none','Unexpected isolated source')
            docker('stop','-t','60',ids)
            docker('rm',ids)
        if not inspect(cid)['State']['Running']:
            need(not docker('ps','-q','--filter','volume='+state['old']),'Cannot restart original safely')
            docker('start',cid)
        wait(state['role'],cid)
        for i in range(120):
            if inspect(cid)['State']['Health']['Status']=='healthy':break
            time.sleep(1)
        else: raise RuntimeError('Original restarted but Docker health still pending')
        need(live(state['role'])[1]['Id']==cid,'Wrong primary after recovery')
        save(D/'pg-transaction.json',dict(state,phase='recovered'))
        raise RuntimeError('Original restarted, inspect failed migration')
    need(state['phase'] in ('committed','recovered'),'Check primary after exposure, no automatic rewind')
def main(apply):
    lock=open('/run/dawn-db-rehearsal.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    txn=D/'pg-transaction.json'
    if txn.exists():
        state=json.loads(txn.read_bytes())
        recover(state)
        if apply and state['day']==now().date().isoformat():return
    errors=[]
    for r in ('web','api'):
        try:
            if release(r,apply):return
        except Exception as e:
            print(r,'HOLD',str(e) if isinstance(e,RuntimeError) else type(e).__name__,flush=True)
            if apply and (window(now()) or (txn.exists() and json.loads(txn.read_bytes())['phase'] in ('stopping','opening'))):raise
            errors.append(r)
    need(not errors,'Held '+','.join(errors))
if __name__=='__main__':main(sys.argv[1]=='apply')
