"""Offline ADR 011 checks. Run with python3 -I test_techshift_bootstrap.py."""
from pathlib import Path
import base64, gzip, hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest
from unittest.mock import patch

root=Path(__file__).resolve().parent
installer=root/'install-techshift-web.sh'
FIRST_SHA='c1e97d40c42292e3c946c3fb58ba495889df9f140ba3690978b229158defe3b0'
def split_installer():
    src=installer.read_text()
    start=src.index('if [[ $# == 1 && $1 == --upgrade ]]')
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
        self.assertEqual(len(re.findall(r'(?m)^[0-9a-f]{64}  (?:stack|deploy)/',src)),10)
    def test_two_exact_updater_hashes_and_common_pins(self):
        src=installer.read_text()
        block=src[src.index('# Select one of two separately reviewed'):src.index("python3 -I - <<'PYCONFIG'")]
        old='bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c'
        new='a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d'
        fake="""set -euo pipefail
die() { echo "$*" >&2; exit 1; }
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

    def test_existing_installation_refuses_before_work(self):
        # Exercise the exact first-install guard only against disposable paths.
        # No installer, sudo, host service, Docker or credential is invoked.
        src=installer.read_text()
        block=src[src.index('etc=/etc/techshift-web-production'):src.index('for tool in docker curl nginx')]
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
            self.assertIn(FIRST_SHA,lines[-1])
            self.assertIn('531f86ae429abda996d3018e835ce0f16585b15462d9fca5c1f83c24aa7e2767',lines[1])
            self.assertEqual(base64.b64decode(lines[-2][2:]),subprocess.check_output(
                ['openssl','pkey','-pubin','-outform','DER'],input=pub))
            self.assertFalse((folder/'private.pem').exists())
    def test_explicit_migration_embedded_identity_and_scope(self):
        first,helper=split_installer()
        self.assertEqual(hashlib.sha256(first.encode()).hexdigest(),FIRST_SHA)
        self.assertEqual(hashlib.sha256(helper.encode()).hexdigest(),'129f6a04890b4841100da4bffc78229815dd578c055a895c683bc6f4525a8d7a')
        self.assertNotRegex(helper,r'(?im)\b(?:gh|git|scp|ssh|curl|wget)\b|actions/|GITHUB_TOKEN|docker build')
        self.assertIn("['/usr/bin/docker','pull',CHANNEL]",helper)
        self.assertNotIn("['/usr/bin/docker','run'",helper)
        self.assertNotIn("['/usr/bin/systemctl','start'",helper)
        self.assertNotIn("['/usr/bin/systemctl','enable'",helper)
        ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        self.assertEqual(ns['NEW'],'b6b110d04807b7945848fcf0656747adbd0d6f4eb9e22ed296793812930ae6e4')
        self.assertEqual(len(ns['PINS']),10)
        self.assertEqual(ns['EDGE_MANIFEST'],'66d582e89947606119a52c250937d862f1b983ff0b579aed061d766c3618f7ed')
        self.assertEqual(ns['EDGE_UPDATER'],'392e31262d4fcc2cdb54f956e989c490acd91416c700d7dffb43d317e9451726')
        self.assertEqual(ns['EDGE_CARRIER'],'sha256:9fb47fb00de1c9a27eb5bd365001f15929832be4e259cca36b06351ed5fe1ed5')
        self.assertEqual(ns['EDGE_ARCHIVE'],'62da12ac57dc33e617105297b53f46058fe8e097b52b729964728072584ce325')
        self.assertEqual(len(ns['EDGE_SOURCE_FILES']),20)
        self.assertEqual(ns['CHANNEL'],'ghcr.io/angeliquedawnbringer/techshift-web-release:production')

    def test_edge_migration_manifest_synthetic_bytes_and_replacement(self):
        _,helper=split_installer();ns={'__name__':'fixture'};exec(compile(helper,'embedded-upgrade','exec'),ns)
        sha=ns['sha'];files={name:('synthetic-'+name).encode() for name in ns['EDGE_SOURCE_FILES']}
        manifest=json.dumps({'schema':'edge-installed-updater-v1','archive_sha256':ns['EDGE_ARCHIVE'],'source_carrier':ns['EDGE_CARRIER'],'files':{name:sha(raw) for name,raw in files.items()}},sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
        # Synthetic pins test the real parser without copying private sources.
        with patch.dict(ns,EDGE_MANIFEST=sha(manifest),EDGE_UPDATER=sha(files['update.py'])):
            for bad in (None,'source-manifest.json','update.py','route_handoff.py','edge/controller.py'):
                values=files|{'source-manifest.json':manifest}
                if bad:values[bad]+=b'foreign'
                with patch.dict(ns,read=lambda path,*a:values[str(path.relative_to(ns['EDGE_SOURCE_BASE']))]):
                    if bad:
                        with self.assertRaises(ValueError):ns['edge_source']()
                    else:self.assertEqual(ns['edge_source'](),manifest)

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

if __name__=='__main__':
    unittest.main()
