"""Held actual Docker-backed normal controller fixture for existing installer
public API runtime matrix. Synthetic signed/Edge identities are explicit;
actual Docker roles, immutable image ID, mounts, caps, sockets and journal
effects are exercised. No real API site, key, DB, vault or registry access.
Only the already-built ordinary public CI fixture image is permitted.
"""
import copy,json,os,re,secrets,socket,subprocess,tempfile,time
from pathlib import Path
from unittest.mock import patch
from test_normal_lifecycle import Journal,Builder
from test_normal_plan import digest
import normal_apply as Q
import normal_plan as N
import normal_authority as A
import first_target as F
import runtime_adapter as L
import controller as C
import broker_mounts as B
import api_route_contract as AC
READY=True
HTTP=tuple(AC.HTTP)
IMAGE='dawn-patch-api:tested'
def need(ok):
    if not ok:raise RuntimeError('API_NORMAL_NATIVE_FIXTURE_HOLD')
def call(*args,timeout=60):
    p=subprocess.run(['/usr/bin/docker',*args],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=timeout)
    need(type(p.stdout) is bytes and len(p.stdout)<=2097152);return p.stdout
def inspect(cid):
    need(type(cid) is str and re.fullmatch('[a-f0-9]{64}',cid) is not None)
    rows=json.loads(call('container','inspect',cid));need(len(rows)==1 and rows[0]['Id']==cid);return rows[0]
def fetch_image():
    rows=json.loads(call('image','inspect',IMAGE));need(len(rows)==1 and re.fullmatch('sha256:[a-f0-9]{64}',rows[0]['Id']) is not None);return rows[0]['Id']
SERVER="""import http.server,os,socketserver,sys,time
role=sys.argv[1]
if role in ('observer','issuer'):
    time.sleep(600);raise SystemExit(0)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        self.send_response(200 if self.path=='/health' else 404);self.end_headers();self.wfile.write(b'ok')
    def do_POST(self):
        self.send_response(403 if role=='broker' and self.path=='/exchange' else 404);self.end_headers()
path='/socket/http.sock'
if os.path.exists(path):os.unlink(path)
socketserver.UnixStreamServer(path,Handler).serve_forever()
"""
# The synthetic app is supplied via fixed -c bytes, not a host source bind.
def probe(path,broker=False):
    for _ in range(40):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(.5);s.connect(str(path));s.sendall(b'POST /exchange HTTP/1.0\r\nHost: fixture\r\nContent-Length: 0\r\n\r\n' if broker else b'GET /health HTTP/1.0\r\nHost: fixture\r\n\r\n');line=s.makefile('rb').readline(256)
            need(line.startswith(b'HTTP/1.0 403' if broker else b'HTTP/1.0 200'));return
        except (FileNotFoundError,ConnectionRefusedError,TimeoutError):time.sleep(.1)
    raise RuntimeError('API_NORMAL_NATIVE_SOCKET_HOLD')

class NativeJournal(Journal):
    def __init__(self,root,image):
        super().__init__(root);self.image=image;self.owned=set();self.prefix='dawn-normal-fixture-'+secrets.token_hex(8)
        (root/'decisions').mkdir(mode=0o700)
        for slot in ('blue','green'):
            for role in B.ROLES:
                path=root/slot/role;path.mkdir(parents=True,mode=0o700)
            self.proofs[slot]=self.create_generation(slot,self.proofs[slot]['revision'][0],0)
        s=self.read();s['ids']={slot:[image,image] for slot in ('blue','green')};self.cas(self.read(),s)
        for role in HTTP:call('start',self.proofs['blue']['roles'][role]['container_id'])
        for role in AC.JOBS:call('start',self.proofs['blue']['roles'][role]['container_id'])
        for role in HTTP:call('start',self.proofs['green']['roles'][role]['container_id'])
        self.refresh_jobs();self.health(self.proofs['blue'])
    def create_generation(self,slot,c,order):
        roles={}
        for role in B.ROLES:
            path=self.root/slot/role;name=self.prefix+'-'+slot+'-'+role+'-'+str(order)
            mem='512m' if role in ('public','broker') else '128m'
            mounts=['--mount','type=bind,src='+str(path)+',dst=/socket']
            if role=='issuer':mounts+=['--mount','type=bind,src='+str(self.root/'decisions')+',dst=/decisions']
            cid=call('create','--pull=never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','32','--memory',mem,'--user',str(os.getuid())+':'+str(os.getgid()),'--label','net.dawn.fixture='+self.prefix,'--label','net.dawn.slot=api-'+slot,'--name',name,*mounts,'--entrypoint','/usr/bin/python3',self.image,'-B','-c',SERVER,role).decode().strip()
            need(re.fullmatch('[a-f0-9]{64}',cid) is not None);self.owned.add(cid)
            row=inspect(cid);need(row['Image']==self.image and row['Config']['Labels']['net.dawn.fixture']==self.prefix and row['State']['Running'] is False)
            roles[role]=dict(manifest=digest(c),config=self.image,container_id=cid)
        return dict(slot=slot,revision=c*64,carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest(c),carrier_config=digest(c),payload_sha256=c*64,roles=roles)
    def refresh_jobs(self):
        self.running={slot:[inspect(self.proofs[slot]['roles'][r]['container_id'])['State']['Running'] for r in AC.JOBS] for slot in ('blue','green')}
        self.assert_no_duplicate()
    def observe_normal_pair(self):
        self.refresh_jobs();return super().observe_normal_pair()
    def jobs(self,a,b):self.refresh_jobs();return super().jobs(a,b)
    def job(self,verb,proof,role):
        cid=proof['roles'][role]['container_id'];need(cid in self.owned and inspect(cid)['Config']['Labels']['net.dawn.fixture']==self.prefix)
        call(verb,cid);self.effects.append((verb,proof['slot'],role));self.refresh_jobs()
    def health(self,proof):
        need(self.selected==proof['slot'])
        for role in HTTP:probe(self.root/proof['slot']/role/'http.sock',role=='broker')
    def cleanup(self):
        for cid in sorted(self.owned):
            try:row=inspect(cid)
            except subprocess.CalledProcessError:
                # A successful exact-ID listing proves absence, not generic
                # inspect error. Never remove by name or broad prune.
                need(call('ps','-a','--no-trunc','-q','--filter','id='+cid)==b'');continue
            need(row['Config']['Labels']['net.dawn.fixture']==self.prefix);call('rm','-f',cid)
    def remove_retained(self,proof):
        for role,v in proof['roles'].items():
            cid=v['container_id'];need(cid in self.owned and inspect(cid)['Config']['Labels']['net.dawn.fixture']==self.prefix)
            if inspect(cid)['State']['Running']:need(role in HTTP);call('stop','-t','1',cid)
            call('rm',cid);need(call('ps','-a','--no-trunc','-q','--filter','id='+cid)==b'');self.retired.add(cid)

class NativeBuilder(Builder):
    def create_stopped(self,slot,release,retained,options):
        self.ops.remove_retained(retained)
        self.ops.proofs[slot]=self.ops.create_generation(slot,release['revision'][0],release['order'][0])
        return {r:v['container_id'] for r,v in self.ops.proofs[slot]['roles'].items()}
    def docker(self,*args):need(args[:5]==('ps','-a','--no-trunc','-q','--filter') and args[5][3:] in self.ops.retired);return call(*args)
    def signed(self,proof,**kw):
        need(self.ops.proofs[proof['slot']]==proof)
        rows={r:inspect(v['container_id']) for r,v in proof['roles'].items()}
        return {},rows,tuple(rows[r]['State']['Running'] for r in AC.JOBS)
    def start_http(self,target,created):
        for role in HTTP:call('start',created[role])
    def verify_normal_stage(self,new,old,layout,target):
        for role in HTTP:probe(self.ops.root/new['slot']/role/'http.sock',role=='broker')
        self.ops.health(old);return True
def native():
    # Held future exact admission. No local/cloud/real host execution.
    need(READY is True and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted')
    with tempfile.TemporaryDirectory(prefix='dawn-normal-fixture-') as td:
        root=Path(td);request=root/'route-handoff.json';state=root/'state.json';image=fetch_image()
        def read(p,cap=262144):
            b=Path(p).read_bytes();need(len(b)<=cap);return b
        def parent(p):need(p==root)
        ops=None
        try:
            with patch.object(B,'API_ROOT',str(root)),patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=read),patch.object(L,'dircheck',side_effect=parent),patch.object(C,'REQUEST',str(request)),patch.object(Q,'READY',True),patch.object(Q.R,'READY',True):
                # Isolated fixture root, real Docker mounts and role effects.
                ops=NativeJournal.__new__(NativeJournal);ops.owned=set();NativeJournal.__init__(ops,root,image)
                def absence(pid):
                    # The normal source namespace walker was separately tested
                    # with real dirfds. Hosted fixture checks exact live PID
                    # and marker absence via container's own read-only test;
                    # no elevated /proc access or raw content.
                    candidates=[cid for cid in ops.owned if call('ps','-a','--no-trunc','-q','--filter','id='+cid) and inspect(cid)['State']['Pid']==pid]
                    need(len(candidates)==1);cid=candidates[0]
                    call('exec',cid,'/usr/bin/python3','-B','-c',"import os; assert not os.path.lexists('/drone-enroll/public/drone0-capability-ready-v1.json') and not os.path.lexists('/drone-vault')")
                    need(inspect(cid)['State']['Pid']==pid);return ('fixture-marker-absent',pid)
                def capacity(profile,role,row):
                    mem=(512 if role in ('public','broker') else 128)*1024*1024
                    return row['HostConfig']['Memory']==mem and row['HostConfig']['ReadonlyRootfs'] is True and row['HostConfig']['NetworkMode']=='none'
                def stage(order,c):
                    initial=ops.observe_normal_pair();layout=N.normal_observation(initial)
                    release=dict(order=[order,1],revision=c*64,version='v'+str(order),api_config=image,broker_config=image)
                    packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(layout),initial_state_sha256=F.sha(initial['state']),target=dict(release=release,profile={}))
                    return Q.stage_and_promote(packet,ops,NativeBuilder(ops,packet['target']),C,capacity)
                with patch.object(A,'namespace_absence',side_effect=absence):
                    s=stage(2,'c');need(s['active']=='green' and s['hold'] is False and not request.exists());ops.health(ops.proofs['green'])
                    ops.fail='before-commit'
                    try:stage(3,'d')
                    except RuntimeError as err:need(str(err)=='injected commit failure')
                    else:raise RuntimeError('Expected injected rollback failure')
                    pending=ops.read();need(pending['hold'] is True and 'route_handoff' in pending and request.exists())
                    q=pending['route_handoff'];result=C.recover(ops,((2,1),(3,1)));ops.finish_request(q)
                    need(result['active']=='green' and result['hold'] is True and not request.exists());ops.health(ops.proofs['green']);ops.refresh_jobs()
                    need(ops.running=={'blue':[False,False],'green':[True,True]})
                    print('NORMAL_NATIVE_FIXTURE actual Docker caps/socket/roles; typed simulated Edge; first upgrade and failed second rollback PASS')
        finally:
            if ops is not None:ops.cleanup()
if __name__=='__main__':native()
