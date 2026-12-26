#!/usr/bin/env python3
"""Commission the TechShift web signing identity from an operator's WSL account."""
import base64, fcntl, hashlib, json, os, shutil, stat, subprocess, sys
from pathlib import Path
import ctypes as C
import ctypes.util
import getpass
import urllib.request
import urllib.error

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

client = urllib.request.build_opener(NoRedirect)
token = None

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
    request = urllib.request.Request('https://api.github.com/'+path,
        method=method, data=json.dumps(obj).encode() if obj is not None else None,
        headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json',
                 'Content-Type':'application/json','User-Agent':'TechShift-WSL'})
    try:
        with client.open(request,timeout=30) as reply:
            return json.loads(reply.read() or b'{}')
    except urllib.error.HTTPError as e:
        sys.exit(f'GitHub HTTP {e.code} on {method} {path}. Check repository access and token permissions.')

def encrypt(key, data):
    lib = C.CDLL(ctypes.util.find_library('sodium') or 'libsodium.so.23')
    require(lib.sodium_init()>=0,'Cannot initialize libsodium.')
    require(len(key)==lib.crypto_box_publickeybytes(),'Invalid GitHub encryption key.')
    out=C.create_string_buffer(len(data)+lib.crypto_box_sealbytes())
    lib.crypto_box_seal.argtypes=[C.c_void_p,C.c_char_p,C.c_ulonglong,C.c_char_p]
    require(lib.crypto_box_seal(out,data,len(data),key)==0,'Secret encryption failed.')
    return base64.b64encode(out.raw).decode()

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
    require(shutil.which('openssl'), 'OpenSSL is required.')
    if sys.argv[1:]==['--console']:
        require(public.is_file() and not public.is_symlink(),'Missing public.pem. Restore the original public key.')
        der=run('openssl','pkey','-pubin','-in',str(public),'-outform','DER')
        require(len(der)==44 and der.startswith(bytes.fromhex('302a300506032b6570032100')),'Expected Ed25519.')
        print('TechShift public key SHA256 (DER):',hashlib.sha256(der).hexdigest())
        console(der)
        return
    require(sys.argv[1:] in ([],['--offline']), 'Use ts-key.py [--offline|--console]')
    folder.mkdir(mode=0o700,exist_ok=True)
    st=folder.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o077,
            'Signing directory must be owned by you and mode 700.')
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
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
    print('Back up',private,'securely. Publishing unchanged.')
    global token
    if len(sys.argv)==1:
        require(sys.stdin.isatty(),'Run interactively or pass --offline.')
        print('Optional token for techshiftab only: Actions read, Variables read, Environments write.')
        print('Administration write is needed to create the environment or branch rule.')
        token=getpass.getpass('GitHub token (Enter for browser setup): ').strip()
    if token:
        provision()
        token=None
    else:
        print(f'Open https://github.com/{repo}/settings/environments')
        print('Create/select',env,'and restrict deployments to the staging branch only.')
        print('Add environment secret',secret,'from private.pem. Stop if already present.')
        print('Keep publishing disabled. Confirm the public key matches before installation.')
    console(der)

def console(der):
    print('Paste each line into the production console. Stop on any error or checksum mismatch.')
    print('R=https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts')
    print('V=fced267b984fe84a369e533c6de048f5554b65316e321bc710663e8d0065526a')
    print('curl -fsSL "$R/$V/install-techshift-web.sh" -o ts.sh')
    print('K='+base64.b64encode(der).decode())
    print('echo "bdb0770cb2ad330546ffad48acd140389caa896e8d8a9560fa3e91d9c98d7367  ts.sh"|sha256sum -c -&& bash ts.sh --der "$K"')
    print('Compare the displayed fingerprint with the WSL SHA256 above before confirming.')

def provision():
    check_disabled()
    api(base)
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
    k=api(target+'/secrets/public-key')
    encrypted=encrypt(base64.b64decode(k['key'],validate=True),private.read_bytes())
    check_disabled()
    no_secret()
    api(target+'/secrets/'+secret,'PUT',{'key_id':k['key_id'],'encrypted_value':encrypted})
    require(any(s['name']==secret for s in items(target+'/secrets','secrets')),'Confirm secret metadata manually.')
    print('Signing secret configured.')

if __name__=='__main__':
    try:
        setup()
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        sys.exit('Stopped: '+str(e))
