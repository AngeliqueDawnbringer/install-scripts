"""Offline ADR 011 checks. Run with python3 -I test_techshift_bootstrap.py."""
from pathlib import Path
import base64, hashlib, os, re, shutil, subprocess, sys, tempfile, unittest

root=Path(__file__).resolve().parent
installer=root/'install-techshift-web.sh'
class Console(unittest.TestCase):
    def test_packages_only(self):
        src=installer.read_text()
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
            self.assertIn(hashlib.sha256(installer.read_bytes()).hexdigest(),lines[-1])
            self.assertEqual(base64.b64decode(lines[-2][2:]),subprocess.check_output(
                ['openssl','pkey','-pubin','-outform','DER'],input=pub))
            self.assertFalse((folder/'private.pem').exists())
if __name__=='__main__':
    unittest.main()
