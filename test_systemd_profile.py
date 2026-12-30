"""Public-safe real systemd smoke: ordinary disposable hosted website job only.
No production controller, route, credentials or registry. No systemd host setup.
"""
import hashlib,json,os,pathlib,re,secrets,stat,subprocess,tempfile,time,unittest
from unittest.mock import patch
FIELDS=('NoNewPrivileges','PrivateTmp','ProtectKernelTunables','ProtectKernelModules','ProtectControlGroups','RestrictRealtime','LockPersonality','RestrictSUIDSGID')
PROFILE={'schema':1,'profile':'updater-systemd-v1'}
ENV={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C'}
UNIT_RE=re.compile(r'dawn-family-profile-fixture-[0-9a-f]{32}\.service')

def need(ok):
    if not ok:raise RuntimeError('FAMILY_PROFILE_NATIVE_HOLD')
def raw(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def run(args,timeout=20,check=True):
    r=subprocess.run(args,env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,check=False)
    need(len(r.stdout)<=16384 and (not check or r.returncode==0));return r

def selected(payload,signature,public,order):
    # Fixed public fixture vocabulary, no unit/command/route input. Signature first.
    run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(public),'-in',str(payload),'-sigfile',str(signature)])
    b=payload.read_bytes();v=json.loads(b);need(raw(v)==b and type(v) is dict and set(v) in ({'schema','component','run','attempt'},{'schema','component','run','attempt','hardening'}))
    need(type(v['schema']) is int and v['schema']==1 and v['component']=='family-fixture' and type(v['run']) is int and type(v['attempt']) is int and [v['run'],v['attempt']]==order)
    if 'hardening' not in v:return ()
    h=v['hardening'];need(type(h) is dict and set(h)==set(PROFILE) and type(h['schema']) is int and h==PROFILE);return tuple(x+'=yes' for x in FIELDS)

CHILD=r'''import json,os,pathlib,re,subprocess,sys
unit,marker=sys.argv[1:];fields=('NoNewPrivileges','PrivateTmp','ProtectKernelTunables','ProtectKernelModules','ProtectControlGroups','RestrictRealtime','LockPersonality','RestrictSUIDSGID')
if not re.fullmatch(r'dawn-family-profile-fixture-[0-9a-f]{32}\.service',unit):raise SystemExit(1)
if not re.fullmatch(r'/tmp/dawn-family-profile-fixture-[0-9a-f]{32}/outside-marker',marker):raise SystemExit(1)
env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C'}
r=subprocess.run(['/usr/bin/systemctl','show',unit,*('--property='+k for k in (*fields,'InvocationID','MainPID','Transient'))],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=10)
pairs=[x.split('=',1) for x in r.stdout.decode().splitlines()];v=dict(pairs)
if len(pairs)!=len(v) or set(v)!=set((*fields,'InvocationID','MainPID','Transient')):raise SystemExit(1)
status=dict(x.split(':',1) for x in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in x)
mounts=[]
for line in pathlib.Path('/proc/self/mountinfo').read_text().splitlines():
 parts=line.split(' ');mounts.append((parts[4],parts[5].split(',')))
def ro(path):
 hits=[(p,opts) for p,opts in mounts if p=='/' or path==p or path.startswith(p+'/')];return 'ro' in max(hits,key=lambda x:len(x[0]))[1]
print(json.dumps({'fields':{k:v[k] for k in fields},'invocation':v['InvocationID'],'own_main':v['MainPID']==str(os.getpid()),'transient':v['Transient']=='yes','nnp':status['NoNewPrivs'].strip()=='1','seccomp':status['Seccomp'].strip()=='2','module_cap_dropped':not(int(status['CapBnd'].strip(),16)&(1<<16)),'mount_namespace':os.readlink('/proc/self/ns/mnt'),'outside_tmp_invisible':not pathlib.Path(marker).exists(),'kernel_ro':ro('/proc/sys'),'cgroup_ro':ro('/sys/fs/cgroup')},sort_keys=True))'''

def host_preflight():
    need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='AngeliqueDawnbringer/install-scripts' and os.environ.get('GITHUB_JOB')=='runtimes' and os.environ.get('RUNNER_OS')=='Linux')
    need(pathlib.Path('/proc/1/comm').read_text().strip()=='systemd' and stat.S_ISSOCK(pathlib.Path('/run/systemd/private').lstat().st_mode))
    need(run(['/usr/bin/systemctl','is-system-running'],check=False).stdout.strip() in (b'running',b'degraded'))
    run(['/usr/bin/sudo','-n','/usr/bin/true'])

def loaded(unit):
    need(UNIT_RE.fullmatch(unit));r=run(['/usr/bin/systemctl','show',unit,'--all','--property=LoadState','--property=Description','--property=Transient'],check=False)
    pairs=[x.split('=',1) for x in r.stdout.decode().splitlines()];v=dict(pairs);need(len(pairs)==len(v) and set(v)=={'LoadState','Description','Transient'});return v

def absent(unit):
    for _ in range(30):
        if loaded(unit)['LoadState']=='not-found':return
        time.sleep(.1)
    raise RuntimeError('FAMILY_PROFILE_NATIVE_HOLD')

def invoke(unit,marker,properties):
    need(UNIT_RE.fullmatch(unit) and properties in ((),tuple(x+'=yes' for x in FIELDS)));absent(unit)
    desc='Dawn disposable family profile '+unit
    try:
        args=['/usr/bin/sudo','-n','/usr/bin/systemd-run','--quiet','--wait','--collect','--pipe','--unit='+unit,'--description='+desc,'--property=Type=exec','--property=TimeoutStartSec=30s','--property=RuntimeMaxSec=30s','--property=PrivateNetwork=yes',*('--property='+x for x in properties),'/usr/bin/python3','-I','-B','-c',CHILD,unit,str(marker)]
        r=run(args,timeout=55);v=json.loads(r.stdout);need(type(v) is dict and set(v)=={'fields','invocation','own_main','transient','nnp','seccomp','module_cap_dropped','mount_namespace','outside_tmp_invisible','kernel_ro','cgroup_ro'} and set(v['fields'])==set(FIELDS) and re.fullmatch(r'(?!0+$)[a-f0-9]{32}',v['invocation']) and v['own_main'] is True and v['transient'] is True)
        return v
    finally:
        v=loaded(unit)
        if v['LoadState']!='not-found':
            need(v['Description']==desc and v['Transient']=='yes');run(['/usr/bin/sudo','-n','/usr/bin/systemctl','stop',unit]);absent(unit)

def assert_next(before,after,host_mount):
    need(before['invocation']!=after['invocation'] and after['fields']==dict.fromkeys(FIELDS,'yes') and after['mount_namespace']!=host_mount)
    need(all(after[k] is True for k in ('own_main','transient','nnp','seccomp','module_cap_dropped','outside_tmp_invisible','kernel_ro','cgroup_ro')))

def native():
    host_preflight();nonce=secrets.token_hex(16);unit='dawn-family-profile-fixture-'+nonce+'.service';host_mount=os.readlink('/proc/self/ns/mnt')
    with tempfile.TemporaryDirectory(prefix='dawn-family-profile-signature-') as td:
        root=pathlib.Path(td);key=root/'key';pub=root/'public';payload=root/'manifest';sig=root/'signature';marker_dir=pathlib.Path('/tmp')/('dawn-family-profile-fixture-'+nonce)
        marker_dir.mkdir(mode=0o700);marker=marker_dir/'outside-marker';marker.write_text('fixture')
        try:
            run(['/usr/bin/openssl','genpkey','-algorithm','ED25519','-out',str(key)]);run(['/usr/bin/openssl','pkey','-in',str(key),'-pubout','-out',str(pub)])
            def sign(v):
                payload.write_bytes(raw(v));run(['/usr/bin/openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(payload),'-out',str(sig)])
            v={'schema':1,'component':'family-fixture','run':1,'attempt':1};sign(v);before=invoke(unit,marker,selected(payload,sig,pub,[1,1]));need(before['outside_tmp_invisible'] is False)
            v['hardening']={'schema':1,'profile':'foreign'};sign(v)
            try:selected(payload,sig,pub,[1,1])
            except RuntimeError:pass
            else:raise RuntimeError('FAMILY_PROFILE_NATIVE_HOLD')
            v['hardening']=PROFILE;sign(v);props=selected(payload,sig,pub,[1,1]);payload.write_bytes(raw(dict(v,run=2)))
            try:selected(payload,sig,pub,[1,1])
            except RuntimeError:pass
            else:raise RuntimeError('FAMILY_PROFILE_NATIVE_HOLD')
            sign(v);after=invoke(unit,marker,selected(payload,sig,pub,[1,1]));assert_next(before,after,host_mount);absent(unit)
            proof={'schema':'family-profile-public-native-v1','before_invocation':before['invocation'],'after_invocation':after['invocation'],'effective':after['fields'],'process':{k:after[k] for k in ('own_main','transient','nnp','seccomp','module_cap_dropped','outside_tmp_invisible','kernel_ro','cgroup_ro')},'mount_namespace_separate':after['mount_namespace']!=host_mount,'scope':'synthetic-signed-profile;no-private-route-claim'}
            print('FAMILY_PROFILE_NATIVE_V1 '+raw(proof).decode())
            print('PASS real disposable systemd signed fixture next invocation eight effective fields; no private route claim')
        finally:marker.unlink();marker_dir.rmdir()

class Offline(unittest.TestCase):
    def test_exact_effective_fields(self):
        b={'invocation':'1'*32};a=dict(invocation='2'*32,fields=dict.fromkeys(FIELDS,'yes'),mount_namespace='new',**dict.fromkeys(('own_main','transient','nnp','seccomp','module_cap_dropped','outside_tmp_invisible','kernel_ro','cgroup_ro'),True));assert_next(b,a,'old')
        for k in ('nnp','kernel_ro','cgroup_ro','outside_tmp_invisible','module_cap_dropped','seccomp','own_main','transient'):
            with self.assertRaises(RuntimeError):assert_next(b,dict(a,**{k:False}),'old')
        for x in (dict(a,invocation=b['invocation']),dict(a,mount_namespace='old'),dict(a,fields=dict.fromkeys(FIELDS,'no'))):
            with self.assertRaises(RuntimeError):assert_next(b,x,'old')
    def test_synthetic_signed_selector(self):
        with tempfile.TemporaryDirectory() as d:
            r=pathlib.Path(d);key=r/'key';pub=r/'pub';msg=r/'msg';sig=r/'sig'
            run(['/usr/bin/openssl','genpkey','-algorithm','ED25519','-out',str(key)]);run(['/usr/bin/openssl','pkey','-in',str(key),'-pubout','-out',str(pub)])
            v={'schema':1,'component':'family-fixture','run':1,'attempt':1}
            def sign(x):
                msg.write_bytes(raw(x));run(['/usr/bin/openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(msg),'-out',str(sig)])
            sign(v);self.assertEqual(selected(msg,sig,pub,[1,1]),())
            sign(dict(v,hardening=PROFILE));self.assertEqual(selected(msg,sig,pub,[1,1]),tuple(x+'=yes' for x in FIELDS))
            for bad in (dict(v,hardening={'schema':True,'profile':'updater-systemd-v1'}),dict(v,hardening=dict(PROFILE,unit='ssh.service')),dict(v,component='foreign')):
                sign(bad)
                with self.assertRaises(RuntimeError):selected(msg,sig,pub,[1,1])
            sign(dict(v,hardening=PROFILE));msg.write_bytes(raw(v))
            with self.assertRaises(RuntimeError):selected(msg,sig,pub,[1,1])
    def test_no_local_activation(self):
        with patch.dict(os.environ,{},clear=True),patch(__name__+'.run') as r:
            with self.assertRaises(RuntimeError):host_preflight()
            r.assert_not_called()
if __name__=='__main__':unittest.main()
