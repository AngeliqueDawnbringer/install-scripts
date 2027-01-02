"""Isolated staging checks without changing the host."""
import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import new
from test_edge_installer import EdgeLauncher  # register public Edge launcher in existing offline suite
from test_edge_shell import EdgeShell
from test_edge_source_bootstrap import EdgeSourceBootstrap  # register exact source-only launcher fixtures
from test_api_source_apply import APIApplyGuard, APIApplyTransaction, APIApplyPackaging  # register exact held source apply fixtures
from test_api_fresh_receive import FreshReceiveAdapter  # exact held standalone read-only target fixture
from test_edge_first_v3_check import Diagnostic as EdgeFirstV3Diagnostic
from test_edge_current_rollback_check import CurrentRollback as EdgeCurrentRollbackDiagnostic
from test_techshift_bootstrap import Console as TechShiftBootstrapCompatibility
from test_drone_resume import PureResume  # registered offline resume guards

class Staging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ['BASE','SITE','LIVE','WEB']:
            old = getattr(new,key)
            self.addCleanup(setattr,new,key,old)
            setattr(new,key,self.root/key)
        self.cfg = """# configuration file /etc/nginx/nginx.conf:
include /etc/nginx/sites-enabled/*;
server { listen 80; listen 443 ssl; listen [::]:80; listen [::]:443 ssl; }
"""
    def config(self):
        return self.cfg + '# configuration file '+str(new.SITE)+':\n'+new.SITE.read_text()
    def test_existing(self):
        with self.assertRaises(RuntimeError):
            new.inspect(self.cfg+'server_name new.dawnbringer.net;')
        new.SITE.write_text('unmanaged')
        with self.assertRaises(RuntimeError): new.inspect(self.cfg)
    def test_public(self):
        with patch.object(new,'config',self.config),patch.object(new,'run') as command:
            new.activate(new.render(True,True),True)
            command.assert_called_once_with('systemctl','reload','nginx')
            site=new.SITE.read_text()
            for item in ['noindex','127.0.0.1:18081','listen [::]:443 ssl','limit_except GET']: self.assertIn(item,site)
            for item in ['auth_basic','publisher','server_name dawnbringer.net;']: self.assertNotIn(item,site)
    def test_default_guard(self):
        self.cfg=self.cfg.replace('listen [::]:443 ssl;','')
        with patch.object(new,'config',self.config),patch.object(new,'run') as run:
            with self.assertRaises(RuntimeError): new.activate(new.render(True,True),True)
            run.assert_not_called()
    def test_rollback(self):
        new.LIVE.mkdir()
        (new.LIVE/'fullchain.pem').touch()
        new.SITE.write_text(new.MARK+'previous')
        def check():
            if 'previous' in new.SITE.read_text(): return self.cfg
            return self.config()
        with patch.dict(os.environ), patch.object(os,'geteuid',return_value=0), patch.object(os,'umask'),patch('builtins.open',return_value=(self.root/'lock').open('w')) as lock,patch.object(new,'checkout'),patch.object(new,'prepare'),patch.object(new,'config',check),patch.object(new,'run'),patch.object(new,'read',side_effect=['default','  --wait  Wait for services']),patch.object(new.socket,'getaddrinfo',return_value=[(0,0,0,0,('192.0.2.1',443))]),patch('builtins.input',return_value='PUBLIC'),patch.object(new.time,'sleep'),patch.object(new,'probe',side_effect=RuntimeError('test')):
            with self.assertRaisesRegex(RuntimeError,'test'): new.main()
            lock.return_value.close()
        self.assertEqual(new.SITE.read_text(),new.MARK+'previous')
class AppRouteInstaller(unittest.TestCase):
    def setUp(self):
        import subprocess
        self.subprocess=subprocess
        self.root=Path(__file__).resolve().parent
        self.source=(self.root/'install-app-route.sh').read_text()
        self.assertTrue(self.source.endswith('main "$@"\n'))
    def unpack(self, text, dest):
        # Exercise only the actual launcher extraction/checksum function
        # with disposable scratch. Do not execute main/root adoption.
        isolated=text.rsplit('main "$@"\n',1)[0]+'unpack "$1"\n'
        # Stream the exact isolated source via stdin; the expanded signed
        # family controller can exceed Linux's single-argv size limit.
        return self.subprocess.run(['/bin/bash','-s','--',str(dest)],input=isolated.encode(),
            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
    def test_web_settled_manager_and_durable_adoption(self):
        import hashlib,json
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);self.assertEqual(self.unpack(self.source,root).returncode,0)
            a={'__name__':'fixture'};exec(compile((root/'adopt-controller.py').read_bytes(),'adopt','exec'),a)
            w={'__name__':'fixture'};exec(compile((root/'candidate/web-update.py').read_bytes(),'web','exec'),w)
            unit='dawn-web-production';dst,state,_,_,_,_=a['APP']['web']
            timer={'Id':unit+'.timer','LoadState':'loaded','ActiveState':'inactive','SubState':'dead','UnitFileState':'disabled','Job':'','Unit':unit+'.service'}
            service={'Id':unit+'.service','LoadState':'loaded','ActiveState':'inactive','SubState':'dead','Type':'oneshot','MainPID':'0','ControlPID':'0','Job':'','ExecStart':'{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -I -u '+dst+' ; }'}
            def manager(t=timer,s=service,extra=''):
                def reply(args,**kw):
                    v=t if unit+'.timer' in args else s
                    return ''.join(k+'='+v[k]+'\n' for k in v)+extra
                return patch.object(a['subprocess'],'check_output',side_effect=reply)
            with manager():self.assertEqual(a['web_settled'](unit),service['ExecStart'])
            with manager(s=dict(service,ActiveState='failed',SubState='failed')):self.assertEqual(a['web_settled'](unit),service['ExecStart'])
            for k,v in (('UnitFileState','enabled'),('Job','99'),('SubState','waiting'),('Unit','foreign.service'),('LoadState','not-found')):
                with manager(t=dict(timer,**{k:v})),self.assertRaises(RuntimeError):a['web_settled'](unit)
            for k,v in (('Type','forking'),('MainPID','123'),('ControlPID','123'),('Job','7'),('SubState','running'),('ActiveState','activating')):
                with manager(s=dict(service,**{k:v})),self.assertRaises(RuntimeError):a['web_settled'](unit)
            with manager(extra='Job=\n'),self.assertRaises(RuntimeError):a['web_settled'](unit)
            with manager(t={k:v for k,v in timer.items() if k!='Job'}),self.assertRaises(RuntimeError):a['web_settled'](unit)
            # Exact transaction code; synthetic storage and app fences only.
            sha=lambda b:hashlib.sha256(b).hexdigest()
            old,new=b'incumbent',b'candidate'
            approved_web=a['APP']['web']
            a['APP']['web']=(dst,state,unit,'web-update.py',sha(new),(sha(old),))
            intent=str(Path(state).parent/'web-controller-source-intent.json')
            complete=str(Path(state).parent/'web-controller-source-committed.json')
            class Local:
                def __init__(self):self.data={dst:old,state:b'{"active":"blue"}',a['EDGE_MANIFEST']:b'edge'}
                def read(self,p):return self.data[str(p)]
                def exists(self,p):return str(p) in self.data
                def backup(self,p,b):
                    self.data.setdefault(str(p),b)
                    if self.data[str(p)]!=b:raise RuntimeError('backup mismatch')
                def replace(self,p,x,y):
                    if self.read(p)!=x:raise RuntimeError('CAS mismatch')
                    self.data[str(p)]=y
                def remove_exact(self,p,b):
                    if self.read(p)!=b:raise RuntimeError('remove mismatch')
                    del self.data[str(p)]
                    if fault=='unlink-fsync':raise RuntimeError('post-unlink fsync failed')
            for fault in ('none','status','unknown','release','guard','unlink-fsync'):
                l=Local();calls=[]
                def tick(action):
                    calls.append(action)
                    if len(calls)==2 and fault in ('status','unknown'):
                        if fault=='unknown':l.data[dst]=b'foreign'
                        raise RuntimeError('status failure')
                def release():
                    if fault=='release':raise RuntimeError('release failure')
                def guard():
                    if fault=='guard':raise RuntimeError('guard failure')
                m={'route_acquire':lambda **kw:None,'route_fence':lambda:None,'route_release_locks':release,'tick':tick,'source_adoption_guard':guard}
                with patch.dict(a,{'edge_source':lambda *x:None,'paused':lambda *x:None,'WEB_EDGE_ABI1':('1'*64,sha(b'edge'))}):
                    if fault=='none':
                        self.assertIn('timer remains paused',a['migrate_web'](new,l,m));self.assertFalse(l.exists(intent));self.assertTrue(l.exists(complete))
                    else:
                        with self.assertRaises(RuntimeError):a['migrate_web'](new,l,m)
                        self.assertTrue(l.exists(intent) or not l.exists(complete))
                        if fault=='status':self.assertEqual(l.read(dst),old)
                        if fault=='unknown':self.assertEqual(l.read(dst),b'foreign')
                self.assertEqual(l.read(state),b'{"active":"blue"}')
            self.assertEqual(w['WEB_SOURCE_ADOPTION_PREDECESSORS'],approved_web[-1])
            self.assertEqual(w['WEB_SOURCE_ADOPTION_EDGE_MANIFEST'],a['WEB_EDGE_ABI1'][1])
            # Execute the runtime guard itself against exact canonical receipt
            # bytes; the manager/source filesystem remains synthetic here.
            with tempfile.TemporaryDirectory() as work:
                dr=Path(work);marker=dr/w['WEB_SOURCE_INTENT'];receipt=dr/w['WEB_SOURCE_COMMITTED']
                record=dict(schema='web-controller-source-committed-v1',old_sha256=w['WEB_SOURCE_ADOPTION_PREDECESSORS'][0],new_sha256=sha(b'controller'),initial_state_sha256='2'*64,edge_source_manifest_sha256=w['WEB_SOURCE_ADOPTION_EDGE_MANIFEST'])
                def read(p,mode):
                    if p==receipt:return p.read_bytes()
                    if str(p)==dst:return b'controller'
                    raise RuntimeError('unexpected source guard path')
                with patch.dict(w,{'D':dr,'route_fence':lambda:None,'source_adoption_read':read}):
                    def write(v):receipt.write_bytes(w['route_canonical'](v))
                    write(record);w['source_adoption_guard']()
                    write(dict(record,old_sha256=record['new_sha256']));w['source_adoption_guard']()
                    for bad in (dict(record,old_sha256='4'*64),dict(record,edge_source_manifest_sha256='3'*64),dict(record,new_sha256='5'*64)):
                        write(bad)
                        with self.assertRaises(RuntimeError):w['source_adoption_guard']()
                    write(record);marker.write_bytes(b'pending')
                    with self.assertRaises(RuntimeError):w['source_adoption_guard']()

    def test_exact_package_and_single_role_admission(self):
        import hashlib
        subprocess=self.subprocess
        subprocess.run(['/bin/bash','-n',str(self.root/'install-app-route.sh')],check=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=self.unpack(self.source,root)
            self.assertEqual(result.returncode,0,result.stderr)
            expected={'adopt-controller.py':'fc8890ed99e39325e78b4729b874605bfeacb9131114e1725e0844d833740d70',
                'candidate/web-update.py':'fccc40a9f98c6d4c7aacfec7debda2159634f6839a93ad772f7ce37b35d22666',
                'candidate/roll.py':'a525fc5324450b9c6d6a6d66d92e7320f1db2125f6dc77a995092083dd9a1bf6'}
            self.assertEqual({str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()},set(expected))
            for n,h in expected.items():self.assertEqual(hashlib.sha256((root/n).read_bytes()).hexdigest(),h)
            self.assertIn("EDGE_MANIFEST_SHA='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'",(root/'adopt-controller.py').read_text())
            self.assertIn("EDGE_SHA='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'",(root/'adopt-controller.py').read_text())
        outer=self.source.split('main() {',1)[1]
        self.assertIn('web|jeanie|tino)',outer)
        self.assertIn('/usr/bin/python3 -I -B "$work/adopt-controller.py" "$role"',outer)
        for token in ('systemctl','nginx','docker','curl','wget','apt-get','sudo rm','route-commit'):
            self.assertNotIn(token,outer)
    def test_hardened_web_predecessor_and_signed_selector_preserved(self):
        import ast,sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertEqual(self.unpack(self.source,root).returncode,0)
            raw=(root/'adopt-controller.py').read_bytes();ns={'__name__':'fixture'};exec(compile(raw,'adopt','exec'),ns)
            self.assertIn('a29ce037af0744e072e2386a925f5658497ac9fecc0840677504c70cdb0d5f9c',ns['APP']['web'][-1])
            self.assertNotIn('a29ce037af0744e072e2386a925f5658497ac9fecc0840677504c70cdb0d5f9c',ns['APP']['jeanie'][-1])
            self.assertIn('ba4bf22980b239a8347e4957d3e4862b7d26652a0ff4bb3e4a6f1bb44147d3c1',ns['APP']['web'][-1])
            self.assertNotIn('ba4bf22980b239a8347e4957d3e4862b7d26652a0ff4bb3e4a6f1bb44147d3c1',ns['APP']['jeanie'][-1])
            code=(root/'candidate/web-update.py').read_bytes();w={'__name__':'fixture'};exec(compile(code,'web','exec'),w)
            self.assertEqual(w['WEB_MEMORY_CEILINGS'],{'website':536870912,'cache':134217728})
            self.assertNotIn('publisher',w['WEB_MEMORY_CEILINGS'])
            self.assertNotIn('db-web',w['WEB_MEMORY_CEILINGS'])
            hp={'schema':1,'profile':'updater-systemd-v1'}
            self.assertFalse(w['hardening_profile']({}));self.assertTrue(w['hardening_profile']({'hardening':hp}))
            for bad in ({'schema':True,'profile':'updater-systemd-v1'},{'schema':1,'profile':'foreign'},{'schema':1,'profile':'updater-systemd-v1','extra':True},None):
                with self.assertRaises(RuntimeError):w['hardening_profile']({'hardening':bad})
            self.assertEqual(len(w['HARDENING_FIELDS']),8)
            self.assertTrue(all(v=='yes' for v in w['HARDENING_FIELDS'].values()))
            # Adoption status and rollback must never invoke hardening writes.
            tick=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef) and n.name=='tick')
            calls=[n for n in ast.walk(tick) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='ensure_hardening']
            self.assertEqual(len(calls),2)
            state={'active':'blue','versions':{'blue':'a'*40},'order':[1,1]}
            actions=[]
            fakepath=type('P',(),{'is_file':lambda self:True})()
            with patch.dict(w,{'STATE':fakepath,'trusted':lambda p: b'{}','route_json':lambda b:state,'guard':lambda:None,'route_unchanged':lambda s:actions.append('status'),'ensure_hardening':lambda *a:actions.append('hardening'),'route_promote':lambda *a,**k:actions.append('rollback')}):
                w['tick']('status');self.assertEqual(actions,['status'])
                state['previous']='green';w['tick']('rollback');self.assertEqual(actions,['status','rollback'])
            # Existing same-order active update applies only the exact signed profile after role readback.
            v={'run':1,'attempt':1,'sha':'a'*40,'hardening':hp};actions.clear()
            with tempfile.TemporaryDirectory() as work, patch.dict(w,{'STATE':fakepath,'D':Path(work),'trusted':lambda p:b'{}','route_json':lambda b:state,'guard':lambda:None,'healthy':lambda slot:None,'verify_live_build':lambda s:None,'route_unchanged':lambda s:actions.append('status'),'release':lambda:v,'route_version':lambda v:None,'route_signed':lambda s,slot,expected:actions.append('signed'),'ensure_hardening':lambda *a:actions.append('hardening')}):
                w['tick']('update');self.assertEqual(actions,['status','signed','hardening'])
                (Path(work)/'last-poll').unlink();actions.clear();v.pop('hardening');w['tick']('update');self.assertEqual(actions,['status'])
                (Path(work)/'last-poll').unlink();actions.clear();v['hardening']=hp;v['sha']='b'*40;w['tick']('update');self.assertEqual(actions,['status'])
    def test_cache_transport_and_exact_web_recovery_pair(self):
        import copy,hashlib
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertEqual(self.unpack(self.source,root).returncode,0)
            a={'__name__':'fixture'};exec(compile((root/'adopt-controller.py').read_bytes(),'adopt','exec'),a)
            w={'__name__':'fixture'};exec(compile((root/'candidate/web-update.py').read_bytes(),'web','exec'),w)
            prior='7ea4741bcf1656675c2df508c10057813b3b43b58373e103a5c7ecba6ab22ed0'
            self.assertIn(prior,a['APP']['web'][-1]);self.assertNotIn(prior,a['APP']['jeanie'][-1])
            self.assertEqual(a['APP']['jeanie'][4],'a525fc5324450b9c6d6a6d66d92e7320f1db2125f6dc77a995092083dd9a1bf6')
            self.assertEqual(a['APP']['jeanie'][4],a['APP']['tino'][4])
            self.assertIn('85156fe7f49e15b1ed59013051fe6c4b253ffc7095019c356fa410bd35a9a1ec',a['APP']['jeanie'][-1]);self.assertIn('85156fe7f49e15b1ed59013051fe6c4b253ffc7095019c356fa410bd35a9a1ec',a['APP']['tino'][-1]);self.assertNotIn('85156fe7f49e15b1ed59013051fe6c4b253ffc7095019c356fa410bd35a9a1ec',a['APP']['web'][-1])
            fake=type('Local',(),{'read':lambda self,p:p})()
            new=a['WEB_EDGE_RECOVERY'];old=(a['EDGE_SHA'],a['EDGE_MANIFEST_SHA']);gate=a['WEB_EDGE_RECOVERY_GATE'];producer=a['WEB_EDGE_RECOVERY_PRODUCER'];diagnostics=a['WEB_EDGE_RECOVERY_DIAGNOSTICS'];package_pin=a['WEB_EDGE_RECOVERY_PACKAGE_PIN'];mount_order=a['WEB_EDGE_RECOVERY_MOUNT_ORDER'];invocation=a['WEB_EDGE_RECOVERY_INVOCATION']
            self.assertEqual(a['WEB_EDGE_ABI1'],('b878516a822362c2980023dcc8cd4f66724bb2698bd9edef862b3f113fab6075', 'b084aa17ad40d4c2c8e86a10addec4d5765efe2cd7c9987ab88fa2c77e88951f'))
            import json
            members={n:('a'*64) for n in a['WEB_EDGE_ABI1_MEMBERS']}
            sample=json.dumps(dict(schema='edge-installed-updater-v1',archive_sha256=a['WEB_EDGE_ABI1_ARCHIVE'],source_carrier=a['WEB_EDGE_ABI1_CARRIER'],files=members)).encode()
            class Source:
                def read(self,p):return sample if p==a['EDGE_MANIFEST'] else p.encode()
            def digest(b):
                if b==sample:return a['WEB_EDGE_ABI1'][1]
                if b==a['EDGE'].encode():return a['WEB_EDGE_ABI1'][0]
                return 'a'*64
            members['update.py']=a['WEB_EDGE_ABI1'][0]
            sample=json.dumps(dict(schema='edge-installed-updater-v1',archive_sha256=a['WEB_EDGE_ABI1_ARCHIVE'],source_carrier=a['WEB_EDGE_ABI1_CARRIER'],files=members)).encode()
            with patch.dict(a,{'sha':digest}):
                a['edge_source'](Source(),'web')
                for app in ('jeanie','tino','api'):
                    with self.assertRaises(RuntimeError):a['edge_source'](Source(),app)
                with patch.dict(a,{'sha':lambda b:'b'*64 if b==b'/opt/dawn-edge-production/route_core_v3.py' else digest(b)}):
                    with self.assertRaises(RuntimeError):a['edge_source'](Source(),'web')
                with patch.dict(a,{'sha':lambda b:'b'*64 if b==sample else digest(b)}):
                    with self.assertRaises(RuntimeError):a['edge_source'](Source(),'web')
            self.assertEqual(invocation,('47c4b2b92141d8109463f41931ed38e83813d864765f025173bd949a35c29b0f', '91345ef1cd226bc0d71c5672a722df1123486fa4efa033a76bfb512c692d42fa'))
            self.assertEqual(mount_order,('5beed66d3b0603bd5a7bba484bcb618110e441dbc48e851930931ef4b4f82558', '024eb869e5f98bfa0c166c9366af6547e99afcc47915d6e04fc7df328e895bc6'))
            self.assertEqual(package_pin,('b3b3bcda2e68ef466e7b484de1ae615d92ef20c65e4da5019918086e2301edbf', '8afddad8f8b8277facfd0c1766bb382a94eaf76846a8b0987fdaec08ca3f7d87'))
            self.assertEqual(diagnostics,('660432b6f91d89dec49b4dfcf37f401f7dd779094535655b903399a4cd15bb82', '1cdbff60e1420a3a8d651bf21823fbb6fd8d8502c856dd1ddd2655819856a814'))
            self.assertEqual(producer,('316ed15cfec0d1d9c65bd8b906cae37854c415fb82b204cb95e44c4be3b56e0b','c2c48c28cbccab3456dfd555d90fd5eadcd1680ea3ec2f3cccbc8555638def28'))
            self.assertEqual(gate,('a78492240d672cf78f0a156efc66e7ce812bba9848166a7b23ba788e44190e36','7ef0b2f935b04f9924145a7cc050010b743bd3767bb602abe05e96bc4cc420b9'))
            for hashes,app,allowed in ((new,'web',True),(new,'jeanie',False),(new,'tino',False),(old,'web',True),(old,'jeanie',True),((new[0],old[1]),'web',False),((old[0],new[1]),'web',False),(gate,'web',True),(gate,'jeanie',False),(gate,'tino',False),((gate[0],new[1]),'web',False),((new[0],gate[1]),'web',False),((gate[0],old[1]),'web',False),((old[0],gate[1]),'web',False),(('0'*64,'1'*64),'web',False),(producer,'web',True),(producer,'jeanie',False),(producer,'tino',False),((producer[0],gate[1]),'web',False),((gate[0],producer[1]),'web',False),((producer[0],new[1]),'web',False),((new[0],producer[1]),'web',False),((producer[0],old[1]),'web',False),((old[0],producer[1]),'web',False),(diagnostics,'web',True),(diagnostics,'jeanie',False),(diagnostics,'tino',False),*((pair,'web',False) for prior_pair in (old,new,gate,producer) for pair in ((diagnostics[0],prior_pair[1]),(prior_pair[0],diagnostics[1]))),(package_pin,'web',True),(package_pin,'jeanie',False),(package_pin,'tino',False),*((pair,'web',False) for prior_pair in (old,new,gate,producer,diagnostics) for pair in ((package_pin[0],prior_pair[1]),(prior_pair[0],package_pin[1]))),(mount_order,'web',True),(mount_order,'jeanie',False),(mount_order,'tino',False),*((pair,'web',False) for prior_pair in (old,new,gate,producer,diagnostics,package_pin) for pair in ((mount_order[0],prior_pair[1]),(prior_pair[0],mount_order[1]))),(invocation,'web',True),(invocation,'jeanie',False),(invocation,'tino',False),*((pair,'web',False) for prior_pair in (old,new,gate,producer,diagnostics,package_pin,mount_order) for pair in ((invocation[0],prior_pair[1]),(prior_pair[0],invocation[1])))):
                with patch.dict(a,{'sha':lambda x:hashes[0] if x==a['EDGE'] else hashes[1]}):
                    if allowed:a['edge_source'](fake,app)
                    else:
                        with self.assertRaises(RuntimeError):a['edge_source'](fake,app)
            config=b'error_page 502 /_gateway.html;\nlocation = /_gateway.html {\n}\nlocation / {\n}\nlocation ~ ^/(blog/ {\n}\n'
            revision='a'*40;digest='sha256:'+'b'*64;image_id='sha256:'+'c'*64
            ref=w['ROOT']+'-cache@'+digest
            image={'Id':image_id,'RepoDigests':[ref],'Config':{'Labels':{'org.opencontainers.image.revision':revision,'org.opencontainers.image.source':'https://github.com/AngeliqueDawnbringer/dawnbringer.net','net.dawn.role':'cache','net.dawn.cache-config':'web-cache-config-v1'}}}
            manifest=(hashlib.sha256(config).hexdigest()+'  /srv/dawn/cache.conf\n').encode()
            v={'cache':digest,'sha':revision};settings=(False,{},b'legacy','old')
            def check(row,parts,again=None,retained=None):
                rows=iter([row,again if again is not None else row]);raw=iter(parts)
                with patch.dict(w,{'docker':lambda *x,**k:None,'route_image':lambda x:next(rows),'cache_config_member':lambda *x:next(raw),'owned':lambda *x:retained}):
                    return w['signed_cache'](v,settings)
            self.assertEqual(check(image,[config,manifest]),(False,{},config,image_id))
            for bad in ([config,b'wrong'],[b'other',manifest]):
                with self.assertRaises(RuntimeError):check(image,bad)
            row=copy.deepcopy(image);row['Config']['Labels']['net.dawn.cache-config']=None
            with self.assertRaises(RuntimeError):check(row,[])
            row=copy.deepcopy(image);row['Id']='sha256:'+'d'*64
            with self.assertRaises(RuntimeError):check(image,[config,manifest],row)
            row=copy.deepcopy(image);del row['Config']['Labels']['net.dawn.cache-config']
            self.assertEqual(check(row,[]),(False,{},b'legacy',image_id))
            retained={'Image':image_id,'Config':{'Labels':{w['marker']:'blue'}}}
            with self.assertRaises(RuntimeError):check(row,[],image,retained)
            rendered=w['slot_config'](config,'blue',revision)
            self.assertEqual(rendered.count(b'add_header X-Dawn-Build'),3)
            self.assertEqual(rendered.count(b'fastcgi_hide_header X-Dawn-Build'),2)
    def test_old_or_corrupt_pin_fails_before_invocation(self):
        with tempfile.TemporaryDirectory() as d:
            old_pin='cfbdc96a5d35acfe78419bc43120fc5e646cece9cb8ec7503f11a39d2f259448'
            bad=self.source.replace('fc8890ed99e39325e78b4729b874605bfeacb9131114e1725e0844d833740d70',old_pin)
            self.assertNotEqual(bad,self.source)
            self.assertNotEqual(self.unpack(bad,Path(d)).returncode,0)
        # Replacing embedded bytes while retaining pinned hash must also fail.
        with tempfile.TemporaryDirectory() as d:
            bad=self.source.replace("<<'ADOPT_CONTROLLER'\n","<<'ADOPT_CONTROLLER'\nAAAA",1)
            self.assertNotEqual(self.unpack(bad,Path(d)).returncode,0)
    def test_family_hardening_fixed_profile_and_inert_actions(self):
        import sys,ast
        hp={'schema':1,'profile':'updater-systemd-v1'}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertEqual(self.unpack(self.source,root).returncode,0)
            ns={'__name__':'fixture'};exec(compile((root/'adopt-controller.py').read_bytes(),'adopt','exec'),ns)
            for role in ('jeanie','tino'):
                self.assertIn('49b9956265e46f552800ba1317670b5290f03908c7aba8a6ce2e4ded1442bcfe',ns['APP'][role][-1])
                b=(root/'candidate/roll.py').read_bytes();w={'__name__':'fixture'}
                with patch.object(sys,'argv',['roll.py',role]):exec(compile(b,'roll','exec'),w)
                self.assertFalse(w['hardening_profile']({}));self.assertTrue(w['hardening_profile']({'hardening':hp}));self.assertEqual(len(w['HARDENING_FIELDS']),8);self.assertTrue(all(v=='yes' for v in w['HARDENING_FIELDS'].values()))
                for bad in ({'schema':True,'profile':'updater-systemd-v1'},{'schema':1,'profile':'foreign'},dict(hp,unit='ssh.service'),None):
                    with self.assertRaises(RuntimeError):w['hardening_profile']({'hardening':bad})
                with patch.dict(w,{'run':lambda *a: self.fail('unexpected host operation')}):
                    w['ensure_hardening']({},'dawn-production@'+role+'.service')
                    with self.assertRaises(RuntimeError):w['ensure_hardening']({'hardening':hp},'ssh.service')
                tick=next(x for x in ast.parse(b).body if isinstance(x,ast.FunctionDef) and x.name=='family_tick');self.assertEqual(sum(isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=='ensure_hardening' for x in ast.walk(tick)),2)
    def test_family_legacy_unit_readback_and_pending(self):
        import json,subprocess,sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertEqual(self.unpack(self.source,root).returncode,0)
            a={'__name__':'fixture'};exec(compile((root/'adopt-controller.py').read_bytes(),'adopt','exec'),a)
            w={'__name__':'fixture'}
            with patch.object(sys,'argv',['roll.py','jeanie']):exec(compile((root/'candidate/roll.py').read_bytes(),'roll','exec'),w)
            def absent(app,ext):
                return {'Id':'dawn-family-update@'+app+ext,'LoadState':'not-found','ActiveState':'inactive','SubState':'dead','FragmentPath':'','Job':'','UnitFileState':'','DropInPaths':'','SourcePath':'','Transient':'no'}
            def response(row,rc=0,stderr=b''):
                return subprocess.CompletedProcess([],rc,(''.join(f'{k}={v}\n' for k,v in row.items())).encode(),stderr)
            for module in (a,w):
                for app in ('jeanie','tino'):
                    for ext in ('.timer','.service'):
                        row=absent(app,ext)
                        with patch.object(subprocess,'run',return_value=response(row)) as call:
                            self.assertTrue(module['legacy_unit_quiet'](app,ext,ext=='.timer'))
                            self.assertEqual(call.call_args.args[0][-1],row['Id'])
                        loaded={**row,'LoadState':'loaded','ActiveState':'failed','SubState':'failed','FragmentPath':'/etc/systemd/system/dawn-family-update@'+ext,'UnitFileState':'disabled'}
                        with patch.object(subprocess,'run',return_value=response(loaded)):
                            self.assertTrue(module['legacy_unit_quiet'](app,ext,ext=='.timer'))
                        with patch.object(subprocess,'run',return_value=response({**loaded,'UnitFileState':'enabled'})):
                            self.assertEqual(module['legacy_unit_quiet'](app,ext,ext=='.timer'),ext=='.service')
                        for key,val in {'Id':'foreign.service','LoadState':'masked','ActiveState':'failed','SubState':'failed','FragmentPath':'/foreign','Job':'1','UnitFileState':'enabled','DropInPaths':'/foreign','SourcePath':'/foreign','Transient':'yes'}.items():
                            with patch.object(subprocess,'run',return_value=response({**row,key:val})):
                                self.assertFalse(module['legacy_unit_quiet'](app,ext))
                        for key in row:
                            with patch.object(subprocess,'run',return_value=response({k:v for k,v in row.items() if k!=key})):
                                self.assertFalse(module['legacy_unit_quiet'](app,ext))
                        for bad in (response(row,rc=1),response(row,stderr=b'error'),subprocess.CompletedProcess([],0,response(row).stdout+b'Job=\n',b'')):
                            with patch.object(subprocess,'run',return_value=bad):self.assertFalse(module['legacy_unit_quiet'](app,ext))
                with patch.object(subprocess,'run',side_effect=subprocess.TimeoutExpired([],10)):
                    self.assertFalse(module['legacy_unit_quiet']('jeanie','.service'))
                with patch.object(subprocess,'run') as call:
                    self.assertFalse(module['legacy_unit_quiet']('api','.service'));call.assert_not_called()
            state=root/'state.json';state.write_text(json.dumps({'active':'green','versions':{'green':'v'},'previous':None,'pending':'blue','route_handoff':{}}));before=state.read_bytes()
            with patch.dict(w,{'STATE':state,'trusted':lambda p:p.read_bytes(),'route_recover':lambda s:'recovered'}),patch.object(subprocess,'run') as call:
                self.assertEqual(w['family_tick']('update'),'recovered');call.assert_not_called()
            self.assertEqual(state.read_bytes(),before)
    def test_family_legacy_native_absence_readback(self):
        # Only the existing public-repository, standard hosted disposable VM,
        # exact owner draft source PR. No new runner or workflow. This test
        # never starts, creates, stops, disables or removes a unit.
        import json,subprocess,sys
        branch='review/family-legacy-unit-notfound-dec31'
        if os.environ.get('GITHUB_HEAD_REF')!=branch:
            self.skipTest('Native family absence proof not admitted for this branch')
        self.assertEqual(os.environ.get('GITHUB_ACTIONS'),'true')
        self.assertEqual(os.environ.get('GITHUB_REPOSITORY'),'AngeliqueDawnbringer/install-scripts')
        self.assertEqual(os.environ.get('GITHUB_EVENT_NAME'),'pull_request')
        self.assertEqual(os.environ.get('GITHUB_ACTOR'),'AngeliqueDawnbringer')
        self.assertEqual(os.environ.get('GITHUB_BASE_REF'),'main')
        self.assertEqual(os.environ.get('RUNNER_ENVIRONMENT'),'github-hosted')
        self.assertEqual(os.environ.get('RUNNER_OS'),'Linux')
        event=Path(os.environ['GITHUB_EVENT_PATH']);self.assertLessEqual(event.stat().st_size,2*1024*1024)
        pr=json.loads(event.read_bytes())['pull_request']
        self.assertIs(pr['draft'],True)
        self.assertEqual(pr['user']['login'],'AngeliqueDawnbringer')
        self.assertEqual(pr['head']['ref'],branch)
        self.assertEqual(pr['base']['ref'],'main')
        for side in ('base','head'):self.assertEqual(pr[side]['repo']['full_name'],'AngeliqueDawnbringer/install-scripts')
        # Shallow ordinary PR checkout still carries exact ordered parent
        # identities in the raw synthetic commit; no extra fetch or credential.
        import re
        rev=os.environ['GITHUB_SHA'];self.assertRegex(rev,r'^(?!0+$)[0-9a-f]{64}$')
        git_env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_NO_REPLACE_OBJECTS':'1'}
        def git(*args):
            return subprocess.check_output(['/usr/bin/git','--no-replace-objects','-C',str(self.root),*args],env=git_env,stderr=subprocess.DEVNULL,timeout=10)
        self.assertEqual(git('rev-parse','HEAD').decode().strip(),rev)
        header=git('cat-file','-p',rev).split(b'\n\n',1)[0].splitlines()
        self.assertEqual([x[7:].decode('ascii') for x in header if x.startswith(b'parent ')],[pr['base']['sha'],pr['head']['sha']])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertEqual(self.unpack(self.source,root).returncode,0)
            a={'__name__':'fixture'};exec(compile((root/'adopt-controller.py').read_bytes(),'adopt','exec'),a)
            w={'__name__':'fixture'}
            with patch.object(sys,'argv',['roll.py','jeanie']):exec(compile((root/'candidate/roll.py').read_bytes(),'roll','exec'),w)
            actual=subprocess.run
            results=[]
            def read(args,**kw):
                self.assertEqual(args[:4],['/usr/bin/systemctl','show','--all','--no-pager'])
                self.assertIn(args[-1],['dawn-family-update@'+role+ext for role in ('jeanie','tino') for ext in ('.timer','.service')])
                got=actual(args,**kw)
                # The exact no-job/no-fragment/not-found case, not merely
                # any previously permitted loaded quiet unit, must be real.
                self.assertEqual(got.returncode,0)
                self.assertIn(b'LoadState=not-found',got.stdout.splitlines())
                results.append(args[-1])
                return got
            for module in (a,w):
                with patch.object(subprocess,'run',side_effect=read):
                    for role in ('jeanie','tino'):
                        for ext in ('.timer','.service'):
                            self.assertTrue(module['legacy_unit_quiet'](role,ext,ext=='.timer'))
            self.assertEqual(len(results),8)
            print('PASS native hosted systemd exact family absence: 4 units, 2 embedded readers',flush=True)
class EdgeSourceDiagnostic(unittest.TestCase):
    def source(self):
        src=(Path(__file__).with_name('edge-source-check.sh')).read_text()
        code=src.split("<<'PYTHON'\n",1)[1].rsplit('\nPYTHON',1)[0]
        ns={'__name__':'fixture'};exec(compile(code,'edge-source-check.sh','exec'),ns)
        return src,code,ns
    def test_exact_pins_and_fixed_read_only_entrypoint(self):
        import ast,subprocess
        src,code,ns=self.source()
        subprocess.run(['/bin/bash','-n',str(Path(__file__).with_name('edge-source-check.sh'))],check=True)
        self.assertIn('EUID != 0 || $# != 0',src)
        self.assertEqual(ns['OLD_MANIFEST_SHA'],'cf09686705bddf2316a397758fe85954584ebf0e98f29564a0cc0d8001e05fac')
        self.assertEqual(ns['NEW_ARCHIVE'],'62da12ac57dc33e617105297b53f46058fe8e097b52b729964728072584ce325')
        self.assertEqual(ns['NEW'],'sha256:9fb47fb00de1c9a27eb5bd365001f15929832be4e259cca36b06351ed5fe1ed5')
        forbidden={'write','write_bytes','write_text','mkdir','unlink','replace','rename','save','mode_write','migrate_v8','verify_release','pull','tick'}
        self.assertFalse(any(isinstance(n,ast.Attribute) and n.attr in forbidden for n in ast.walk(ast.parse(code))))
        calls=[n for n in ast.walk(ast.parse(code)) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='read_carrier']
        self.assertEqual(len(calls),3)
        self.assertTrue(all(any(k.arg=='pull' and isinstance(k.value,ast.Constant) and k.value.value is False for k in n.keywords) for n in calls))
    def test_fixed_phase_and_no_raw_private_output(self):
        import contextlib,io
        _,_,ns=self.source();out,err=io.StringIO(),io.StringIO()
        def fail():
            ns['PHASE']='PRIOR_SOURCE_RECEIPTS';print('private fixture output');raise RuntimeError('private fixture error')
        with patch.dict(ns,{'main':fail}),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):self.assertEqual(ns['entry'](),1)
        self.assertEqual(out.getvalue(),'HOLD PRIOR_SOURCE_RECEIPTS; no raw private diagnostics\n');self.assertEqual(err.getvalue(),'')
        out=io.StringIO()
        with patch.dict(ns,{'main':lambda:None}),contextlib.redirect_stdout(out):self.assertEqual(ns['entry'](),0)
        self.assertEqual(out.getvalue(),'PASS READ_ONLY_MIGRATION_PREFLIGHT; no source or runtime change\n')
class TechShiftRouteDiagnostic(unittest.TestCase):
    def source(self):
        src=(Path(__file__).with_name('techshift-route-check.sh')).read_text()
        code=src.split("<<'PYTHON'\n",1)[1].rsplit('\nPYTHON',1)[0]
        ns={'__name__':'fixture'};exec(compile(code,'techshift-route-check.sh','exec'),ns)
        return src,ns
    def test_fixed_source_and_stable_request(self):
        import json,subprocess
        src,ns=self.source()
        subprocess.run(['/bin/bash','-n',str(Path(__file__).with_name('techshift-route-check.sh'))],check=True)
        self.assertIn('/usr/bin/python3 -IB',src)
        self.assertEqual(ns['UPDATE_SHA'],'2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505')
        self.assertEqual(ns['MANIFEST_SHA'],'a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632')
        q=dict(schema='dawn-edge-route-request-v1',app='techshift',nonce='fixture',old={'slot':'green'},new={'slot':'green'},rollback=False)
        ns['stable'](json.dumps(q).encode())
        for bad in [dict(q,rollback=True),dict(q,app='web'),dict(q,new={'slot':'blue'})]:
            with self.assertRaises(ValueError):ns['stable'](json.dumps(bad).encode())
        with self.assertRaises(ValueError):ns['stable'](b'{"app":"web","app":"techshift"}')
    def test_safe_traceback_only(self):
        _,ns=self.source()
        try:
            exec(compile("def sentinel(): raise ValueError('PRIVATE_FIXTURE')\nsentinel()",str(ns['BASE']/'update.py'),'exec'),{})
        except ValueError as e:
            out=ns['frames'](e)
        self.assertEqual(out,['update.py:<module>:2','update.py:sentinel:1'])
        self.assertNotIn('PRIVATE_FIXTURE',str(out))

class TechShiftAdoptionDiagnostic(unittest.TestCase):
    def source(self):
        src=(Path(__file__).with_name('techshift-upgrade-check.sh')).read_text()
        code=src.split("<<'PYTHON'\n",1)[1].rsplit('\nPYTHON',1)[0]
        ns={'__name__':'fixture'};exec(compile(code,'techshift-upgrade-check.sh','exec'),ns)
        return src,ns
    def test_exact_shell_and_no_adoption_write(self):
        import ast,subprocess
        src,ns=self.source()
        subprocess.run(['/bin/bash','-n',str(Path(__file__).with_name('techshift-upgrade-check.sh'))],check=True)
        self.assertEqual(ns['SHELL_SHA'],'38d42dfc70380a72c3bf0b1067d54980a47f5d0a3377fc582191cf8c8ad8e2cb')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'ts.sh';p.write_bytes((Path(__file__).with_name('install-techshift-web.sh')).read_bytes())
            with patch.object(ns['Path'],'cwd',return_value=Path(td)):
                # The historical #83 diagnostic must not execute a different installer.
                with self.assertRaises(ValueError):ns['local_shell']()
                fixture=(f"NEW={ns['SITE_SHA']!r}\nEDGE_UPDATER={ns['EDGE_SHA']!r}\n").encode()
                shell=b"#!/bin/bash\npython3 - <<'PYUPGRADE'\n"+fixture+b"PYUPGRADE\n"
                p.write_bytes(shell)
                with patch.dict(ns,{'SHELL_SHA':ns['sha'](shell)}):
                    b=ns['local_shell']();m=ns['module']('fixture_adopter',b,ns['SOURCE'])
                    self.assertEqual(m.NEW,ns['SITE_SHA']);self.assertEqual(m.EDGE_UPDATER,ns['EDGE_SHA'])
                    p.write_bytes(shell+b'\n')
                    with self.assertRaises(ValueError):ns['local_shell']()
        tree=ast.parse(src.split("<<'PYTHON'\n",1)[1].rsplit('\nPYTHON',1)[0])
        self.assertFalse(any(isinstance(n,ast.Attribute) and n.attr in {'upgrade','replace_code','atomic','validate_runtime','unchanged','write_bytes','write_text','mkdir','unlink','rename','replace'} for n in ast.walk(tree)))
    def test_native_child_and_receipt(self):
        import json,types
        _,ns=self.source();raw=b'fixture';request={'nonce':'a'*64,'old':{'slot':'green','revision':'b'*64}}
        mod=types.SimpleNamespace(route_json=json.loads,RECEIPT_SCHEMA='dawn-edge-route-receipt-v1')
        q=dict(schema=mod.RECEIPT_SCHEMA,app='techshift',nonce=request['nonce'],phase='stable',slot='green',revision='b'*64,request_sha256=ns['sha'](raw),generation_sha256='c'*64)
        result=types.SimpleNamespace(returncode=0,stdout=json.dumps(q).encode(),stderr=b'')
        self.assertEqual(ns['receipt'](mod,result,request,raw),q)
        for bad in [dict(q,slot='blue'),dict(q,phase='prepared'),dict(q,request_sha256='d'*64)]:
            result.stdout=json.dumps(bad).encode()
            with self.assertRaises(ValueError):ns['receipt'](mod,result,request,raw)
        with patch.object(ns['subprocess'],'run',return_value=result) as run:
            ns['route_child'](9)
            argv=run.call_args.args[0];kw=run.call_args.kwargs
            self.assertEqual(argv,['/usr/bin/python3','-I',ns['EDGE'],'route-status','--request',ns['REQUEST']])
            self.assertEqual(kw['pass_fds'],(9,));self.assertEqual(kw['env']['DAWN_EDGE_APP_LOCK_FDS'],'9')
            ns['route_child'](9,True);self.assertEqual(run.call_args.args[0][:3],['/usr/bin/python3','-IB','-c'])


class TechShiftChildDiagnostic(unittest.TestCase):
    def source(self):
        src=(Path(__file__).with_name('techshift-child-check.py')).read_text()
        ns={'__name__':'fixture'};exec(compile(src,'techshift-child-check.py','exec'),ns)
        return ns
    def test_exact_child_and_bounded_output(self):
        import types
        ns=self.source();compile(ns['child_program'](),'<child>','exec')
        self.assertEqual(ns['UPDATE_SHA'],'2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505')
        self.assertEqual(ns['MANIFEST_SHA'],'a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632')
        result=types.SimpleNamespace(returncode=1,stdout=b'HOLD CHILD_MAIN ValueError\nroute_local.py:inherited_lock:65\n')
        self.assertEqual(ns['checked_output'](result)[1],'route_local.py:inherited_lock:65')
        for bad in (b'HOLD CHILD_MAIN ValueError\nPRIVATE_FIXTURE',b'HOLD CHILD_MAIN ValueError\n/etc/secret:foo:1',b'HOLD CHILD_MAIN ValueError\nupdate.py:secret fixture:1',b'x'*4097):
            result.stdout=bad
            with self.assertRaises((ValueError,UnicodeError)):ns['checked_output'](result)
        result.returncode=0;result.stdout=b'PASS CHILD_MAIN\n'
        self.assertEqual(ns['checked_output'](result),['PASS CHILD_MAIN'])
    def test_actual_duplicate_ofd_inherited_without_write(self):
        import fcntl,subprocess
        with tempfile.TemporaryFile() as f:
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            fd=fcntl.fcntl(f.fileno(),fcntl.F_DUPFD_CLOEXEC,9)
            try:
                code="import os,fcntl,sys; f=int(sys.argv[1]); assert f>=9; assert os.fstat(f).st_ino==int(sys.argv[2]); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)"
                p=subprocess.run(['/usr/bin/python3','-IB','-c',code,str(fd),str(os.fstat(f.fileno()).st_ino)],pass_fds=(fd,),capture_output=True,timeout=10)
                self.assertEqual(p.returncode,0);self.assertEqual(os.fstat(f.fileno()).st_size,0)
            finally:os.close(fd)


class EdgeRetainedDiagnostic(unittest.TestCase):
    def source(self):
        import types
        p=Path(__file__).with_name('edge-retained-check.py')
        ns=types.ModuleType('edge_retained_diagnostic_fixture');ns.__file__=str(p)
        exec(compile(p.read_bytes(),str(p),'exec'),ns.__dict__)
        return ns
    def fixture(self):
        import contextlib,types,time
        from unittest.mock import Mock
        n=self.source();now=int(time.time());calls=[]
        active={'carrier':n.ACTIVE,'container':'a'*64,'expires_at':now+1000,'risk_expires_at':now+1000,'control_run':52838389105,'attempt':1}
        prior={'carrier':n.PREVIOUS,'container':'b'*64,'expires_at':now+1000,'risk_expires_at':now+1000,'control_run':52628419226,'attempt':1}
        state={'phase':'stable','hold':False,'pending':None,'active':active,'previous':prior,'order':[52838389105,1]}
        legacy=Mock();legacy.integration_module.return_value.mode_read.return_value='normal'
        signed=Mock();manifest=Mock();route=Mock();journal=Mock();journal.load.return_value=state;ops=Mock()
        ops.record_scope.side_effect=lambda r:3 if r is active else 2
        ops.checked.return_value={'State':{'Running':False,'Pid':0,'Status':'exited'}};ops.active_healthy.return_value=active
        @contextlib.contextmanager
        def lock(_legacy,p):
            calls.append(str(p));yield
        u=types.SimpleNamespace(DATA=Path('/var/lib/dawn-edge-production'),ETC=Path('/etc/dawn-edge'),load_legacy=Mock(return_value=(legacy,signed,manifest)),local_daemon=Mock(),status_lock=lock,verify_installed_source=Mock(),route_sources=Mock(return_value=route),Journal=Mock(return_value=journal),LocalOps=Mock(return_value=ops),order=lambda r:(r['control_run'],r['attempt']),runtime_anchor=Mock(return_value={'carrier':n.ACTIVE,'healthy':True}),rollback_name=lambda r:'/dawn-edge-rollback-fixture',read_carrier=Mock(return_value={'carrier':n.PREVIOUS,'order':(52628419226,1),'carrier_config':'sha256:bbc821498b35ee4c403cc89af9e0cc70d2824209aa648661c27a95a78bd1654c'}),unchanged_journal=Mock())
        return n,u,ops,state,calls
    def test_exact_fenced_read_only_metadata(self):
        n,u,ops,state,calls=self.fixture();out=n.proof(u)
        self.assertEqual(len(calls),6);self.assertEqual(calls[-1],'/etc/dawn-edge/install.lock')
        self.assertEqual(out['active_scope'],3);self.assertEqual(out['previous_scope'],2)
        self.assertTrue(out['previous_stopped']);self.assertTrue(out['previous_rollback_ready'])
        self.assertEqual(out['previous_order'],[52628419226,1]);self.assertEqual(u.unchanged_journal.call_count,2)
        self.assertEqual(ops.checked.call_count,2);self.assertEqual(ops.rollback_ready.call_count,3)
        self.assertEqual(u.read_carrier.call_args.kwargs,{'adoption':True,'historical':True,'pull':False})
        forbidden={'cutover_exact','recover_exact','prepare_stopped','command','save','sync'}
        self.assertFalse(any(c[0].split('.')[0] in forbidden for c in ops.mock_calls))
    def test_incomplete_or_foreign_retained_holds(self):
        for field,value in [('hold',True),('pending',{}),('previous',None),('phase','cutover-intent')]:
            n,u,ops,state,calls=self.fixture();state[field]=value
            with self.assertRaises(ValueError):n.proof(u)
            ops.checked.assert_not_called()
        n,u,ops,state,calls=self.fixture();ops.checked.return_value={'State':{'Running':True,'Pid':99,'Status':'running'}}
        with self.assertRaises(ValueError):n.proof(u)
        ops.rollback_ready.assert_not_called()
        n,u,ops,state,calls=self.fixture();u.read_carrier.return_value['carrier_config']='sha256:'+'1'*64
        with self.assertRaises(ValueError):n.proof(u)
    def test_source_has_no_mutation_entrypoint_and_invalid_cli_holds(self):
        import ast,subprocess,hashlib
        p=Path(__file__).with_name('edge-retained-check.py');raw=p.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'4ee9a6cc7a796d882997e1cc2d3ba5b3df41927f0444250b47fb856032f3cc05')
        calls={x.func.attr for x in ast.walk(ast.parse(raw)) if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute)}
        self.assertFalse(calls & {'start','stop','rename','pull','save','replace','mkdir','unlink','write','cutover_exact','recover_exact','prepare_stopped','sync'})
        result=subprocess.run(['/usr/bin/python3','-I','-B',str(p),'--apply'],capture_output=True,timeout=10)
        self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,b'HOLD_EXACT_RETAINED_READBACK\n');self.assertEqual(result.stderr,b'EDGE_RETAINED_FAILURE_STAGE ARGUMENTS\nEDGE_RETAINED_FAILURE_REASON CHECK_FAILED\n')

class EdgeRetainedVerbose(unittest.TestCase):
    source=EdgeRetainedDiagnostic.source
    def test_fixed_stage_and_reason_for_every_stage(self):
        import contextlib,io
        n=self.source()
        for stage in n.STAGES:
            with self.subTest(stage=stage):
                out,err=io.StringIO(),io.StringIO()
                with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                    n.stage(stage);n.failure(ValueError('PRIVATE_SECRET_DO_NOT_PRINT'))
                self.assertEqual(out.getvalue(),'HOLD_EXACT_RETAINED_READBACK\n')
                self.assertEqual(err.getvalue(),'EDGE_RETAINED_FAILURE_STAGE '+stage+'\nEDGE_RETAINED_FAILURE_REASON CHECK_FAILED\n')
    def test_valid_flags_progress_and_debug_no_raw(self):
        import contextlib,io,sys
        from unittest.mock import patch
        for args in ([],['--verbose'],['--debug']):
            n=self.source();out,err=io.StringIO(),io.StringIO()
            with patch.object(sys,'argv',['helper']+args),patch.object(n.os,'geteuid',return_value=0),patch.object(n,'raw_source',side_effect=BlockingIOError('PRIVATE_SECRET_DO_NOT_PRINT')),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                self.assertEqual(n.entrypoint(),1)
            self.assertEqual(out.getvalue(),'HOLD_EXACT_RETAINED_READBACK\n');self.assertIn('EDGE_RETAINED_FAILURE_STAGE INSTALLED_SOURCE',err.getvalue());self.assertIn('EDGE_RETAINED_FAILURE_REASON BUSY',err.getvalue());self.assertNotIn('PRIVATE_SECRET',err.getvalue())
            self.assertEqual('EDGE_RETAINED_STAGE INSTALLED_SOURCE' in err.getvalue(),bool(args));self.assertEqual('EDGE_RETAINED_FAILURE_FRAMES' in err.getvalue(),args==['--debug'])
    def test_unknown_repeated_flags_hold_before_host_read(self):
        import contextlib,io,sys
        from unittest.mock import patch
        for args in (['--apply'],['--verbose','--verbose'],['--debug','--verbose'],['--debug','--debug']):
            n=self.source();out,err=io.StringIO(),io.StringIO()
            with patch.object(sys,'argv',['helper']+args),patch.object(n,'raw_source') as read,contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                self.assertEqual(n.entrypoint(),1);read.assert_not_called()
            self.assertEqual(out.getvalue(),'HOLD_EXACT_RETAINED_READBACK\n');self.assertIn('ARGUMENTS',err.getvalue())

class EdgeRetainedRetry(unittest.TestCase):
    source=EdgeRetainedDiagnostic.source
    fixture=EdgeRetainedDiagnostic.fixture
    def test_busy_retries_full_attempt_after_every_lock_released(self):
        import contextlib
        n,u,ops,state,log=self.fixture();active=[];attempt=[0];sleeps=[];clock=[0.0]
        @contextlib.contextmanager
        def lock(_legacy,p):
            if str(p)=='/run/dawn-new.lock' and attempt[0]==1:raise BlockingIOError()
            active.append(str(p))
            try:yield
            finally:self.assertEqual(active.pop(),str(p))
        u.status_lock=lock
        def run():attempt[0]+=1;return n.proof(u)
        def sleep(s):self.assertEqual(active,[]);sleeps.append(s);clock[0]+=s
        result=n.contention_retry(run,clock=lambda:clock[0],sleep=sleep,jitter=lambda a,b:a)
        self.assertEqual(attempt[0],2);self.assertEqual(active,[]);self.assertEqual(sleeps,[.25]);self.assertTrue(result['previous_rollback_ready']);self.assertEqual(u.load_legacy.call_count,2);self.assertEqual(u.verify_installed_source.call_count,1)
    def test_busy_timeout_bounded_without_mutation_or_unrelated_retry(self):
        n=self.source();clock=[0.0];attempt=[0]
        def run():attempt[0]+=1;n.stage('LOCK_EDGE');raise n.LockBusy()
        def sleep(s):clock[0]+=s
        with self.assertRaises(n.LockBusy):n.contention_retry(run,clock=lambda:clock[0],sleep=sleep,jitter=lambda a,b:a,seconds=1)
        self.assertLess(clock[0],1);self.assertEqual(attempt[0],4);self.assertEqual(n.reason(n.LockBusy()),'LOCK_BUSY');self.assertEqual(n.STAGE,'LOCK_EDGE')
        for exc in (BlockingIOError(),ValueError(),PermissionError()):
            calls=[]
            def other():calls.append(1);raise exc
            with self.assertRaises(type(exc)):n.contention_retry(other,clock=lambda:clock[0],sleep=lambda _:self.fail('unsafe retry'),jitter=lambda a,b:a)
            self.assertEqual(calls,[1])

class EdgeRetainedCriticalReasons(unittest.TestCase):
    source=EdgeRetainedDiagnostic.source
    fixture=EdgeRetainedDiagnostic.fixture
    def test_exact_critical_journal_and_scope_reasons(self):
        cases=[('JOURNAL_PHASE',lambda n,u,o,s:s.update(phase='cutover-intent')),('JOURNAL_HELD',lambda n,u,o,s:s.update(hold=True)),('JOURNAL_PENDING',lambda n,u,o,s:s.update(pending={})),('RETAINED_MISSING',lambda n,u,o,s:s.update(previous=None)),('ACTIVE_CARRIER',lambda n,u,o,s:s['active'].update(carrier='foreign')),('RETAINED_CARRIER',lambda n,u,o,s:s['previous'].update(carrier='foreign')),('ACTIVE_ORDER',lambda n,u,o,s:s.update(order=[1,1])),('RISK_OR_RELEASE_EXPIRED',lambda n,u,o,s:s['previous'].update(expires_at=1)),('ACTIVE_SCOPE',lambda n,u,o,s:setattr(o.record_scope,'side_effect',lambda r:2)),('RETAINED_SCOPE',lambda n,u,o,s:setattr(o.record_scope,'side_effect',lambda r:3)),('CONTAINER_ID_REUSED',lambda n,u,o,s:s['previous'].update(container=s['active']['container'])),('ACTIVE_NOT_HEALTHY',lambda n,u,o,s:u.runtime_anchor.return_value.update(healthy=False)),('RETAINED_NOT_STOPPED',lambda n,u,o,s:o.checked.return_value['State'].update(Running=True)),('RETAINED_SIGNED_CARRIER',lambda n,u,o,s:u.read_carrier.return_value.update(carrier='foreign')),('RETAINED_ORDER',lambda n,u,o,s:u.read_carrier.return_value.update(order=(1,1))),('RETAINED_CONFIG',lambda n,u,o,s:u.read_carrier.return_value.update(carrier_config='foreign'))]
        for code,mutate in cases:
            with self.subTest(code=code):
                n,u,ops,state,log=self.fixture();mutate(n,u,ops,state)
                with self.assertRaises(n.DiagnosticHold) as err:n.proof(u)
                self.assertEqual(n.reason(err.exception),code)

class APIControllerAdoptionSource(unittest.TestCase):
    def test_exact_api_source_only_package_and_no_live_launch(self):
        import hashlib,subprocess,ast
        path=Path(__file__).with_name('install-app-route.sh');source=path.read_text();subprocess.run(['/bin/bash','-n',str(path)],check=True)
        isolated=source.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\n'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            with tempfile.TemporaryDirectory() as work:
                script=Path(work)/'fixture.sh';script.write_text(isolated);result=subprocess.run(['/bin/bash',str(script),str(root)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertEqual(result.returncode,0,result.stderr)
            expected={'adopt-controller.py': '8eed80f325aa2820ca51ce5cbb945c1b2aefc44ef6859e5676ff95e38323aeab', 'api-source-adopt.py': '6de945055c7ac3cb9b4a4b1b26b9afdd84e31a787a3fbcc1589b5912a8466671', 'candidate-roll.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'candidate/SHA256SUMS': '6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845', 'candidate/api_adoption_gate.py': '4541503013fa29c72bea148fd454cfc3c5ed3c52d2181f4213e1660493e2aa78', 'candidate/api_route_authority_v3.py': '1894b3547cf40499f88ec31767337f9f3bf7639406f3f2291ec3cedd0d0fb168', 'candidate/api_route_contract.py': '7a0607b0cf4e9884ce513c0753de333f5becfc44ed0cae642c1cd331dab711ae', 'candidate/broker_inactive_stage.py': '62efd4b77507ece0bf8e5cb6d8c184d7e551d7e6c8c2acf093b9c5c812836aba', 'candidate/broker_mounts.py': 'f2f8c845ad87cad4ef82d052d810e0fc26ee52290a5f4becf06b049633d86383', 'candidate/canonical-roll.py': 'f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb', 'candidate/controller.py': '3d651a1a2f7bbd20286daf7ba8ac4d039040bf0c7b29ab5f8bf2ea8b44104f1e', 'candidate/controller_capability.py': 'eaf1bf66a1a0bef2c65661e9839aa15d33349a9f08e40be7729abbd81f7783d9', 'candidate/edge-checkpoint-reader.py': 'a50c80f0b729497d27a295150f3d1e457f01b9144dcf1056b334dbf4cc31e3d2', 'candidate/edge-reader.py': '8313f90c1411da691ea832037319c5c38712c04002294bfa4e1633fdeabe4515', 'candidate/edge_checkpoint_reader.py': '83b414f818960b1f31c661ca9872b335d9215dcc27f6972646d131cb17eb3d90', 'candidate/fifth_scope.py': 'fb1339c1d23709f8ff554189d5921d7840ef1876f8bc273241a561dfb23c2514', 'candidate/release_anchor.py': '2b699a376828983aa3d8577a166d8a9d293108263fcb46daf13ef9dee1844499', 'candidate/route_authority.py': 'ba715f7c639a8df2b040f2272b4e15215cd2cadeec6c34e7c7e2cdf73f905519', 'candidate/route_core_v3.py': '78a249b7b5ee81eaa759f6cea777ccc6509e48515cb93ba7625e54f7624d7ffc', 'candidate/route_generation_v3.py': 'c5af0e630e4f655076c4324ed567c3516858ecb7cb7631da84ab81f1505a50e9', 'candidate/route_handoff.py': '810d3018ff6d4507eefe28a2bfba69357e9921e4ee860302149e87f706503b28', 'candidate/route_local.py': '248b7cc8c01a7a9857db542ad0b4e72314fabebe4dc2871e78fac084187ec434', 'candidate/route_local_v3.py': 'b205c2009fef1e7deb14beb8877c30b6f478674096aa1cd37c4e2881ebebfba7', 'candidate/route_mount_contract_v3.py': 'c56ef15e1bf2ba345c7991e77dad17f0cbc9ffee10ce2683881e07c31311049a', 'candidate/route_runtime.py': '278db754d8816e9a6158d1953b2df0042c58c9d3564198b1c17328e098ed64ee', 'candidate/route_scope_migration.py': '433513bcc3b37d6a26edd33add12d0d4228c01647416f7ea9eb852a661d3f654', 'candidate/route_store.py': '7cae0a2bea6bcc625c4d1b3df533fe1993324ebed775a2fb45d8c4b50dd656e8', 'candidate/runtime.py': '33b8452750ce706d1bf7e0b0d1c5dc6848e9b15e6e113d616f10e4702ff1224c', 'candidate/runtime_adapter.py': '550a11d4be9044438ca7b2147abd14ffcf021cddaeeed92d83964bbb66806473', 'candidate/signed_authority.py': 'b7a498bc432331bebf060d7c8d6e0ad9133b42fbe5d6ec572d5fc4439cbf49d4', 'candidate/stage_builder.py': '7dfa0f168fb96601abe1efd8e9ea0178af7e2c3cc095c2e863d82513dc92548a', 'candidate/stage_transaction.py': 'b7fa43eb5dbe7e0372ee5a9f6e11813515878f41daacd8a19ef487c68f0021ba'}
            self.assertEqual({str(x.relative_to(root)) for x in root.rglob('*') if x.is_file()},set(expected))
            for name,digest in expected.items():
                b=(root/name).read_bytes();self.assertEqual(hashlib.sha256(b).hexdigest(),digest)
                if name.endswith('.py'):ast.parse(b,filename=name)
            adopter={'__name__':'fixture'};exec(compile((root/'api-source-adopt.py').read_bytes(),'api-source-adopt.py','exec'),adopter);self.assertFalse(adopter['READY']);self.assertEqual(adopter['ROLL_PIN'],expected['candidate-roll.py']);self.assertEqual(adopter['PACKAGE'],expected['candidate/SHA256SUMS'])
            self.assertIn('source_lock_identities',(root/'candidate-roll.py').read_text());self.assertIn('attest_source_boot',(root/'candidate-roll.py').read_text());self.assertIn('boot_witness',(root/'candidate-roll.py').read_text());self.assertNotIn('def renew_source_receipt',(root/'candidate-roll.py').read_text())
        with tempfile.TemporaryDirectory() as td:
            broken=isolated.replace("<<'API_SOURCE_MEMBER_00'\n","<<'API_SOURCE_MEMBER_00'\nAAAA",1)
            with tempfile.TemporaryDirectory() as work:
                script=Path(work)/'fixture.sh';script.write_text(broken);result=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertNotEqual(result.returncode,0)

    def test_exact_extracted_api_receive_late_fences(self):
        import copy,hashlib,json,subprocess,sys,types
        # Execute only extracted, already checksum-pinned pure receiving
        # callsite. All role/Edge/vault authority operations are test doubles;
        # no host paths, systemd, Docker, credentials, or network.
        text=Path(__file__).with_name('install-app-route.sh').read_text()
        isolated=text.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\n'
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as work:
            root=Path(td);script=Path(work)/'fixture.sh';script.write_text(isolated)
            result=subprocess.run(['/bin/bash',str(script),str(root)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0)
            roll=(root/'candidate-roll.py').read_bytes();anchor=(root/'candidate/release_anchor.py').read_bytes()
            self.assertEqual(hashlib.sha256(roll).hexdigest(),'53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088')
            self.assertEqual(hashlib.sha256(anchor).hexdigest(),'2b699a376828983aa3d8577a166d8a9d293108263fcb46daf13ef9dee1844499')
            m=types.ModuleType('fixture_api_receive');m.__file__=str(root/'candidate-roll.py');exec(compile(roll,m.__file__,'exec'),m.__dict__)
            a=types.ModuleType('fixture_api_anchor');a.__file__=str(root/'candidate/release_anchor.py');exec(compile(anchor,a.__file__,'exec'),a.__dict__)
            target=a.release();state={'active':'green','order':[1,1]};old={'slot':'green','fixture':'exact'};snapshot={'legacy':'exact'};vault={'custody':'exact'}
            def run(fault=None):
                current={'state':copy.deepcopy(state),'jobs':(True,True),'snapshot':copy.deepcopy(snapshot),'vault':copy.deepcopy(vault),'mounts':{'legacy':'actual'},'pair':'green','hold':False};calls=[]
                def need(ok):
                    if not ok:raise RuntimeError('fixture receive hold')
                def anchored():
                    calls.append(1)
                    if len(calls)==2 and fault is not None:
                        key,value=fault;current[key]=copy.deepcopy(value)
                    return copy.deepcopy(target)
                authority=types.SimpleNamespace(signed=lambda _:({}, {},current['jobs']),broker_capability=lambda _:False,broker_stage_mounts=lambda _:copy.deepcopy(current['mounts']),broker_host_custody=lambda:copy.deepcopy(current['vault']))
                ops=types.SimpleNamespace(read=lambda:copy.deepcopy(current['state']),broker_snapshot=lambda:copy.deepcopy(current['snapshot']),checked=lambda:None)
                builder=types.SimpleNamespace(retained=lambda *args,**kwargs:copy.deepcopy(old) if current['jobs']==(True,True) else None,verify_active=lambda _:True,verify_receive_anchor=anchored)
                adapter=types.SimpleNamespace(LocalOps=lambda *args:ops,raw=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode())
                mods={'controller':types.SimpleNamespace(pre_stage=lambda _:copy.deepcopy(state),pair_fence=lambda _:{'api':current['pair']}),'broker_mounts':types.SimpleNamespace(plan=lambda v:{'plan':copy.deepcopy(v)},verify_mount_rows=lambda snap,slot,mounts:need(snap==snapshot and slot=='green' and mounts=={'legacy':'actual'}),custody_fence=lambda left,right:need(left==right)),'controller_capability':types.SimpleNamespace(current_custody=lambda _:copy.deepcopy(current['vault']))}
                with patch.dict(sys.modules,mods):
                    receipt=m.check_receive_locked({'scope':a.scope(),'owner_pin':vault},None,adapter,types.SimpleNamespace(Authority=lambda *args:authority),types.SimpleNamespace(Builder=lambda *args:builder),(1,2,3,4),lambda _:None)
                self.assertEqual(calls,[1,1]);self.assertEqual(current['state'],state)
                return receipt
            r=run();self.assertEqual(r['revision'],target['revision']);self.assertEqual(r['carrier_ref'],target['carrier_ref']);self.assertEqual(r['order'],target['order']);self.assertTrue(all(r[k] is True for k in ('controller_compatible','current_pair_verified','owner_vault_custody_verified')));self.assertTrue(all(r[k] is False for k in ('both_slots_adopted','publication_authorized','activation_authorized','drone0_activation_authorized')))
            for fault in [('jobs',(True,False)),('jobs',(False,True)),('jobs',(False,False)),('snapshot',{'different':True}),('mounts',{'different':True}),('vault',{'changed':True}),('pair','blue'),('state',{'active':'blue','order':[1,1]})]:
                with self.subTest(fault=fault[0]),self.assertRaises(RuntimeError):run(fault)

    def test_exact_held_receive_package_and_projection(self):
        import hashlib,subprocess,types,json,base64
        path=Path(__file__).with_name('install-app-route.sh');source=path.read_text()
        isolated=source.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\n'
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            root=Path(td);script=Path(wd)/'fixture.sh';script.write_text(isolated)
            result=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertEqual(result.returncode,0,result.stderr)
            held={'api-receive-check.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'combined-sequence.py': 'a2ae01a68e1a9c9b4b32b5c90eba7c132c7a44af6915fb75bee5a0936ccc3b8c', 'install-edge-source.py': '07eaf7696486c660ba4382bacf81ae15db702f05282e27b3c67e4bc7eb492ba8'}
            for name,digest in held.items():self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),digest)
            self.assertIn(b'RECEIVE_READY=True',(root/'api-receive-check.py').read_bytes());self.assertIn(b'READY=False',(root/'combined-sequence.py').read_bytes())
            r=types.ModuleType('fixture_reader_projection');r.__file__=str(root/'candidate/edge-reader.py');exec(compile((root/'candidate/edge-reader.py').read_bytes(),r.__file__,'exec'),r.__dict__)
            labels={n:'fixture' for n in r._SOURCE_LABELS};ref='fixture@sha256:'+'1'*64;raw=json.dumps({'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':None},'config':{'Labels':labels}},separators=(',',':')).encode();row={'Id':'sha256:'+hashlib.sha256(raw).hexdigest(),'RepoDigests':[ref],'Config':{'Labels':labels}}
            for rootfs in ({'Type':'layers'},{'Type':'layers','Layers':None}):
                row['RootFS']=rootfs
                with self.assertRaises(RuntimeError):r._source_projection(row,ref,None)
                self.assertEqual(r._source_projection(row,ref,lambda *_:raw),labels)
            row['RootFS']={'Type':'layers','Layers':[]};self.assertEqual(r._source_projection(row,ref,None),labels)
        self.assertIn('    local ready=true\n',source)
        result=subprocess.run(['/bin/bash',str(path),'edge-api-receive'],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertNotEqual(result.returncode,0);self.assertIn(b'HOLD_EDGE_API_RECEIVE_NOT_COMMISSIONED',result.stderr)
        # Never invoke enabled receive on a real host during ordinary CI.
        result=subprocess.run(['/bin/bash',str(path),'api','--receive-check','--invalid'],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertEqual(result.returncode,2)



class FreshTargetReceivePackage(unittest.TestCase):
    def test_explicit_readonly_overlay(self):
        import hashlib,subprocess
        path=Path(__file__).with_name('install-app-route.sh');source=path.read_text()
        isolated=source.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n'
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            root=Path(td);script=Path(wd)/'fixture.sh';script.write_text(isolated)
            result=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertEqual(result.returncode,0,result.stderr)
            members={'capacity_profile.py': '8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983', 'check.py': 'b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329', 'first_target.py': '3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069', 'receipt.json': '7a47d52e704716c397eb03098c9ec407e2442dec8fd0fa1dfd72eb7e88c16e1c', 'receive_target.py': '0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb'}
            self.assertEqual({q.name for q in (root/'fresh-receive').iterdir()},set(members))
            for n,h in members.items():self.assertEqual(hashlib.sha256((root/'fresh-receive'/n).read_bytes()).hexdigest(),h)
            self.assertEqual(hashlib.sha256((root/'api-receive-check.py').read_bytes()).hexdigest(),'5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46')
            self.assertIn(b'READY=True',(root/'fresh-receive/check.py').read_bytes())
            self.assertIn(b'READY=False',(root/'fresh-receive/first_target.py').read_bytes())
            self.assertIn(b'READY=False',(root/'fresh-receive/receive_target.py').read_bytes())
            self.assertIn(b'READY=False',(root/'api-source-adopt.py').read_bytes())
        result=subprocess.run(['/bin/bash',str(path),'api','--receive-check-054','--invalid'],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
        self.assertEqual(result.returncode,2)
        self.assertIn('receive_fresh_054_held() (\n    local ready=true',source)
from test_api_normal_held import NormalReceiveHeld
from test_api_normal_controller import NormalControllerHeld
from test_api_normal_commission_held import NormalCommissionHeld
from test_api_normal_successor import NormalSuccessor
from test_api_normal_settled_successor import NormalSettledSuccessor
from test_api_normal_independent_successor import NormalIndependentSuccessor
from test_api_normal_dynamic_held import NormalDynamicHeld
from test_api_normal_dynamic_successor import NormalDynamicSuccessor
from test_api_normal_v6_successor import NormalV6Successor
from test_app_lock_defer_source import AppLockDeferSource
from test_app_source_independent import AppSourceIndependent
from test_app_source_fixed_retry import FixedRetry
if __name__=='__main__': unittest.main()
