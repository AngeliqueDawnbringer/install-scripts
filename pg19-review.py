#!/usr/bin/env python3
"""Read-only PG17 inventory; optional isolated PG19 restore rehearsal, never cutover."""
import argparse, hashlib, json, os, re, secrets, stat, subprocess, sys, time
from pathlib import Path

DOCKER='/usr/bin/docker'
IMAGE='docker.io/library/postgres:19.0-trixie@sha256:a3b48114862b375a73475637947e96ac529f8833eb805f85e9b3c7257e5f03e8'
ROLES={'web':('db-web','dawnbringer_web',('web_owner','web_reader','web_writer')),
       'api':('db-api','dawnbringer_api',('dawn_owner','dawn_public','dawn_broker','dawn_observer'))}
INPUT=Path('/var/lib/dawn-pg19-rehearsal')
class Hold(Exception): pass
def need(condition, label):
    if not condition: raise Hold(label)
def canonical(x): return json.dumps(x, sort_keys=True, separators=(',',':'), allow_nan=False).encode()
def digest(x): return hashlib.sha256(x).hexdigest()
def cmd(*args, data=None, timeout=30, stdin=None):
    try:
        p=subprocess.run([DOCKER,'--host','unix:///var/run/docker.sock',*args],input=data,stdin=stdin,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,env={'PATH':'/usr/bin:/bin','LANG':'C','HOME':'/root','DOCKER_CONFIG':'/root/.docker'})
    except (OSError,subprocess.TimeoutExpired): raise Hold('docker command unavailable/timeout')
    need(p.returncode==0,'docker command failed: '+args[0])
    return p.stdout
def dj(*args): return json.loads(cmd(*args))
def fullid(s): return bool(re.fullmatch(r'[0-9a-f]{64}',s))
def running(role):
    service,db,roles=ROLES[role]
    ids=cmd('ps','--no-trunc','-q','--filter','label=com.docker.compose.service='+service).decode().splitlines()
    need(len(ids)==1 and fullid(ids[0]),'exactly one running role required')
    c=ids[0]
    state=dj('inspect','--format','{{json .State}}',c)
    need(state.get('Running') is True and state.get('Restarting') is False and state.get('Health',{}).get('Status')=='healthy','running DB not healthy')
    mounts=dj('inspect','--format','{{json .Mounts}}',c)
    volumes=[m for m in mounts if m.get('Destination')=='/var/lib/postgresql/data']
    need(len(volumes)==1 and volumes[0].get('Type')=='volume' and volumes[0].get('RW') is True,'expected PG17 named data volume')
    v=volumes[0]
    need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',v.get('Name','')) is not None,'volume name')
    image=cmd('inspect','--format','{{.Image}}',c).decode().strip()
    need(re.fullmatch(r'sha256:[a-f0-9]{64}',image) is not None,'actual image ID')
    avail=cmd('exec',c,'df','-PB1','/var/lib/postgresql/data').decode().splitlines()
    need(len(avail)==2 and len(avail[1].split())>=6,'data-volume free bytes')
    return c,v['Name'],image,int(avail[1].split()[3])

# All statements read-only. Excludes row contents, secrets and role password hashes.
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
'object_acl',(SELECT coalesce(json_agg(json_build_array(n.nspname,c.relname,c.relkind,pg_get_userbyid(c.relowner),coalesce(c.relacl::text,'')) ORDER BY n.nspname,c.relname,c.relkind),'[]'::json) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'),
'schema_acl',(SELECT coalesce(json_agg(json_build_array(nspname,pg_get_userbyid(nspowner),coalesce(nspacl::text,'')) ORDER BY nspname),'[]'::json) FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname<>'information_schema'),
'function_acl',(SELECT coalesce(json_agg(json_build_array(n.nspname,p.proname,pg_get_function_identity_arguments(p.oid),pg_get_userbyid(p.proowner),coalesce(p.proacl::text,''),p.prosecdef) ORDER BY n.nspname,p.proname,pg_get_function_identity_arguments(p.oid)),'[]'::json) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'),
'default_acl',(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(defaclrole),coalesce(n.nspname,''),defaclobjtype,defaclacl::text) ORDER BY pg_get_userbyid(defaclrole),coalesce(n.nspname,''),defaclobjtype),'[]'::json) FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace),
'database_acl',coalesce(datacl::text,''),
'membership',(SELECT coalesce(json_agg(json_build_array(pg_get_userbyid(roleid),pg_get_userbyid(member),admin_option,inherit_option,set_option) ORDER BY pg_get_userbyid(roleid),pg_get_userbyid(member)),'[]'::json) FROM pg_auth_members WHERE pg_get_userbyid(member) NOT LIKE 'pg_%')
) FROM pg_database WHERE datname=current_database();
COMMIT;"""
ACL_KEYS=('object_acl','schema_acl','function_acl','default_acl','database_acl','membership')
def snapshot(c,role,source):
    db=ROLES[role][1]
    args=['psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',db,'-c',SQL]
    if source and role=='api':
        raw=cmd('exec',c,'sh','-ec','export PGPASSWORD=$(cat /pg-admin); exec "$@"','sh',*args,timeout=60)
    else:
        raw=cmd('exec','--user','postgres',c,*args,timeout=60)
    o=json.loads(raw)
    need(o['database']==db and o['standard_conforming_strings']=='on','database identity/settings')
    need(o['nondefault_tablespaces']==0 and sorted(o['databases'])==sorted([db,'postgres']),'extra databases/tablespaces require separate plan')
    byrole={x[0]:x for x in o['roles']}
    need(all(r in byrole for r in ROLES[role][2]),'expected application roles missing')
    need(all(len(x)==2 and all(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',v) for v in x) for x in o['dump_tables']),'non-simple table identifiers require manual review')
    if role=='api': need(all(['api',x] in o['dump_tables'] for x in ('reports','jobs','workers')),'expected full API tables missing')
    # Role names are local only; ACL and role facts projected as digest, never raw.
    o['role_sha256']=digest(canonical(o.pop('roles')))
    o['acl_sha256']={k:digest(canonical(o.pop(k))) for k in ACL_KEYS}
    return o
def preflight(role):
    c,v,image,free=running(role)
    s=snapshot(c,role,True)
    need(170000<=s['version_num']<180000 and s['data_directory']=='/var/lib/postgresql/data','actual source not PG17 old layout')
    c2,v2,image2,_=running(role)
    need((c,v,image)==(c2,v2,image2),'source role drift')
    return dict(schema='dawn-pg19-preflight-v1',role=role,container_id=c,volume=v,image_id=image,available_bytes=free,inventory=s,backup_actual_bytes=None,restore_verified=False,cutover_authority=False)
def private_file(path):
    # Every parent must be root-owned, non-symlink and not writable by group/other.
    for p in [*reversed(path.parents),path]:
        s=p.lstat()
        need(s.st_uid==0 and not stat.S_ISLNK(s.st_mode) and not (s.st_mode&0o022),'unsafe private input ancestry')
        if p!=path: need(stat.S_ISDIR(s.st_mode),'invalid private directory')
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'private input must be root:0600 single-link')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    f=os.fdopen(fd,'rb')
    need(os.fstat(fd)==s,'input drift')
    return f
def filehash(f):
    f.seek(0); h=hashlib.sha256()
    for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    f.seek(0); return h.hexdigest()
def compare(source,target):
    # Exact ACL ordering or extension version changes HOLD for explicit evaluation;
    # no row-level equivalence or application success is implied.
    for k in ('database','databases','encoding','collate','ctype','extensions','role_sha256','acl_sha256','standard_conforming_strings','nondefault_tablespaces','dump_tables'):
        need(source[k]==target[k],'restored inventory differs: '+k)
def validate_toc(raw,src):
    text=raw.decode('utf-8',errors='strict')
    got=set(re.findall(r'^\d+; \d+ \d+ TABLE DATA ([A-Za-z_][A-Za-z0-9_]*) ([A-Za-z_][A-Za-z0-9_]*) ',text,re.M))
    expected={tuple(x) for x in src['dump_tables']}
    need(bool(expected) and expected<=got,'dump lacks table data entries (partial backup forbidden)')
def globals_bytes(raw):
    need(len(raw)<8*1024*1024 and raw.count(b'CREATE ROLE postgres;\n')==1,'unsupported globals format')
    # Fresh cluster already creates postgres. No other edits. Never execute globals on host/live DB.
    need(b'CREATE TABLESPACE ' not in raw and b'ALTER TABLESPACE ' not in raw,'tablespaces unsupported')
    return raw.replace(b'CREATE ROLE postgres;\n',b'',1)
def volume_guard(volume,nonce,expected):
    v=dj('volume','inspect','--format','{{json .}}',volume)
    need(v.get('Name')==volume and v.get('Driver')=='local' and v.get('Scope')=='local' and v.get('Options') in (None,{}) and v.get('Labels')=={'dawn.pg19.rehearsal':nonce},'new local volume identity')
    ids=cmd('ps','-a','--no-trunc','-q','--filter','volume='+volume).decode().splitlines()
    need(ids==expected,'unexpected volume consumer')
def rehearsal(role):
    base=INPUT/role
    # Deliberately separate command/owner choice. Inputs are full private encrypted-storage
    # snapshot, never automatically produced or fetched. No external credentials in target.
    meta=private_file(base/'manifest.json')
    m=json.load(meta)
    need(set(m)=={'source','dump_sha256','globals_sha256'} and m['source']['schema']=='dawn-pg19-preflight-v1' and m['source']['role']==role and m['source']['cutover_authority'] is False,'manifest schema/role')
    src=m['source']['inventory']
    need(170000<=src['version_num']<180000 and src['nondefault_tablespaces']==0,'source version/tablespaces')
    dump=private_file(base/'database.dump'); glob=private_file(base/'globals.sql')
    need(filehash(dump)==m['dump_sha256'] and filehash(glob)==m['globals_sha256'],'input SHA256 mismatch')
    need(dump.read(5)==b'PGDMP','full custom-format backup required');dump.seek(0)
    g=globals_bytes(glob.read(8*1024*1024))
    # No pull; exact official image must already exist, after separate owner approval.
    image_id=cmd('image','inspect','--format','{{.Id}}',IMAGE).decode().strip()
    need(re.fullmatch(r'sha256:[a-f0-9]{64}',image_id) is not None,'missing pinned local image')
    data_root=cmd('info','--format','{{.DockerRootDir}}').decode().strip()
    need(data_root.startswith('/') and Path(data_root).is_dir(),'local Docker root required')
    d=os.statvfs(data_root)
    need(d.f_bavail*d.f_frsize>=max(2*src['database_bytes']+os.fstat(dump.fileno()).st_size,4*1024**3),'insufficient rehearsal disk headroom')
    mem=int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')))
    need(mem>=3*1024**2,'insufficient rehearsal RAM headroom')
    nonce=secrets.token_hex(8); name='dawn-pg19-rehearsal-'+role+'-'+nonce; volume=name+'-data'
    need(volume not in cmd('volume','ls','--format','{{.Name}}').decode().splitlines(),'volume collision')
    need(name not in cmd('ps','-a','--format','{{.Names}}').decode().splitlines(),'container collision')
    need(cmd('volume','create','--driver','local','--label','dawn.pg19.rehearsal='+nonce,volume).decode().strip()==volume,'new volume creation')
    volume_guard(volume,nonce,[])
    c=cmd('run','--pull=never','-d','--name',name,'--label','dawn.pg19.rehearsal='+nonce,'--network','none','--restart','no','--memory','2g','--memory-swap','2g','--cpus','1','--pids-limit','128','--security-opt','no-new-privileges','--mount','type=volume,source='+volume+',target=/var/lib/postgresql','-e','POSTGRES_HOST_AUTH_METHOD=trust',IMAGE,'-c','listen_addresses=',timeout=90).decode().strip()
    need(fullid(c),'new container identity')
    print(json.dumps({'rehearsal_container':c,'retained_disposable_volume':volume,'authority':False}),flush=True)
    try:
        volume_guard(volume,nonce,[c])
        mounts=dj('inspect','--format','{{json .Mounts}}',c)
        need(len(mounts)==1 and mounts[0]['Name']==volume and mounts[0]['Destination']=='/var/lib/postgresql','isolated fresh volume')
        deadline=time.monotonic()+120
        while True:
            try:
                cmd('exec','--user','postgres',c,'sh','-ec','test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres',timeout=5);break
            except Hold:
                need(time.monotonic()<deadline,'target readiness timeout');time.sleep(2)
        cmd('exec','-i','--user','postgres',c,'psql','-X','-q','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres','--single-transaction','-f','-',data=g,timeout=120)
        validate_toc(cmd('exec','-i','--user','postgres',c,'pg_restore','-l',stdin=dump,timeout=120),src);dump.seek(0)
        cmd('exec','-i','--user','postgres',c,'pg_restore','--exit-on-error','--create','-U','postgres','-d','postgres',stdin=dump,timeout=7200)
        target=snapshot(c,role,False)
        need(190000<=target['version_num']<200000 and target['data_directory']=='/var/lib/postgresql/19/docker','actual target version/data layout')
        compare(src,target)
        volume_guard(volume,nonce,[c])
        need(filehash(dump)==m['dump_sha256'] and filehash(glob)==m['globals_sha256'],'input changed during restore')
        return dict(schema='dawn-pg19-rehearsal-v1',role=role,source_dump_sha256=m['dump_sha256'],globals_sha256=m['globals_sha256'],actual_target_image=image_id,inventory=target,restore_verified=True,inventory_match=True,backup_lineage_verified=False,full_backup_completeness_verified=False,row_equality_verified=False,application_compatibility_verified=False,cutover_authority=False,retained_disposable_volume=volume)
    finally:
        # Only the exact container created by this invocation. Never remove volume/container.
        cmd('stop','--time','30',c,timeout=45)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['preflight','rehearse']);p.add_argument('role',choices=ROLES);a=p.parse_args()
    need(os.geteuid()==0,'run as root (local operator only)')
    s=Path('/var/run/docker.sock').lstat();need(stat.S_ISSOCK(s.st_mode) and s.st_uid==0,'fixed local root Docker socket required')
    print(json.dumps(preflight(a.role) if a.action=='preflight' else rehearsal(a.role),sort_keys=True))
if __name__=='__main__':
    try: main()
    except Exception as e:
        print('HOLD: '+(str(e) if isinstance(e,Hold) else type(e).__name__),file=sys.stderr);sys.exit(1)

