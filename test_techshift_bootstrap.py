"""Offline ADR 011 checks. Run with python3 -I test_techshift_bootstrap.py."""
from pathlib import Path
import base64, gzip, hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest
from unittest.mock import patch

root=Path(__file__).resolve().parent
installer=root/'install-techshift-web.sh'
LEGACY_FIRST_SHA='c1e97d40c42292e3c946c3fb58ba495889df9f140ba3690978b229158defe3b0'
FIRST_SHA='42bfc73dbaf66b9dfefc6ae21b55fe901181b17868f2547fad6b637932268401'
def split_installer():
    src=installer.read_text()
    start=src.index('if [[ ${1-} == --upgrade ]]')
    end=src.index('PYUPGRADE\nfi\n',start)+len('PYUPGRADE\nfi\n')
    helper=src[start:end].split("<<'PYUPGRADE'\n",1)[1].split('PYUPGRADE\nfi\n',1)[0]
    return src[:start]+src[end:],helper
class Console(unittest.TestCase):
    def test_packages_only(self):
        src,_=split_installer()
        self.assertEqual(hashlib.sha256(src.encode()).hexdigest(),FIRST_SHA)
        subprocess.run(['bash','-n',str(installer)],check=True)
        self.assertNotRegex(src,r'(?im)\b(?:gh|git|scp|ssh|curl\s+-|wget)\b|github\.com|actions/|GITHUB_TOKEN|repo:|docker build')
        for term in ('read:packages','--password-stdin','ghcr.io/angeliquedawnbringer/techshift-web-release:production',
                     'openssl','-verify','sha256sum --strict','eu.techshift.updater'):
            self.assertIn(term,src)
        self.assertEqual(len(re.findall(r'(?m)^[0-9a-f]{64}  (?:stack|deploy)/',src)),8)
    def test_two_exact_updater_hashes_and_common_pins(self):
        src=installer.read_text()
        block=src[src.index('# Select only a complete separately reviewed'):src.index("python3 -I - <<'PYCONFIG'")]
        old='bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c'
        new='a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d'
        fake="""set -euo pipefail
die() { echo "$*" >&2; exit 1; }
stage() { :; }
sha256sum() {
    if [[ $# == 2 && $1 == -- && $2 == deploy/site.py ]]; then
        printf '%s  deploy/site.py\n' "$SITE_HASH"
    elif [[ $* == '--strict -c -' ]]; then
        cat
        [[ $COMMON_OK == yes ]]
    else
        exit 99
    fi
}
"""
        def run(site,common='yes'):
            return subprocess.run(['bash','-c',fake+block],env={'PATH':'/usr/bin:/bin','SITE_HASH':site,'COMMON_OK':common},capture_output=True,text=True)
        a,b=run(old),run(new)
        self.assertEqual((a.returncode,b.returncode),(0,0))
        ap,bp=a.stdout.splitlines(),b.stdout.splitlines()
        self.assertEqual(len(ap),11)
        self.assertEqual(ap[:-1],bp[:-1])
        self.assertEqual(ap[-1],old+'  deploy/site.py')
        self.assertEqual(bp[-1],new+'  deploy/site.py')
        self.assertEqual(len({x.split('  ',1)[1] for x in ap}),11)
        for unknown in ('0'*64,'f'*64,old.upper(),''):
            self.assertNotEqual(run(unknown).returncode,0)
        self.assertNotEqual(run(old,'no').returncode,0)
        self.assertNotEqual(run(new,'no').returncode,0)
        current='686170b0faf7ac7eb70da82b67673eeb42b2f03a4282b6c4aae89f52632679f5'
        c=run(current);self.assertEqual(c.returncode,0);rows=c.stdout.splitlines()
        self.assertEqual(len(rows),11);self.assertEqual(rows[:-3],ap[:-3])
        self.assertEqual(rows[-3:],[ '81043595bc63f96a0042d0a43a98601f6b419d1d2ded5e87c34d2e55b3891a60  deploy/data.yaml','ce375feb7d0654d3e1910fac5e21e79a16830f77f267f78d70e4b66ef3222cb5  deploy/slot.yaml',current+'  deploy/site.py'])
        self.assertNotEqual(run(current,'no').returncode,0)
        successor='fa61fb09e7910bb2e8a60dfe475071ca23675a1793a04de96abdf5db035464f1'
        x=run(successor);self.assertEqual(x.returncode,0);self.assertEqual(x.stdout.splitlines()[:-1],rows[:-1]);self.assertEqual(x.stdout.splitlines()[-1],successor+'  deploy/site.py')
        self.assertNotEqual(run(successor,'no').returncode,0)

    def test_clean_stage_output_failure_is_nonfatal(self):
        src=installer.read_text();block=src[src.index('stage() {'):src.index("stage CLEAN_PREFLIGHT")]
        result=subprocess.run(['/bin/bash','-ec',"level=debug\n"+block+"exec 2>&-\nstage PROFILE safe\nprintf 'ok\\n'"],capture_output=True,timeout=5)
        self.assertEqual((result.returncode,result.stdout),(0,b'ok\n'))

    def test_existing_installation_refuses_before_work(self):
        # Exercise the exact first-install guard only against disposable paths.
        # No installer, sudo, host service, Docker or credential is invoked.
        src=installer.read_text()
        block=src[src.index('etc=/etc/techshift-web-production'):src.index('stage TOOLS')]
        paths=('etc/techshift-web-production','opt/techshift-web-production',
               'var/lib/techshift-web-production','etc/systemd/system/techshift-web-production.service',
               'etc/systemd/system/techshift-web-production.timer')
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            guarded=block.replace('/etc/',d+'/etc/').replace('/opt/',d+'/opt/').replace('/var/lib/',d+'/var/lib/')
            def run():
                return subprocess.run(['bash','-c','set -euo pipefail\n'
                    'die() { echo "$*" >&2; exit 1; }\n'+guarded+'echo GUARD_PASSED\n'],
                    env={'PATH':'/usr/bin:/bin'},capture_output=True,text=True)
            result=run()
            self.assertEqual((result.returncode,result.stdout.strip()),(0,'GUARD_PASSED'))
            for name in paths:
                for kind in ('directory','file','dangling-symlink'):
                    with self.subTest(path=name,kind=kind):
                        target=base/name
                        target.parent.mkdir(parents=True,exist_ok=True)
                        if kind=='directory':
                            target.mkdir()
                        elif kind=='file':
                            target.write_bytes(b'preserve existing installation')
                        else:
                            target.symlink_to(base/'absent')
                        result=run()
                        self.assertEqual(result.returncode,1)
                        self.assertIn('Existing installation at '+str(target),result.stderr)
                        self.assertNotIn('GUARD_PASSED',result.stdout)
                        if kind=='directory':
                            self.assertTrue(target.is_dir())
                            self.assertEqual(list(target.iterdir()),[])
                            target.rmdir()
                        elif kind=='file':
                            self.assertEqual(target.read_bytes(),b'preserve existing installation')
                            target.unlink()
                        else:
                            self.assertTrue(target.is_symlink())
                            self.assertFalse(target.exists())
                            self.assertEqual(target.readlink(),base/'absent')
                            target.unlink()

    def test_shared_debian_baseline(self):
        # Exercise only the version checks. Never touch the daemon or run the installer.
        src=installer.read_text()
        checks=src[src.index('docker compose version'):src.index('printf',src.index('docker compose version'))]
        fake="""set -euo pipefail
docker() {
    case "$*" in
        'compose version') echo 'Docker Compose version v2.27.1' ;;
        'compose up --help') echo "$FLAGS" ;;
        'version -f '*) echo '26.1.4' ;;
        *) exit 99 ;;
    esac
}
"""
        self.assertNotIn('systemd-socket-proxyd',checks)
        for flags,accepted in [('--wait --wait-timeout',True),('--wait',False)]:
            proc=subprocess.run(['bash','-c',fake+checks],env=dict(os.environ,FLAGS=flags),capture_output=True)
            self.assertEqual(proc.returncode==0,accepted,proc.stderr)

    def test_public_key_only(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/'openssl').symlink_to(shutil.which('openssl'))
            def invoke():
                return subprocess.run([sys.executable,'-I',str(root/'ts-key.py'),'--console'],
                    env={'HOME':d,'PATH':d},capture_output=True,text=True,stdin=subprocess.DEVNULL)
            self.assertNotEqual(invoke().returncode,0)
            folder=home/'techshift-signing'
            self.assertFalse(folder.exists())
            folder.mkdir(mode=0o700)
            key=subprocess.check_output(['openssl','genpkey','-algorithm','ED25519'])
            pub=subprocess.check_output(['openssl','pkey','-pubout'],input=key)
            (folder/'public.pem').write_bytes(pub)
            result=invoke()
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout,invoke().stdout)
            lines=result.stdout.splitlines()[-6:-1]
            self.assertEqual(len(lines),5)
            self.assertTrue(all(len(line)<120 for line in lines))
            self.assertRegex(lines[1],r'^V=[a-f0-9]{40}([a-f0-9]{24})?$')
            # WSL console remains deliberately pinned to the historical immutable
            # first-install commit. The new explicit existing-controller migration
            # is not an implicit first-install replacement.
            self.assertEqual(hashlib.sha256(split_installer()[0].encode()).hexdigest(),FIRST_SHA)
            self.assertIn(LEGACY_FIRST_SHA,lines[-1]) # console repin only after protected current installer
            self.assertIn('531f86ae429abda996d3018e835ce0f16585b15462d9fca5c1f83c24aa7e2767',lines[1])
            self.assertEqual(base64.b64decode(lines[-2][2:]),subprocess.check_output(
                ['openssl','pkey','-pubin','-outform','DER'],input=pub))
            self.assertFalse((folder/'private.pem').exists())
    def test_explicit_migration_embedded_identity_and_scope(self):
        first,helper=split_installer()
        self.assertEqual(hashlib.sha256(first.encode()).hexdigest(),FIRST_SHA)
        self.assertEqual(hashlib.sha256(helper.encode()).hexdigest(),'97e734f42371e5256e98c0bd022eea2460526f16fa72d3eb2b7f1263d1234da0')
        self.assertNotRegex(helper,r'(?im)\b(?:gh|git|scp|ssh|curl|wget)\b|actions/|GITHUB_TOKEN|docker build')
        self.assertIn("['/usr/bin/docker','pull',CHANNEL]",helper)
        self.assertNotIn("['/usr/bin/docker','run'",helper)
        self.assertNotIn("['/usr/bin/systemctl','start'",helper)
        self.assertNotIn("['/usr/bin/systemctl','enable'",helper)
        ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        self.assertEqual(ns['NEW'],'b6b110d04807b7945848fcf0656747adbd0d6f4eb9e22ed296793812930ae6e4')
        self.assertEqual(len(ns['PINS']),10)
        self.assertFalse(any(key.startswith('EDGE_') for key in ns))
        self.assertNotIn('edge_source',ns)
        self.assertNotIn('mod.unchanged',helper)
        self.assertEqual(ns['CHANNEL'],'ghcr.io/angeliquedawnbringer/techshift-web-release:production')

    def test_source_only_runtime_proof_does_not_execute_peer(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        from unittest.mock import Mock
        source=b'''import contextlib
@contextlib.contextmanager
def edge_app_lock(fd,fence):
    assert fd==7
    fence();yield;fence()
def unchanged(*args):
    raise AssertionError("peer child must not execute for source adoption")
def route_slot_proof(slot,v,target):
    return {"slot":slot,"target":target,"identity":v["identity"]}
def wait(slot,v,front):
    if v.get("bad") and front:raise ValueError("front health")
'''
        active={'identity':'active'};retained={'identity':'retained'}
        s={'active':'green','slots':{'green':active,'blue':retained}}
        # Neither absent Edge source files nor an independent future Edge
        # source can influence this exact source-only operation.
        for peer in ('absent','future'):
            def peer_read(*_):
                if peer=='absent':raise FileNotFoundError('peer absent')
                return b'future independent peer source manifest'
            with self.subTest(peer=peer),patch.dict(ns,NEW=ns['sha'](source),read=Mock(side_effect=peer_read),run=Mock(side_effect=AssertionError('no peer child'))):
                fence=Mock()
                expected={'green':{'slot':'green','target':True,'identity':'active'},'blue':{'slot':'blue','target':False,'identity':'retained'}}
                self.assertEqual(ns['validate_runtime'](s,source,7,fence),expected)
                self.assertGreaterEqual(fence.call_count,3)
                ns['read'].assert_not_called();ns['run'].assert_not_called()
                with self.assertRaises(ValueError):ns['validate_runtime'](s,source+b'foreign',7,fence)
                with self.assertRaises(ValueError):ns['validate_runtime'](dict(s,slots={'green':dict(active,bad=True),'blue':retained}),source,7,fence)
        drift=source.replace(b'return {"slot":slot,"target":target,"identity":v["identity"]}',b'v["identity"]+="x"; return {"slot":slot,"target":target,"identity":v["identity"]}')
        with patch.dict(ns,NEW=ns['sha'](drift)):
            with self.assertRaises(ValueError):ns['validate_runtime']({'active':'green','slots':{'green':{'identity':'active'}}},drift,7,Mock())

    def test_migration_synthetic_scope_order_and_bundle_negatives(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        sha=ns['sha'];enc=lambda b:base64.b64encode(b).decode();now=1798560000
        # No private application code is copied into the public repo. Synthetic
        # byte pins exercise the exact embedded verifier; production pins are
        # independently checked by the signed private source/native pipeline.
        paths=ns['PINS'];files={k:'synthetic-'+k for k in set(paths)|{'deploy/site.py'}}
        pins={k:sha(files[k].encode()) for k in paths};new=sha(files['deploy/site.py'].encode())
        def material(changes=None,fileset=files):
            bundle=gzip.compress(json.dumps(fileset,sort_keys=True).encode(),mtime=0)
            v={'repo':ns['REPO'],'site':'techshift.eu','branch':'staging','environment':'production','names':['techshift-web','techshift-web-publisher'],'sha':'a'*64,'run':8,'attempt':1,'time':now,'version':'2026.12.29-008.1','images':['sha256:'+'1'*64,'sha256:'+'2'*64],'cache':'sha256:'+'3'*64,'updater':sha(bundle)}
            v.update(changes or {})
            return v,{'org.opencontainers.image.source':'https://github.com/'+ns['REPO'],'net.dawn.release':enc(json.dumps(v).encode()),'net.dawn.signature':enc(b's'*64),'eu.techshift.updater':enc(bundle)}
        with patch.dict(ns,PINS=pins,NEW=new):
            v,l=material();self.assertEqual(ns['signed_bundle'](l,b'key',[7,1],now,verify=lambda *_:None),(v,files['deploy/site.py'].encode()))
            for k,val in [('repo','foreign'),('cache',v['images'][0]),('sha','0'*64),('run',True),('version','2026.12.29-008.2'),('updater','0'*64)]:
                _,x=material({k:val})
                with self.assertRaises(ValueError):ns['signed_bundle'](x,b'key',[7,1],now,verify=lambda *_:None)
            for k in ('deploy/site.py','deploy/slot.yaml','stack/schema.sql'):
                _,x=material(fileset=files|{k:'foreign'})
                with self.assertRaises(ValueError):ns['signed_bundle'](x,b'key',[7,1],now,verify=lambda *_:None)
            for prior,at in [([9,1],now),([7,1],now+604801)]:
                with self.assertRaises(ValueError):ns['signed_bundle'](l,b'key',prior,at,verify=lambda *_:None)
            with self.assertRaises(ValueError):ns['signed_bundle'](l,b'key',[7,1],now,verify=lambda *_:(_ for _ in ()).throw(ValueError('signature invalid')))

    def test_exact_profile_atomic_recovery(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        sha=ns['sha'];names=ns['PROFILE_NAMES'];old={n:('old:'+n).encode() for n in names};new={n:('new:'+n).encode() for n in names}
        oldpins=dict(ns['PINS'],**{'deploy/'+n:sha(old[n]) for n in names if n!='site.py'});newpins=dict(ns['TARGET_PINS'],**{'deploy/'+n:sha(new[n]) for n in names if n!='site.py'})
        for scenario in ('pass','failure','foreign','final-failure'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as td:
                import stat
                b=Path(td)/'source';d=Path(td)/'state';b.mkdir(mode=0o700);d.mkdir(mode=0o700)
                def read(path,cap,mode=None):
                    v=path.lstat();self.assertTrue(stat.S_ISREG(v.st_mode));self.assertEqual(v.st_nlink,1);self.assertEqual(v.st_uid,os.geteuid())
                    if mode is not None:self.assertEqual(stat.S_IMODE(v.st_mode),mode)
                    data=path.read_bytes();self.assertLessEqual(len(data),cap);return data
                for n,raw in old.items():(b/n).write_bytes(raw);(b/n).chmod(0o644)
                with patch.dict(ns,BASE=b,D=d,PINS=oldpins,TARGET_PINS=newpins,NEW=sha(old['site.py']),TARGET_SITE=sha(new['site.py']),read=read,paused=lambda:None):
                    original=ns['write_exact'];calls=[]
                    def write(path,a,z):
                        calls.append(path.name)
                        if scenario=='failure' and len(calls)==2:raise OSError('injected')
                        if scenario=='foreign' and len(calls)==2:
                            (b/'data.yaml').write_bytes(b'foreign');raise OSError('foreign')
                        return original(path,a,z)
                    def final():
                        self.assertTrue((d/ns['PROFILE_INTENT']).exists());self.assertEqual(ns['profile_bytes'](),new)
                        if scenario=='final-failure':raise ValueError('final route drift')
                    with patch.dict(ns,write_exact=write):
                        if scenario=='pass':ns['replace_profile'](old,new,lambda:None,final)
                        else:
                            with self.assertRaises((OSError,ValueError)):ns['replace_profile'](old,new,lambda:None,final)
                    if scenario=='pass':self.assertEqual(ns['profile_bytes'](),new);self.assertFalse((d/ns['PROFILE_INTENT']).exists())
                    elif scenario in ('failure','final-failure'):self.assertEqual(ns['profile_bytes'](),old);self.assertFalse((d/ns['PROFILE_INTENT']).exists())
                    else:
                        self.assertEqual((b/'data.yaml').read_bytes(),b'foreign');self.assertTrue((d/ns['PROFILE_INTENT']).exists())
                        with self.assertRaises(ValueError):ns['recover_profile'](lambda:None)
                    self.assertTrue(all(ns['profile_backup'](n,sha(old[n])).read_bytes()==old[n] for n in names))
    def test_profile_cleanup_uncertainty_restores_original_intent(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        import stat
        names=ns['PROFILE_NAMES'];old={n:('old:'+n).encode() for n in names};new={n:('new:'+n).encode() for n in names};sha=ns['sha']
        op=dict(ns['PINS'],**{'deploy/'+n:sha(old[n]) for n in names if n!='site.py'});np=dict(ns['TARGET_PINS'],**{'deploy/'+n:sha(new[n]) for n in names if n!='site.py'})
        for operation in ('replace','recover'):
            for fault in ('unlink','fsync','fence','readback'):
                with self.subTest(operation=operation,fault=fault),tempfile.TemporaryDirectory() as td:
                    b=Path(td)/'source';d=Path(td)/'state';b.mkdir(mode=0o700);d.mkdir(mode=0o700);intent=d/ns['PROFILE_INTENT']
                    def read(path,cap,mode=None):
                        st=path.lstat();self.assertTrue(stat.S_ISREG(st.st_mode));self.assertEqual(st.st_nlink,1)
                        if mode is not None:self.assertEqual(stat.S_IMODE(st.st_mode),mode)
                        return path.read_bytes()
                    with patch.dict(ns,BASE=b,D=d,PINS=op,TARGET_PINS=np,NEW=sha(old['site.py']),TARGET_SITE=sha(new['site.py']),read=read,paused=lambda:None):
                        raw=json.dumps({'schema':'techshift-source-profile-v1','old':ns['profile_hashes'](old),'new':ns['profile_hashes'](new)},sort_keys=True,separators=(',',':')).encode()
                        for n,data in (old if operation=='replace' else new).items():(b/n).write_bytes(data);(b/n).chmod(0o644)
                        if operation=='recover':
                            for n,data in old.items():ns['write_new'](ns['profile_backup'](n,sha(data)),data)
                            ns['write_new'](intent,raw)
                        real_sync=ns['sync_dir'];seen=False;armed=operation=='recover';failed=False
                        def inject(phase):
                            nonlocal seen,failed
                            if intent.exists():seen=True
                            if seen and not intent.exists() and not failed and phase==fault:
                                failed=True
                                if phase=='readback':raise OSError('injected readback')
                                raise OSError('injected cleanup')
                        def sync(path):
                            inject('fsync');real_sync(path)
                        def fence():inject('fence')
                        original=ns['profile_bytes']
                        def profile():
                            inject('readback');return original()
                        unlink=Path.unlink
                        def remove(path,*a,**kw):
                            nonlocal seen
                            if path==intent:seen=True
                            unlink(path,*a,**kw)
                            if path==intent:inject('unlink')
                        with patch.dict(ns,sync_dir=sync,profile_bytes=profile),patch.object(Path,'unlink',remove):
                            with self.assertRaises(OSError):
                                if operation=='replace':ns['replace_profile'](old,new,fence)
                                else:ns['recover_profile'](fence)
                        self.assertTrue(failed);self.assertEqual(intent.read_bytes(),raw)
                        self.assertEqual(original(),new if operation=='replace' else old)
                        ns['recover_profile'](lambda:None)
                        self.assertEqual(original(),old);self.assertFalse(intent.exists())
    def test_current_profile_exact_file_set_and_clean_unchanged(self):
        first,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        self.assertEqual(hashlib.sha256(first.encode()).hexdigest(),FIRST_SHA)
        self.assertEqual(ns['TARGET_SITE'],'fa61fb09e7910bb2e8a60dfe475071ca23675a1793a04de96abdf5db035464f1');self.assertEqual(ns['PRIOR_SITE'],'686170b0faf7ac7eb70da82b67673eeb42b2f03a4282b6c4aae89f52632679f5')
        self.assertEqual(ns['TARGET_PINS']['deploy/data.yaml'],'81043595bc63f96a0042d0a43a98601f6b419d1d2ded5e87c34d2e55b3891a60')
        self.assertEqual(ns['TARGET_PINS']['deploy/slot.yaml'],'ce375feb7d0654d3e1910fac5e21e79a16830f77f267f78d70e4b66ef3222cb5')
        self.assertEqual({k for k in ns['PINS'] if ns['PINS'][k]!=ns['TARGET_PINS'][k]},{'deploy/data.yaml','deploy/slot.yaml'})
        legacy={'site.py':ns['NEW'],**{n:ns['PINS']['deploy/'+n] for n in ('data.yaml','slot.yaml')}}
        current={'site.py':ns['TARGET_SITE'],**{n:ns['TARGET_PINS']['deploy/'+n] for n in ('data.yaml','slot.yaml')}}
        self.assertEqual(ns['profile_class'](legacy),'legacy');self.assertEqual(ns['profile_class'](current),'current');self.assertEqual(ns['profile_class'](dict(current,**{'site.py':ns['PRIOR_SITE']})),'prior')
        for n in legacy:
            with self.subTest(n=n),self.assertRaises(ValueError):ns['profile_class'](dict(legacy,**{n:current[n]}))
    def test_exact_prior_profile_only_replaces_site(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        from pathlib import Path
        import stat
        names=ns['PROFILE_NAMES'];old={n:('same:'+n).encode() for n in names};new=dict(old,**{'site.py':b'new-source'});sha=ns['sha']
        with tempfile.TemporaryDirectory() as td:
            b=Path(td)/'source';d=Path(td)/'state';b.mkdir(mode=0o700);d.mkdir(mode=0o700)
            for n,v in old.items():(b/n).write_bytes(v);(b/n).chmod(0o644)
            def read(path,cap,mode=None):
                st=path.lstat();self.assertTrue(stat.S_ISREG(st.st_mode))
                if mode is not None:self.assertEqual(stat.S_IMODE(st.st_mode),mode)
                return path.read_bytes()
            newpins=dict(ns['TARGET_PINS'],**{'deploy/'+n:sha(new[n]) for n in names if n!='site.py'})
            with patch.dict(ns,BASE=b,D=d,TARGET_PINS=newpins,PRIOR_SITE=sha(old['site.py']),TARGET_SITE=sha(new['site.py']),read=read,paused=lambda:None):
                original=ns['write_exact'];calls=[]
                def write(path,a,z):
                    calls.append(path.name);return original(path,a,z)
                with patch.dict(ns,write_exact=write):ns['replace_profile'](old,new,lambda:None)
                self.assertEqual(calls,['site.py']);self.assertEqual(ns['profile_bytes'](),new)
                self.assertFalse((d/ns['PROFILE_INTENT']).exists())
    def test_source_upgrade_diagnostic_flags_and_no_raw_failure(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        self.assertEqual([ns['diagnostic_flags'](x) for x in ([],['--verbose'],['--debug'])],['normal','verbose','debug'])
        for bad in (['--debug','--verbose'],['--foreign']):
            with self.assertRaises(ValueError):ns['diagnostic_flags'](bad)
        with patch.dict(ns,DIAGNOSTIC_LEVEL='debug',CURRENT_STAGE='SIGNED_TARGET'):
            msg=ns['failure_summary'](FileNotFoundError('PRIVATE_SECRET'));self.assertIn('stage=SIGNED_TARGET class=FileNotFoundError',msg);self.assertNotIn('PRIVATE_SECRET',msg)
        with patch.dict(ns,DIAGNOSTIC_LEVEL='normal',CURRENT_STAGE='RECOVERY'):
            self.assertNotIn('class=',ns['failure_summary'](ValueError('PRIVATE_SECRET')))
    def test_exact_lock_busy_wait_bound_and_integrity(self):
        import errno
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        from unittest.mock import Mock
        clock=[0]; waits=[]
        def sleep(x):waits.append(x);clock[0]+=x
        fence=Mock()
        with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep),patch.object(ns['fcntl'],'flock',side_effect=BlockingIOError(errno.EAGAIN,'private')) as lock:
            with self.assertRaises(ns['LockBusyTimeout']):ns['lock_wait'](7,fence)
        self.assertEqual(waits,[10]*30);self.assertEqual(sum(waits),300);self.assertEqual(lock.call_count,30)
        self.assertIn('reason=LOCK_BUSY_TIMEOUT',ns['failure_summary'](ns['LockBusyTimeout']()))
        waits.clear();clock[0]=0
        with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep),patch.object(ns['fcntl'],'flock',side_effect=[BlockingIOError(errno.EAGAIN,'private'),None]) as lock:
            ns['lock_wait'](7,fence)
        self.assertEqual(waits,[10]);self.assertEqual(lock.call_count,2)
        with patch.object(ns['time'],'sleep') as delay,patch.object(ns['fcntl'],'flock',side_effect=PermissionError(errno.EACCES,'private')):
            with self.assertRaises(PermissionError):ns['lock_wait'](7,fence)
            delay.assert_not_called()
        with patch.object(ns['time'],'sleep') as delay,patch.object(ns['fcntl'],'flock',side_effect=BlockingIOError(errno.EAGAIN,'private')):
            with self.assertRaises(ValueError):ns['lock_wait'](7,Mock(side_effect=[None,ValueError('drift')]))
            delay.assert_not_called()
        with patch.object(ns['fcntl'],'flock') as lock:
            with self.assertRaises(ValueError):ns['lock_wait'](7,Mock(side_effect=ValueError('drift')))
            lock.assert_not_called()
    def test_strict_lock_deadline_without_or_after_contention(self):
        import errno
        from unittest.mock import Mock
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        for prior in (False,True):
            for late in (300,301):
                for phase in ('before','after'):
                    with self.subTest(prior=prior,late=late,phase=phase):
                        clock=[0];calls=[];fences=[]
                        def fence():
                            fences.append(1)
                            trigger=(3 if prior else 1) if phase=='before' else (5 if prior else 2)
                            if len(fences)==trigger:clock[0]=late
                        def flock(*_):
                            calls.append(1)
                            if prior and len(calls)==1:raise BlockingIOError(errno.EAGAIN,'private')
                        def sleep(x):clock[0]+=x
                        with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep),patch.object(ns['fcntl'],'flock',side_effect=flock):
                            with self.assertRaises(ns['LockBusyTimeout'] if prior else ValueError):
                                ns['lock_wait'](7,fence)
                        self.assertEqual(len(calls),int(prior)+int(phase=='after'))
    def test_final_sleep_custody_drift_is_not_busy_timeout(self):
        import errno
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        clock=[0];waits=[]
        def fence():
            if clock[0]>=300:raise ValueError('custody drift')
        def sleep(x):waits.append(x);clock[0]+=x
        with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep),patch.object(ns['fcntl'],'flock',side_effect=BlockingIOError(errno.EAGAIN,'private')) as lock:
            with self.assertRaises(ValueError):ns['lock_wait'](7,fence)
        self.assertEqual(waits,[10]*30);self.assertEqual(lock.call_count,30)
    def test_real_independent_lock_ownership_and_release(self):
        import fcntl
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'update.lock';p.touch()
            with p.open('rb') as incumbent,p.open('rb') as waiting,p.open('rb') as foreign:
                fcntl.flock(incumbent,fcntl.LOCK_EX|fcntl.LOCK_NB)
                clock=[0]; waits=[]
                identity=ns['oid'](p.lstat())
                def fence():self.assertEqual(identity,ns['oid'](os.fstat(waiting.fileno())));self.assertEqual(identity,ns['oid'](p.lstat()))
                def sleep(seconds):
                    waits.append(seconds);clock[0]+=seconds
                    # Real independent incumbent is released on first bounded wait.
                    fcntl.flock(incumbent,fcntl.LOCK_UN)
                with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep):
                    ns['lock_wait'](waiting,fence)
                self.assertEqual(waits,[10])
                with self.assertRaises(BlockingIOError):fcntl.flock(foreign,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fcntl.flock(waiting,fcntl.LOCK_UN)
                fcntl.flock(foreign,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def test_acquired_after_final_fence_deadline_and_clock_regression(self):
        import fcntl
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'update.lock';p.touch()
            with p.open('rb') as incumbent,p.open('rb') as foreign:
                fcntl.flock(incumbent,fcntl.LOCK_EX|fcntl.LOCK_NB)
                clock=[0];fences=[0]
                def fence():
                    fences[0]+=1
                    if fences[0]==5:clock[0]=301
                def sleep(x):clock[0]+=x;fcntl.flock(incumbent,fcntl.LOCK_UN)
                with patch.object(ns['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(ns['time'],'sleep',side_effect=sleep):
                    with self.assertRaises(ns['LockBusyTimeout']):
                        with p.open('rb') as waiting:ns['lock_wait'](waiting,fence)
                self.assertEqual(fences[0],5)
                fcntl.flock(foreign,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from unittest.mock import Mock
        with patch.object(ns['time'],'monotonic',side_effect=[10,9]),patch.object(ns['fcntl'],'flock') as lock:
            with self.assertRaises(ValueError):ns['lock_wait'](7,Mock())
            lock.assert_not_called()
if __name__=='__main__':
    unittest.main()
