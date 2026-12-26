#!/usr/bin/python3
import sys,os,subprocess as sp,fcntl,json,hashlib,time,tempfile,shutil,re,secrets
from pathlib import Path
os.umask(0o077)
os.environ.clear()
os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
D=Path('/var/lib/dawn-rollout')
def need(ok,s):
    if not ok: raise RuntimeError(s)
def docker(*args,timeout=60):
    return sp.check_output(['docker',*args],text=True,timeout=timeout).strip()
def dbexec(r,c,*a):
    if r=='web':return ['docker','exec',c,*a]
    return ['docker','exec',c,'sh','-ec','export PGPASSWORD=$(cat /pg-admin); exec "$@"','sh',*a]
def source(r,c,q):
    return sp.check_output(dbexec(r,c,'psql','-U','postgres','-d','dawnbringer_'+r,'-XAtqc',q),text=True,timeout=30).strip()
def report(path,result):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,sort_keys=True))
    os.replace(tmp,path)
def rehearse(r,ref):
    n={'api':'dawn-api-db-db-api-1','web':'dawn-web-db-web-1'}[r]
    c=json.loads(docker('inspect',n))[0]
    cid=c['Id']
    need(c['Config']['Labels']['com.docker.compose.service']=='db-'+r and c['State']['Health']['Status']=='healthy','Unexpected database')
    src=int(source(r,cid,'show server_version_num'))
    need(src//10000==17,'Wrong PostgreSQL major')
    out=D/('pg-'+r+'.json')
    receipt=dict(at=int(time.time()),running=c['Image'],candidate=ref,version=src,status='testing')
    if docker('image','inspect','-f','{{.Id}}',ref)==c['Image']:
        report(out,dict(receipt,status='current'))
        print(r,'PostgreSQL 17 image current')
        return
    report(out,receipt)
    size=int(source(r,cid,'select sum(pg_database_size(datname)) from pg_database'))
    need(shutil.disk_usage(D).free>max(5*1024**3,5*size+2*1024**3),'Insufficient restore space')
    user='rehearsal_'+secrets.token_hex(8)
    db='dawnbringer_'+r
    statement="SELECT extname,extversion FROM pg_extension ORDER BY 1"
    relations="SELECT nspname,relname,relkind FROM pg_class JOIN pg_namespace n ON n.oid=relnamespace WHERE nspname NOT LIKE 'pg_%' AND nspname!='information_schema' ORDER BY 1,2,3"
    expected=[source(r,cid,q) for q in (statement,relations)]
    need(expected[1],'Empty schema')
    with tempfile.TemporaryDirectory(dir=D) as tmp:
        dump=Path(tmp)/'cluster.sql'
        with dump.open('wb') as f:
            sp.run(dbexec(r,cid,'pg_dumpall','-U','postgres','--no-role-passwords','--no-tablespaces'),stdout=f,timeout=1200,check=True)
        with dump.open('rb') as f:
            receipt['dump_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
        test=docker('run','--pull=never','--rm','-d','--network','none','--memory','1g','--cpus','1','--label','net.dawn.rehearsal='+r,'-e','POSTGRES_USER='+user,'-e','POSTGRES_DB='+user,'-e','POSTGRES_HOST_AUTH_METHOD=trust',ref,'-c','listen_addresses=')
        try:
            def sql(q,name=db):
                return docker('exec',test,'psql','-U',user,'-d',name,'-XAtqc',q)
            for i in range(90):
                if docker('exec',test,'cat','/proc/1/comm')=='postgres':
                    try:
                        dst=int(sql('show server_version_num',user))
                        break
                    except sp.CalledProcessError:pass
                time.sleep(1)
            else:raise RuntimeError('Test database unavailable')
            need(src<=dst<180000,'Unsupported database change')
            with dump.open('rb') as f:
                sp.run(['docker','exec','-i',test,'psql','-X','-v','ON_ERROR_STOP=1','-U',user,'-d',user],stdin=f,stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True,timeout=1800)
            need(expected==[sql(q) for q in (statement,relations)],'Unexpected restored schema')
            if r=='web':need(sql("SET ROLE web_reader; SELECT web.read_content('settings','')?'headline'").endswith('t'),'Reader failed')
            else:need(sql("SELECT count(*) FROM pg_namespace WHERE nspname='api'")=='1','API schema missing')
            need(docker('inspect','-f','{{.Id}}',n)==cid,'Database replaced during test')
            report(out,dict(receipt,status='rehearsed',candidate_version=dst))
            print(r,'isolated PostgreSQL restore passed',src,dst,'maintenance pending')
        finally:
            docker('rm','-fv',test)
if __name__=='__main__':
    lock=open('/run/dawn-db-rehearsal.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(shutil.disk_usage(D).free>5*1024**3,'Not enough space')
    # Resolve the official channel without changing the existing local deployment tag.
    try: raw=docker('buildx','imagetools','inspect','docker.io/library/postgres:17-bookworm',timeout=120)
    except sp.CalledProcessError:
        manifest=json.loads(docker('manifest','inspect','--verbose','docker.io/library/postgres:17-bookworm',timeout=120))
        arch={'x86_64':'amd64','aarch64':'arm64'}[os.uname().machine]
        matches=[row['Descriptor']['digest'] for row in manifest if row['Descriptor'].get('platform',{}).get('os')=='linux' and row['Descriptor']['platform']['architecture']==arch]
        need(len(matches)==1,'Ambiguous candidate')
        raw='Digest: '+matches[0]
    d=re.findall(r'^Digest:\s+(sha256:[0-9a-f]{64})\s*$',raw,re.M)
    need(len(d)==1,'Unknown official image digest')
    ref='docker.io/library/postgres@'+d[0]
    docker('pull',ref,timeout=300)
    failed=[]
    for r in ('web','api'):
        try:rehearse(r,ref)
        except Exception as e:
            print('HELD',r,str(e) if isinstance(e,RuntimeError) else type(e).__name__)
            failed.append(r)
    need(not failed,'One or more database rehearsals held')
