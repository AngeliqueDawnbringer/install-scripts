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
        self.assertEqual(len(re.findall(r'(?m)^[0-9a-f]{64}  (?:stack|deploy)/',src)),11)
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
        self.assertIn('systemd-socket-proxyd',checks)
        checks=checks.replace('/lib/systemd/systemd-socket-proxyd','/bin/bash')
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
