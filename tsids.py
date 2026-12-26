#!/usr/bin/env python3
"""TechShift typed article-ID existence check; read-only owner operator."""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

D=Path('/var/lib/techshift-web-production')
ETC=Path('/etc/techshift-web-production')
PORT={'blue':28281,'green':28282}
ENV={'HOME':'/root','PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8',
     'DOCKER_CONFIG':str(ETC),'DOCKER_HOST':'unix:///var/run/docker.sock'}
IDS=[(kind,i) for kind in ('news','post') for i in range(1040,1200,10)]+[('news',810)]
PHP=r'''<?php
declare(strict_types=1);
ini_set('display_errors','0');
ini_set('log_errors','0');
try {
    require '/srv/web/app/content.php';
    $db=webDatabase('web_reader');
    $db->exec('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY');
    $db->exec("SET LOCAL statement_timeout = '2s'");
    $q=$db->prepare('SELECT web.read_content(?,?,?)');
    $ids=[];
    foreach (['news','post'] as $kind)
        for ($i=1040;$i<1200;$i+=10) $ids[]=[$kind,$i];
    $ids[]=['news',810];
    $out=[];
    foreach ($ids as [$kind,$id]) {
        $q->execute(['reserved',(string)$id,$kind]);
        $raw=$q->fetchColumn();
        if (!is_string($raw)) throw new RuntimeException('HOLD');
        $rows=json_decode($raw,true,4,JSON_THROW_ON_ERROR);
        $q->closeCursor();
        if ($rows!==[] && $rows!==[$id]) throw new RuntimeException('HOLD');
        $out[]=['type'=>$kind,'id'=>$id,'reserved'=>$rows!==[]];
    }
    $db->exec('ROLLBACK');
    echo json_encode($out,JSON_THROW_ON_ERROR),"\n";
} catch (Throwable $e) { exit(1); }
'''

def require(ok):
    if not ok: raise ValueError('HOLD')

def protected(path, limit, read=True):
    require(path.parent.resolve()==path.parent)
    p=path.parent.stat()
    require(p.st_uid==0 and not p.st_mode & 0o022)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK)
    keep=False
    try:
        s=os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and
                s.st_nlink==1 and not s.st_mode & 0o022 and s.st_size<=limit)
        if not read:
            keep=True
            return fd
        data=os.read(fd,limit+1)
        t=os.fstat(fd)
        require(len(data)==s.st_size and (t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns)==
                (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns))
        return data
    finally:
        if not keep: os.close(fd)

def route(slot):
    return ('# TechShift web production\nlocation / {\n'
            '    proxy_set_header Host $host;\n    proxy_set_header X-Forwarded-Proto https;\n'
            '    proxy_set_header X-Forwarded-For $remote_addr;\n'
            '    proxy_pass http://127.0.0.1:'+str(PORT[slot])+';\n}\n').encode()

def selection():
    raw=protected(D/'state.json',262144)
    s=json.loads(raw)
    slot=s['active']
    require(slot in PORT and 'pending' not in s)
    v=s['slots'][slot]
    sha=v['sha']; digest=v['images'][0]
    require(re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?',sha) and
            re.fullmatch(r'sha256:[a-f0-9]{64}',digest))
    require(protected(ETC/'route.conf',4096)==route(slot))
    return raw,slot,sha,'ghcr.io/angeliquedawnbringer/techshift-web@'+digest

def docker(*args,data=None):
    p=subprocess.run(['/usr/bin/docker',*args],input=data,stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL,env=ENV,timeout=90,check=True)
    require(len(p.stdout)<=16384)
    return p.stdout.decode().strip()

def identify(slot,sha,image):
    project='techshift-web-'+slot
    ids=docker('ps','--no-trunc','-q','--filter','status=running','--filter',
               'label=com.docker.compose.project='+project,'--filter',
               'label=com.docker.compose.service=website').splitlines()
    require(len(ids)==1 and re.fullmatch(r'[a-f0-9]{64}',ids[0]))
    cid=ids[0]
    fmt=('{{.Id}}|{{.Name}}|{{.State.Running}}|{{.State.Health.Status}}|'
         '{{index .Config.Labels "com.docker.compose.project"}}|'
         '{{index .Config.Labels "com.docker.compose.service"}}|'
         '{{index .Config.Labels "org.opencontainers.image.revision"}}|'
         '{{index .Config.Labels "org.opencontainers.image.source"}}|'
         '{{.Config.Image}}|{{.Config.User}}')
    require(docker('inspect','--type','container','--format',fmt,cid)==
            '|'.join([cid,'/'+project+'-website-1','true','healthy',project,'website',
                     sha,'https://github.com/AngeliqueDawnbringer/techshiftab',image,'www-data']))
    return cid

def validate(data):
    rows=json.loads(data)
    require(type(rows) is list and len(rows)==len(IDS))
    for row,(kind,i) in zip(rows,IDS):
        require(type(row) is dict and set(row)=={'type','id','reserved'} and
                row['type']==kind and type(row['id']) is int and row['id']==i and
                type(row['reserved']) is bool)
    return rows

def check():
    require(os.geteuid()==0 and len(sys.argv)==1)
    fd=protected(D/'update.lock',4096,False)
    try:
        fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        snap=selection()
        cid=identify(*snap[1:])
        rows=validate(docker('exec','-i','--user','www-data',cid,'php',
                             '-d','display_errors=0','-d','log_errors=0',data=PHP.encode()))
        require(selection()==snap and identify(*snap[1:])==cid)
        return rows
    finally:
        os.close(fd)

if __name__=='__main__':
    try: print(json.dumps(check(),separators=(',',':')))
    except Exception:
        print('HOLD: no complete typed ID evidence')
        sys.exit(1)
