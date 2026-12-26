#!/usr/bin/env python3
"""Commission the TechShift web signing identity from an operator's WSL account."""
import fcntl, hashlib, json, os, re, shutil, stat, subprocess, sys
from pathlib import Path

repo = 'AngeliqueDawnbringer/techshiftab'
env = 'techshift-website-staging'
secret = 'TECHSHIFT_WEB_SIGN_KEY'
base = f'repos/{repo}'
target = f'{base}/environments/{env}'
folder = Path.home() / 'techshift-signing'
private = folder / 'private.pem'
public = folder / 'public.pem'

def require(ok, msg):
    if not ok:
        sys.exit(msg)

def run(*cmd, data=None):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True).stdout

def api(path, method='GET', obj=None):
    cmd = ['gh','api','--method',method,path]
    if obj is not None:
        cmd.extend(['--input','-'])
    return json.loads(run(*cmd, data=json.dumps(obj).encode() if obj is not None else None))

def items(path, field):
    page = 1
    while True:
        rows = api(f'{path}?per_page=100&page={page}')[field]
        yield from rows
        if len(rows) < 100:
            return
        page += 1

def no_secret():
    for s in items(target+'/secrets','secrets'):
        require(s['name'].upper()!=secret,'Existing GitHub signing secret. Refusing to replace it.')

def check_disabled():
    for v in items(base+'/actions/variables','variables'):
        if v['name'].upper()=='TECHSHIFT_WEB_RELEASE_ENABLED':
            require(v['value'].lower()!='true','Release publishing already enabled. Review before commissioning.')

def setup():
    require(os.geteuid()!=0,'Run from your normal WSL account.')
    os.umask(0o077)
    os.environ['GH_HOST']='github.com'
    os.environ.pop('GH_DEBUG',None)
    for tool in ('gh','openssl','ssh'):
        require(shutil.which(tool), 'Install '+tool+' in WSL first.')
    if subprocess.run(['gh','auth','status','--hostname','github.com'],capture_output=True).returncode:
        subprocess.run(['gh','auth','login','--hostname','github.com','--web'],check=True)
    require(api(base)['permissions']['admin'],'GitHub repo administrator access needed.')
    check_disabled()
    host=input('Production SSH destination (e.g. twilight@server): ').strip()
    require(re.fullmatch(r'(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9_][a-zA-Z0-9_.-]*',host),'Use an SSH host alias or user@hostname.')
    folder.mkdir(mode=0o700,exist_ok=True)
    st=folder.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o077,
            'Signing directory must be owned by you and mode 700.')
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    exists=any(x['name'].lower()==env for x in items(base+'/environments','environments'))
    if exists:
        no_secret()
        require((api(target).get('deployment_branch_policy') or {}).get('custom_branch_policies'),
                'Restrict the existing GitHub environment to the staging branch first. Existing rules left unchanged.')
    else:
        api(target,'PUT',{'deployment_branch_policy':{'protected_branches':False,'custom_branch_policies':True}})
    policies=target+'/deployment-branch-policies'
    if not list(items(policies,'branch_policies')):
        api(policies,'POST',{'name':'staging','type':'branch'})
    rules=list(items(policies,'branch_policies'))
    require([(r['name'],r.get('type')) for r in rules]==[('staging','branch')],'Expected only the staging branch. Check environment protections.')
    no_secret()
    if not os.path.lexists(private):
        require(not os.path.lexists(public),'Public key exists without private key. Restore your backup.')
        with private.open('xb') as f:
            subprocess.run(['openssl','genpkey','-algorithm','ED25519'],stdout=f,check=True)
    st=private.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and not st.st_mode & 0o077,
            'Unsafe private key file. Expected owner-only permissions.')
    pub=run('openssl','pkey','-in',str(private),'-pubout')
    der=run('openssl','pkey','-pubin','-outform','DER',data=pub)
    require(len(der)==44 and der.startswith(bytes.fromhex('302a300506032b6570032100')),'Expected Ed25519.')
    if os.path.lexists(public):
        require(not public.is_symlink() and public.is_file() and public.read_bytes()==pub,'Local public key conflict.')
    else:
        with public.open('xb') as f:
            f.write(pub)
    print('TechShift public key SHA256 (DER):',hashlib.sha256(der).hexdigest(),flush=True)
    remote="""set -eu
umask 077
cd "$HOME"
p=techshift-public.pem
tmp=$(mktemp .techshift-key.XXXXXXXX)
trap 'rm -f -- "$tmp"' EXIT
cat > "$tmp"
if [ ! -e "$p" ] && [ ! -L "$p" ]; then ln -T "$tmp" "$p"; fi
[ -f "$p" ] && [ ! -L "$p" ] && cmp -s "$tmp" "$p" || { echo 'Remote key conflict' >&2; exit 1; }
"""
    subprocess.run(['ssh','-T','-o','StrictHostKeyChecking=yes',host,remote],input=pub,check=True)
    check_disabled()
    no_secret()
    with private.open('rb') as f:
        subprocess.run(['gh','secret','set',secret,'--repo',repo,'--env',env],stdin=f,check=True)
    require(any(s['name']==secret for s in items(target+'/secrets','secrets')),'Confirm secret metadata manually.')
    print('Signing secret configured. Back up',private,'securely. Publishing unchanged.')
    print('On the server, after checking the bootstrap checksum, run: bash ts.sh ~/techshift-public.pem')

if __name__=='__main__':
    try:
        setup()
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        sys.exit('Stopped: '+str(e))
