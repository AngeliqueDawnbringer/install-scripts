"""Owner-local disposable rootless daemon custody probe, source-only held.
Never mount or inspect actual ledger/issuer, credentials or production paths.
"""
import json,os,pathlib,re,secrets,stat,subprocess,tempfile
P=pathlib.Path
READY=False
ENGINE='unix:///srv/dawn-image-build/socket/docker.sock'
PYREF='docker.io/library/python@sha256:493c6c74ffc9a9c235ac232846b1fef2820e08dcdf3ac3218b31a9ca074ff66d'
PYID='sha256:1aa6f25f1b9e3956c73e545a3d8077d93cde4396a8455a7fb29e46842bd3ca13'
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'C.UTF-8'}
class Hold(Exception):pass
def need(ok,reason):
 if not ok:raise Hold(reason)
SOCKET_PIN=None
def socket_identity():
 p=P(ENGINE.removeprefix('unix://'));s=p.lstat()
 need(p.resolve(strict=True)==p and stat.S_ISSOCK(s.st_mode) and identity(s)[2:]==(1002,1002,0o660),'BUILDER_SOCKET')
 return identity(s)
def cmd(*a):
 need(SOCKET_PIN is not None and socket_identity()==SOCKET_PIN,'BUILDER_SOCKET_CHANGED')
 result=subprocess.run(['/usr/bin/docker','--host',ENGINE,*a],env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
 need(socket_identity()==SOCKET_PIN,'BUILDER_SOCKET_CHANGED');return result
def out(*a):
 p=cmd(*a);need(p.returncode==0 and len(p.stdout)<=65536 and len(p.stderr)<=65536,'PROBE_COMMAND');return p.stdout
def identity(a):return (a.st_dev,a.st_ino,a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def inspect(cid):
 v=json.loads(out('container','inspect',cid));need(type(v) is list and len(v)==1 and v[0]['Id']==cid,'PROBE_CONTAINER');return v[0]
# This exact parser is compiled into both disposable container branches.
MAP_SOURCE="""def valid_mapping(rows):
 if not rows or rows[0]!=[0,1002,1] or len(rows)>340:return False
 for i,row in enumerate(rows):
  if len(row)!=3 or any(type(x) is not int for x in row):return False
  a,b,n=row
  if a<0 or b<=0 or n<=0 or a+n>2**32-1 or b+n>2**32-1:return False
  for c,d,m in rows[:i]:
   if a<c+m and c<a+n or b<d+m and d<b+n:return False
 return True
"""
exec(MAP_SOURCE)
BODY="""import os,json,sys
"""+MAP_SOURCE+"""def mapping(name):
 with open('/proc/self/'+name+'_map') as f:
  raw=f.read(65537)
 if len(raw)>65536:raise SystemExit(3)
 return [list(map(int,l.split())) for l in raw.splitlines()]
if sys.argv[1]=='control':
 if not valid_mapping(mapping('uid')) or not valid_mapping(mapping('gid')):raise SystemExit(3)
 p='/probe/control'
 with open(p,'x') as f:f.write('fixture-only')
 if open(p).read()!='fixture-only':raise SystemExit(3)
 os.unlink(p)
 print('CONTROL_PASS')
else:
 if not valid_mapping(mapping('uid')) or not valid_mapping(mapping('gid')):raise SystemExit(3)
 for path,mode in [('/probe/sentinel','r'),('/probe/new','x')]:
  try:
   with open(path,mode) as f:
    if mode=='r':f.read()
    else:f.write('fixture')
  except PermissionError:continue
  else:raise SystemExit(4)
 print('ROOT_CUSTODY_DENIED')
"""
def denied_phase(stderr,path,phase):
 # Require exact source path and mount/setup-specific phase, not generic
 # incidental permission failure. No raw stderr retained.
 if type(stderr) is not bytes or len(stderr)>65536:return False
 low=stderr.lower();p=str(path).encode()
 markers=(b'error while creating mount source path',b'bind source path',b'failed to stat',b'stat ') if phase=='create' else (b'error mounting',b'failed to mount',b'failed to bind mount')
 return any(re.search(rb'(?<![A-Za-z0-9_./-])'+re.escape(p)+rb'(?![A-Za-z0-9_./-])',line) is not None and b'permission denied' in line.lower() and any(x in line.lower() for x in markers) for line in stderr.splitlines())
def probe(expected_socket_pin=None):
 global SOCKET_PIN
 need(READY is True,'NATIVE_PROBE_NOT_COMMISSIONED')
 need(os.geteuid()==os.getegid()==0,'OWNER_ROOT_REQUIRED')
 # Only current authorized dedicated rootless daemon, exact cached image.
 SOCKET_PIN=socket_identity();need(expected_socket_pin is not None and SOCKET_PIN==expected_socket_pin,'BUILDER_SOCKET_PREAPPROVAL')
 info=json.loads(out('info','--format','{{json .SecurityOptions}}'));need(type(info) is list and 'name=rootless' in info,'ROOTLESS_REQUIRED')
 image=json.loads(out('image','inspect',PYREF));need(len(image)==1 and image[0]['Id']==PYID and image[0]['Os']=='linux' and image[0]['Architecture']=='amd64' and PYREF.split('@')[1] in {x.split('@')[-1] for x in image[0]['RepoDigests']},'CACHED_IMAGE')
 # Owner-authorized future run: exact fresh root-owned test-only /srv sibling.
 # No actual protected state or issuer ever passed to Docker.
 root=P(tempfile.mkdtemp(prefix='dawn-fixture-custody-probe-',dir='/srv'));os.chown(root,0,1002);root.chmod(0o710);root_pin=identity(root.lstat());nonce=secrets.token_hex(16);label='net.dawn.fixture-custody-probe='+nonce
 objects={};children={};success=False
 def owned(cid,key):
  need(identity(root.lstat())==root_pin,'PROBE_ROOT_RACE')
  o=inspect(cid);need(o['Config']['Labels'].get('net.dawn.fixture-custody-probe')==nonce and o['Image']==PYID and o['HostConfig']['NetworkMode']=='none' and o['HostConfig']['Privileged'] is False and o['HostConfig']['ReadonlyRootfs'] is True and not o['HostConfig'].get('PortBindings') and o['Config']['User']=='0:0' and set(o['HostConfig'].get('CapDrop') or [])=={'ALL'} and not o['HostConfig'].get('CapAdd') and set(o['HostConfig'].get('SecurityOpt') or []) in ({'no-new-privileges:true'},{'no-new-privileges'}) and o['HostConfig'].get('UsernsMode','')=='' and not o['HostConfig'].get('GroupAdd'),'PROBE_OWNERSHIP')
  mounts=o['Mounts'];need(len(mounts)==1 and mounts[0]['Destination']=='/probe' and mounts[0]['Source']==str(root/key) and mounts[0]['Type']=='bind' and mounts[0]['RW'] is True,'PROBE_MOUNT');return o
 try:
  for key in ('control','ledger','issuer'):
   p=root/key;p.mkdir(mode=0o700)
   if key=='control':os.chown(p,1002,1002)
   else:
    (p/'sentinel').write_text('fixture-only');(p/'sentinel').chmod(0o600)
   children[key]=identity(p.lstat())
  for key in ('control','ledger','issuer'):
   p=root/key;need(identity(p.lstat())==children[key],'PROBE_CHILD_RACE')
   name='edge-fixture-custody-'+nonce+'-'+key
   c=cmd('create','--name',name,'--label',label,'--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','0:0','--mount','type=bind,source='+str(p)+',target=/probe','--entrypoint','/usr/local/bin/python3',PYID,'-I','-B','-c',BODY,'control' if key=='control' else 'deny')
   need(len(c.stdout)<=65536 and len(c.stderr)<=65536,'PROBE_OUTPUT')
   if c.returncode!=0:
    # Only exact permission denial, never incidental setup/image failure.
    need(key!='control' and denied_phase(c.stderr,p,'create'),'PROBE_CREATE_HOLD')
    # No cleanup-by-name: any ambiguous partial object is a HOLD.
    need(not out('container','ls','-aq','--filter','name=^/'+name+'$'),'PROBE_PARTIAL_OBJECT')
    continue
   cid=c.stdout.decode('ascii').strip();need(re.fullmatch('[a-f0-9]{64}',cid) is not None,'PROBE_ID');objects[key]=cid;owned(cid,key)
   result=cmd('start','-a',cid)
   o=owned(cid,key);need(o['State']['Running'] is False,'PROBE_RUNNING')
   if key=='control':need(result.returncode==0 and o['State']['ExitCode']==0 and result.stdout==b'CONTROL_PASS\n','CONTROL_HOLD')
   else:need((result.returncode==0 and o['State']['ExitCode']==0 and result.stdout==b'ROOT_CUSTODY_DENIED\n') or (result.returncode!=0 and not result.stdout and denied_phase(result.stderr,p,'start') and o['State']['Status'] in ('created','exited')),'ROOT_CUSTODY_NOT_DENIED')
  for key in ('ledger','issuer'):
   p=root/key;need(identity(p.lstat())==children[key] and list(p.iterdir())==[p/'sentinel'] and (p/'sentinel').read_text()=='fixture-only','SENTINEL_CHANGED')
  need(not list((root/'control').iterdir()),'CONTROL_NOT_EMPTY');success=True
 finally:
  for key,cid in objects.items():
   o=owned(cid,key);need(o['State']['Running'] is False,'PROBE_CLEANUP_HOLD');out('container','rm',cid)
  if success:
   for key in ('ledger','issuer'):
    p=root/key;need(identity(p.lstat())==children[key] and list(p.iterdir())==[p/'sentinel'] and (p/'sentinel').read_text()=='fixture-only','SENTINEL_CHANGED');(p/'sentinel').unlink();p.rmdir()
   p=root/'control';need(identity(p.lstat())==children['control'] and not list(p.iterdir()),'CONTROL_CLEANUP_HOLD');p.rmdir();need(identity(root.lstat())==root_pin and not list(root.iterdir()),'PROBE_ROOT_RACE');root.rmdir()
  # On unexpected failure preserve exact owned test-only evidence, no broad cleanup.
 need(success,'PROBE_HOLD')
 print(json.dumps({'schema':'dawn-fixture-disposable-custody-v1','actual_rootless_uid_gid_control':True,'actual_disposable_root_ledger_issuer_denied':True,'actual_builder_child_empty_cleanup':True,'actual_protected_live_paths_accessed':False,'publication_authorized':False},sort_keys=True,separators=(',',':')))
if __name__=='__main__':
 try:probe()
 except Hold as exc:raise SystemExit('Fixture custody probe HOLD: '+str(exc))
