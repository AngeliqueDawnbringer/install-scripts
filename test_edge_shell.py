"""Offline tests of the exact one-command Shell frontend's embedded verifier."""
import base64,datetime,hashlib,json,pathlib,time,unittest,types
from unittest.mock import patch
SOURCE=pathlib.Path(__file__).with_name('install-edge.sh').read_text()
CODE=SOURCE.split("cat > bootstrap.py <<'PY'\n",1)[1].split("\nPY\n",1)[0]
N={'__name__':'edge_shell_test'};exec(compile(CODE,'install-edge.sh:bootstrap','exec'),N)
M=types.SimpleNamespace(**N)
class EdgeShell(unittest.TestCase):
    def fixture(self):
        now=1799000000
        archive=b'private synthetic bytes';pin=M.sha(archive)
        v={'repo':M.REPO,'site':'dawnbringer-edge','branch':'staging','environment':'production','scope':M.SCOPE,'action_holds':M.HOLDS,'names':M.NAMES,'bases':[M.BASE,M.BASE],'sha':'1'*64,'evidence':'','run':42,'attempt':1,'time':now,'version':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime('%Y.%m.%d')+'-042.1','images':['sha256:'+'2'*64,'sha256:'+'3'*64],'image_ids':['sha256:'+'4'*64,'sha256:'+'5'*64]}
        rich={k:v[k] for k in ('repo','branch','environment','version','sha','run','attempt','time','scope')};rich.update(holds=M.HOLDS,evidence={'installer_archive_sha256':pin,'risk_expires_at':1799110882},roles={role:{'package':M.NAMES[i],'manifest_digest':v['images'][i],'config_id':v['image_ids'][i]} for i,role in enumerate(('gateway','acme'))})
        ref=M.PREFIX+'@sha256:'+'6'*64
        return now,archive,pin,v,rich,ref
    def obj(self,f):
        now,a,p,v,r,ref=f;raw=M.canonical(r);v['evidence']=M.sha(raw)
        labels={k:base64.b64encode(b).decode() for k,b in {'net.dawn.release':M.canonical(v),'net.dawn.signature':b's'*64,'net.dawn.evidence':raw,'net.dawn.installer':a}.items()}
        return [{'RepoDigests':[ref],'Config':{'Labels':labels}}]
    def run_case(self,f,obj=None,requested=None,verify=lambda *_:True,check=lambda *_:None):
        now,a,p,v,r,ref=f
        with patch.dict(N,ARCHIVE_PIN=p),patch.dict(N,validate_installer_update=lambda *_:None):
            return M.verify_carrier(obj or self.obj(f),requested or ref,b'key',now,verify,check)
    def test_exact(self):
        f=self.fixture();calls=[]
        ref,v,a=self.run_case(f,verify=lambda *_:calls.append('signature') or True,check=lambda *_:calls.append('package'))
        self.assertEqual((ref,v,a),(f[5],f[3],f[1]));self.assertEqual(calls,['signature','package'])
    def test_no_package_when_bad_signature(self):
        f=self.fixture()
        with self.assertRaises(M.Hold):self.run_case(f,verify=lambda *_:False,check=lambda *_:self.fail('package touched'))
    def test_wrong_digest(self):
        f=self.fixture()
        with self.assertRaises(M.Hold):self.run_case(f,requested=M.PREFIX+'@sha256:'+'9'*64)
    def test_rich_substitution(self):
        f=self.fixture();o=self.obj(f);o[0]['Config']['Labels']['net.dawn.evidence']=base64.b64encode(b'{}').decode()
        with self.assertRaises(M.Hold):self.run_case(f,o)
    def test_signed_foreign_role(self):
        f=self.fixture();f[4]['roles']['gateway']['config_id']='sha256:'+'9'*64
        with self.assertRaises(M.Hold):self.run_case(f)
    def test_unsigned_archive_substitution(self):
        f=self.fixture();o=self.obj(f);o[0]['Config']['Labels']['net.dawn.installer']=base64.b64encode(b'bad').decode()
        with self.assertRaises(M.Hold):self.run_case(f,o)
    def test_signed_unreviewed_archive(self):
        f=self.fixture();f[4]['evidence']['installer_archive_sha256']='9'*64
        with self.assertRaises(M.Hold):self.run_case(f)
    def test_missing_installer(self):
        f=self.fixture();o=self.obj(f);del o[0]['Config']['Labels']['net.dawn.installer']
        with self.assertRaises(M.Hold):self.run_case(f,o)
    def test_stale(self):
        f=self.fixture();f[3]['time']-=604801
        with self.assertRaises(M.Hold):self.run_case(f)
    def test_expiry_boundary_and_archive_not_touched(self):
        f=self.fixture()
        f[4]['evidence']['risk_expires_at']=f[0]+1
        self.run_case(f)
        f[4]['evidence']['risk_expires_at']=f[0]
        with self.assertRaises(M.Hold):self.run_case(f,check=lambda *_:self.fail('package touched'))
        f[4]['evidence']['risk_expires_at']=1799110882
        obj=self.obj(f);now=f[4]['evidence']['risk_expires_at']
        # Make signed issue time sufficiently recent; exact cutoff boundary
        # must fail even though carrier freshness itself still passes.
        with patch.dict(N,ARCHIVE_PIN=f[2]),patch.dict(N,validate_installer_update=lambda *_:None):
            with self.assertRaises(M.Hold):M.verify_carrier(obj,f[5],b'key',now,lambda *_:True,lambda *_:self.fail('package touched'))
    def test_missing_invalid_or_extended_expiry(self):
        for bad in (None,True,1799110882.0,'1799110882',0,1799110883):
            f=self.fixture()
            if bad is None:del f[4]['evidence']['risk_expires_at']
            else:f[4]['evidence']['risk_expires_at']=bad
            with self.assertRaises(M.Hold):self.run_case(f,check=lambda *_:self.fail('package touched'))
    def test_no_legacy_commissioning_descriptor(self):
        self.assertFalse(hasattr(M,'seed'))
        for term in ('edge-commission-seed','seed-path','install-edge.py check','Type START'):
            self.assertNotIn(term,SOURCE)
    def test_dedicated_auth(self):
        M.auth(b'{"auths":{"ghcr.io":{"auth":"x"}}}')
        for bad in (b'{"auths":{"ghcr.io":{"auth":"x"}},"credsStore":"pass"}',b'{"auths":{"example.com":{"auth":"x"}}}',b'{"auths":{"ghcr.io":{"auth":""}}}'):
            with self.assertRaises(M.Hold):M.auth(bad)
    def test_existing_root_ghcr_only(self):
        raw=b'{"auths":{"other.example":{"auth":"other-secret"},"ghcr.io":{"auth":"edge-read-token"}},"proxies":{"default":{"httpProxy":"secret"}},"credsStore":""}'
        self.assertEqual(M.root_ghcr(raw),b'{"auths":{"ghcr.io":{"auth":"edge-read-token"}}}')
        self.assertIsNone(M.root_ghcr(b'{"auths":{"other.example":{"auth":"other-secret"}}}'))
        self.assertIsNone(M.root_ghcr(b'{"auths":{"ghcr.io":{"auth":"x"}},"credsStore":"pass"}'))
        self.assertIsNone(M.root_ghcr(b'{"auths":{"ghcr.io":{"auth":"x"}},"credHelpers":{"ghcr.io":"foreign"}}'))
        self.assertIsNone(M.root_ghcr(b'{"auths":{"ghcr.io":{"identitytoken":"x"}}}'))
    def test_no_manual_fingerprint_or_digest_prompt(self):
        self.assertNotIn('Matches independently approved Edge public fingerprint',SOURCE)
        self.assertNotIn('Reviewed carrier digest [production]',SOURCE)
        self.assertNotIn('Independently approved private-input SHA256 [',SOURCE)
        self.assertIn('c2887d24f24c4f56416b7a9ea09024af52f4bdc4ba4d029ecf986c054090c94e',SOURCE)
        self.assertEqual(M.KEY_PIN,'f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36')
    def test_normal_no_args_immutable_carrier(self):
        self.assertIn('case "$#" in\n  0) ;;',SOURCE)
        self.assertIn('mode_selector=()',SOURCE)
        self.assertIn('carrier="$prefix@$carrier_digest"',SOURCE)
        self.assertNotIn('carrier="$prefix:production"',SOURCE)
        # Exact immutable installer-only carrier, observed in signed readback.
        self.assertEqual([x for x in SOURCE.splitlines() if x.startswith('carrier_digest=')],["carrier_digest='sha256:5112ee4875e6d65fb93a5967a7e92a95adb18c104731023758b64f57ffe80fcb'"])
        self.assertNotIn("carrier_digest='' # HELD",SOURCE);self.assertEqual(M.ARCHIVE_PIN,'8a3417af13bb6e6d01f14580b33cb519d2dbf39247d030d7d77365174555d793')
        self.assertIn('Invalid exact reviewed immutable Edge carrier',SOURCE)
        self.assertLess(SOURCE.index('Invalid exact reviewed immutable Edge carrier'),SOURCE.index('exec sudo'))
        self.assertLess(SOURCE.index('Invalid exact reviewed immutable Edge carrier'),SOURCE.index('docker compose version'))
    def test_repeat_installer_update_exact_prior_chain(self):
        import copy
        old={'evidence':{'installer_archive_sha256':M.PREVIOUS_INSTALLER_SHA,'risk_expires_at':M.RISK_EXPIRY},'roles':['unchanged'],'installer_update':M.PREVIOUS_UPDATE}
        signed_old=M.sha(M.canonical(old))
        ext=dict(M.PREVIOUS_UPDATE,previous_carrier=M.PREVIOUS_CARRIER,previous_carrier_sha256=M.PREVIOUS_CARRIER_SHA,previous_rich_sha256=signed_old,previous_signed_artifact_id=M.PREVIOUS_ARTIFACT_ID,previous_signed_artifact_sha256=M.PREVIOUS_ARTIFACT_SHA,previous_installer_sha256=M.PREVIOUS_INSTALLER_SHA,reviewed_at=M.PREVIOUS_PUBLISHED_AT+1,expires_at=M.RISK_EXPIRY)
        new=copy.deepcopy(old);new['evidence']['installer_archive_sha256']='e'*64;new['installer_update']=ext
        with patch.dict(N,PREVIOUS_RICH_SHA=signed_old):
            M.validate_installer_update(new,ext['reviewed_at']+1)
            for field,val in [('previous_carrier','sha256:'+'f'*64),('previous_installer_sha256','f'*64),('previous_signed_artifact_id',1),('expires_at',M.RISK_EXPIRY+1),('reviewed_at',M.PREVIOUS_PUBLISHED_AT),('role_rebuild',True)]:
                with self.assertRaises(M.Hold):M.validate_installer_update(new|{'installer_update':ext|{field:val}},ext['reviewed_at']+1)
            with self.assertRaises(M.Hold):M.validate_installer_update(new|{'roles':['changed']},ext['reviewed_at']+1)
            with patch.dict(N,PREVIOUS_UPDATE=M.PREVIOUS_UPDATE|{'control_run':1}),self.assertRaises(M.Hold):M.validate_installer_update(new,ext['reviewed_at']+1)
    def test_immediate_prior_review_historical_new_review_fresh(self):
        import copy
        old={'evidence':{'installer_archive_sha256':M.PREVIOUS_INSTALLER_SHA,'risk_expires_at':M.RISK_EXPIRY},'roles':['unchanged'],'installer_update':M.PREVIOUS_UPDATE}
        signed_old=M.sha(M.canonical(old))
        now=M.PREVIOUS_PUBLISHED_AT+1
        self.assertEqual(M.PREVIOUS_UPDATE['expires_at'],M.RISK_EXPIRY)
        ext=dict(M.PREVIOUS_UPDATE,previous_carrier=M.PREVIOUS_CARRIER,previous_carrier_sha256=M.PREVIOUS_CARRIER_SHA,previous_rich_sha256=signed_old,previous_signed_artifact_id=M.PREVIOUS_ARTIFACT_ID,previous_signed_artifact_sha256=M.PREVIOUS_ARTIFACT_SHA,previous_installer_sha256=M.PREVIOUS_INSTALLER_SHA,reviewed_at=now,expires_at=now+3600)
        new=copy.deepcopy(old);new['evidence']['installer_archive_sha256']='e'*64;new['installer_update']=ext
        with patch.dict(N,PREVIOUS_RICH_SHA=signed_old):
            M.validate_installer_update(new,now+1)
            with self.assertRaises(M.Hold):M.validate_installer_update(new,ext['expires_at'])
            with patch.dict(N,PREVIOUS_PUBLISHED_AT=M.PREVIOUS_UPDATE['expires_at']),self.assertRaises(M.Hold):M.validate_installer_update(new,now+1)
    def test_held_template_refuses_before_effects(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            script=pathlib.Path(work)/'held.sh'
            script.write_text(SOURCE.replace("carrier_digest='sha256:5112ee4875e6d65fb93a5967a7e92a95adb18c104731023758b64f57ffe80fcb'","carrier_digest='' # HELD"))
            r=subprocess.run(['/bin/bash',str(script)],capture_output=True,text=True,timeout=5)
        self.assertNotEqual(r.returncode,0);self.assertEqual(r.stdout,'')
        self.assertEqual(r.stderr.strip(),'HOLD: Invalid exact reviewed immutable Edge carrier.')
    def test_edge_key_permission_helper_offline_scope(self):
        import contextlib,io,os,stat,tempfile
        helper=pathlib.Path(__file__).with_name('edge-key-permissions.sh').read_text()
        code=helper.split("<<'PYTHON'\n",1)[1].split("\nPYTHON\n",1)[0]
        ns={'__name__':'edge_permissions_test'};exec(compile(code,'edge-key-permissions.sh','exec'),ns)
        self.assertEqual(len(ns['LINEAGES']),13)
        self.assertEqual(set(ns['LINEAGES']),set('api.dawnbringer.net broker.dawnbringer.net cdns.cloud dawn-family-jeanie.dawnbringer.net dawn-family-tino.dawnbringer.net dawnbringer.net new.dawnbringer.net oceandns.nl respectmyprivacy.net sedoexperts.nl serveroffline.net techshift-ecdsa techshift.eu'.split()))
        self.assertIn("run('/etc/letsencrypt',0,33,",helper)
        self.assertNotIn('systemctl',helper);self.assertNotIn('nginx',helper)
        for attack in ('none','absolute','wrong-lineage','absolute-cross-lineage','absolute-traversal','absolute-foreign-root','historical-hardlink','historical-symlink','missing-current','foreign-owner','zero','leading-zero','acl-ancestor','acl-directory'):
            with self.subTest(attack=attack),tempfile.TemporaryDirectory() as work:
                root=pathlib.Path(work)/'letsencrypt';root.mkdir(mode=0o700)
                live=root/'live';archive=root/'archive';live.mkdir(mode=0o700);archive.mkdir(mode=0o700)
                owner=os.geteuid();gid=33 if owner==0 else os.getegid()
                for domain in ns['LINEAGES']:
                    l=live/domain;a=archive/domain;l.mkdir(mode=0o700);a.mkdir(mode=0o700)
                    for key in ('privkey1.pem','privkey2.pem'):
                        f=a/key;f.write_bytes(b'synthetic-not-a-key');f.chmod(0o644)
                    (l/'privkey.pem').symlink_to('../../archive/'+domain+'/privkey2.pem')
                unrelated=archive/'unrelated.pem';unrelated.write_bytes(b'untouched');unrelated.chmod(0o644)
                last=ns['LINEAGES'][-1];l=live/last/'privkey.pem';hist=archive/last/'privkey1.pem'
                if attack=='absolute':
                    for domain in ('dawnbringer.net','techshift.eu'):
                        link=live/domain/'privkey.pem';link.unlink();link.symlink_to(archive/domain/'privkey2.pem')
                if attack=='wrong-lineage':l.unlink();l.symlink_to('../../archive/dawnbringer.net/privkey2.pem')
                if attack=='absolute-cross-lineage':l.unlink();l.symlink_to(archive/'dawnbringer.net'/'privkey2.pem')
                if attack=='absolute-traversal':l.unlink();l.symlink_to(str(archive/last)+'/../'+last+'/privkey2.pem')
                if attack=='absolute-foreign-root':l.unlink();l.symlink_to(str(root.parent/'elsewhere'/last/'privkey2.pem'))
                if attack=='historical-hardlink':os.link(hist,root/'extra-hardlink')
                if attack=='historical-symlink':hist.unlink();hist.symlink_to(unrelated)
                if attack=='missing-current':(archive/last/'privkey2.pem').unlink()
                if attack in ('zero','leading-zero'):(archive/last/('privkey0.pem' if attack=='zero' else 'privkey01.pem')).write_bytes(b'synthetic')
                original_xattrs=os.listxattr
                def xattrs(path,*args,**kwargs):
                    if attack=='acl-ancestor' and path==root.parent:return ['system.posix_acl_default']
                    if attack=='acl-directory' and type(path) is int and stat.S_ISDIR(os.fstat(path).st_mode):return ['system.posix_acl_access']
                    return original_xattrs(path,*args,**kwargs)
                original_lstat=pathlib.Path.lstat
                original_stat=os.stat
                def rooted_lstat(path):
                    # Only outside disposable fixture ancestors are synthetic;
                    # actual fixture dirs, symlinks, inodes and mode changes are real.
                    if path in root.parents:return original_lstat(root)
                    return original_lstat(path)
                def foreign_stat(name,*args,**kwargs):
                    st=original_stat(name,*args,**kwargs)
                    if attack=='foreign-owner' and name=='privkey1.pem' and kwargs.get('dir_fd') is not None:
                        a=list(st);a[4]=owner+1;return os.stat_result(a)
                    return st
                def mode(path):return stat.S_IMODE(path.stat().st_mode)
                first=archive/ns['LINEAGES'][0]
                with patch.object(pathlib.Path,'lstat',rooted_lstat),patch.object(os,'stat',foreign_stat),patch.object(os,'listxattr',xattrs),contextlib.redirect_stdout(io.StringIO()) as output:
                    if attack in ('none','absolute'):
                        ns['run'](root,owner,gid,True);self.assertEqual(mode(first/'privkey1.pem'),0o644)
                        self.assertIn('26 key permission changes needed; no changes made.',output.getvalue())
                        ns['run'](root,owner,gid,False);ns['run'](root,owner,gid,False)
                        for domain in ns['LINEAGES']:
                            self.assertEqual(mode(archive/domain/'privkey1.pem'),0o600)
                            self.assertEqual(mode(archive/domain/'privkey2.pem'),0o640)
                            self.assertEqual((archive/domain/'privkey2.pem').stat().st_gid,gid)
                        if attack=='absolute':
                            for domain in ('dawnbringer.net','techshift.eu'):
                                self.assertEqual(os.readlink(live/domain/'privkey.pem'),str(archive/domain/'privkey2.pem'))
                    else:
                        with self.assertRaises((ValueError,OSError)):ns['run'](root,owner,gid,False)
                        self.assertEqual(mode(first/'privkey1.pem'),0o644)
                        self.assertEqual(mode(first/'privkey2.pem'),0o644)
                self.assertEqual(mode(unrelated),0o644)

    def test_embedded_exact_public_helper(self):
        raw=SOURCE.split("cat > install-edge.py <<'EDGE_PUBLIC_HELPER'\n",1)[1].split("EDGE_PUBLIC_HELPER\n",1)[0].encode()
        self.assertEqual(raw,pathlib.Path(__file__).with_name('install-edge.py').read_bytes())
        self.assertEqual(M.sha(raw),M.HELPER_PIN)
        ns={'__name__':'embedded_helper'};exec(compile(raw,'install-edge.py','exec'),ns)
        self.assertEqual(ns['FILES'],{'install-edge.py','edge/controller.py','edge/decisions.json','edge/ownership.json','edge/release.py','edge/retired.json','edge/runtime.py','edge/sites.py','edge/transaction.py','install_integration.py','update.py','update_contract.py','dawn-edge-production.service','dawn-edge-production.timer'})
    def test_shell_exact_mode_argument_admission(self):
        import subprocess
        part=SOURCE.split("mode_selector=()\n",1)[1].split("if (( EUID != 0 ))",1)[0]
        code='die() { exit 7; }\nmode_selector=()\n'+part+'printf "%s" "${mode_selector[@]}"'
        for args,expected in (([],b''),(['--normal'],b'--normal'),(['--strict'],b'--strict'),(['--verbose'],b'--verbose'),(['--debug'],b'--debug'),(['--strict','--debug'],b'--strict--debug'),(['--debug','--normal'],b'--debug--normal'),(['--verbose','--strict'],b'--verbose--strict')):
            q=subprocess.run(['/bin/bash','-c',code,'fixture',*args],capture_output=True,check=True)
            self.assertEqual(q.stdout,expected)
        for args in (['--nor'],['--strict=true'],[''],['host.invalid'],['--strict','--normal'],['--normal','--normal'],['--','--strict'],['--verbose','--debug'],['--debug','--debug'],['--verb'],['--normal','--verbose','--debug']):
            q=subprocess.run(['/bin/bash','-c',code,'fixture',*args],capture_output=True)
            self.assertEqual(q.returncode,7)
        self.assertIn('mode_selector_commissioned=true',SOURCE)
        self.assertIn('install-edge.py "$work/private.tar.gz" "$pin" "$carrier" "${mode_selector[@]}"',SOURCE)
        self.assertLess(SOURCE.index('mode_selector_commissioned=true'),SOURCE.index('if (( EUID != 0 ))'))
    def test_shell_external_embedded_helper_checksum_actual(self):
        import subprocess,tempfile
        raw=SOURCE.split("cat > install-edge.py <<'EDGE_PUBLIC_HELPER'\n",1)[1].split("EDGE_PUBLIC_HELPER\n",1)[0].encode()
        lines=[line for line in SOURCE.splitlines() if line.startswith('echo ') and '  install-edge.py' in line and 'sha256sum --strict -c -' in line]
        self.assertEqual(len(lines),1);self.assertIn(M.sha(raw),lines[0])
        with tempfile.TemporaryDirectory() as work:
            target=pathlib.Path(work)/'install-edge.py';target.write_bytes(raw)
            invoke=lambda line:subprocess.run(['/bin/bash','-e','-c',line],cwd=work,capture_output=True,text=True,timeout=5)
            self.assertEqual(invoke(lines[0]).returncode,0)
            old='4f8734c8fa401ee3b3c71bdf4b5f8c3f74f51fb11a0685c3a7e2b701e7f9a787'
            self.assertNotEqual(invoke(lines[0].replace(M.sha(raw),old)).returncode,0)
            target.write_bytes(raw+b' ');self.assertNotEqual(invoke(lines[0]).returncode,0)
    def test_lineage_diagnostic_metadata_only_predicates(self):
        import os,stat,tempfile
        from pathlib import Path
        source=Path(__file__).with_name('edge-lineage-check.sh').read_text()
        code=source.split("<<'PYTHON'\n",1)[1].split('\nPYTHON\n',1)[0]
        N={'__name__':'fixture'};exec(compile(code,'lineage-check','exec'),N)
        for attack,expected in [('valid',None),('archive-extra',('ARCHIVE_NAMES','FILE_SET')),('missing-live',('LIVE_NAMES','FILE_SET')),('wrong-link',('CHAIN','LINK_TARGET')),('recipient',('CERT','RECIPIENT_READ')),('private',('PRIVKEY','KEY_WORLD')),('hardlink',('ARCHIVE_PRIVKEY','NLINK')),('empty',('ARCHIVE_CERT','SIZE')),('parent-acl',('ARCHIVE_DIR','ACL_CAP')),('archive-mode',('ARCHIVE_DIR','WRITE_MODE'))]:
            with self.subTest(attack=attack),tempfile.TemporaryDirectory() as work:
                root=Path(work)/'letsencrypt';root.mkdir(mode=0o700)
                live=root/'live';archive=root/'archive';live.mkdir(mode=0o700);archive.mkdir(mode=0o700)
                owner=os.geteuid()
                for domain in N['LINEAGES']:
                    l=live/domain;a=archive/domain;l.mkdir(mode=0o755);a.mkdir(mode=0o755)
                    for kind in N['LEAVES']:
                        file=a/(kind+'1.pem');file.write_bytes(b'not-key');file.chmod(0o644 if kind!='privkey' else 0o640)
                        # Ordinary test process may not set group 33; fixture mock below models
                        # recipient GID only for private leaves, never contents.
                        link=l/(kind+'.pem');link.symlink_to('../../archive/'+domain+'/'+kind+'1.pem')
                for domain in ('dawnbringer.net','techshift.eu'):
                    link=live/domain/'privkey.pem';link.unlink();link.symlink_to(archive/domain/'privkey1.pem')
                domain=N['LINEAGES'][-1];l=live/domain;a=archive/domain
                if attack=='archive-extra':(a/'README').write_bytes(b'x')
                if attack=='missing-live':(l/'chain.pem').unlink()
                if attack=='wrong-link':(l/'chain.pem').unlink();(l/'chain.pem').symlink_to(archive/'dawnbringer.net'/'chain1.pem')
                if attack=='recipient':(a/'cert1.pem').chmod(0o600)
                if attack=='private':(a/'privkey1.pem').chmod(0o644)
                if attack=='hardlink':os.link(a/'privkey1.pem',root/'hardlink')
                if attack=='empty':(a/'cert1.pem').write_bytes(b'')
                if attack=='archive-mode':a.chmod(0o775)
                original=Path.lstat;original_xattrs=os.listxattr
                def metadata(path):
                    if path in root.parents:return original(root)
                    st=original(path)
                    if stat.S_ISREG(st.st_mode) and path.name.startswith('privkey'):
                        # Test only: preserve metadata fields essential for checks, bind group.
                        fields=list(st);fields[5]=33;return os.stat_result(fields)
                    return st
                def xattrs(path,*args,**kwargs):
                    if attack=='parent-acl' and path==a:return ['system.posix_acl_default']
                    return original_xattrs(path,*args,**kwargs)
                with patch.object(Path,'lstat',metadata),patch.object(os,'listxattr',xattrs),patch('builtins.open',side_effect=AssertionError('file open forbidden')),patch.object(Path,'open',side_effect=AssertionError('file open forbidden')):
                    result=N['inspect'](root,owner)
                if expected is None:self.assertFalse(any(c for row in result.values() for c in row.values()))
                else:self.assertIn(expected[1],result[domain][expected[0]])

    def test_lineage_diagnostic_runtime_missing_and_unsafe_metadata(self):
        import os,stat,tempfile
        from pathlib import Path
        source=Path(__file__).with_name('edge-lineage-check.sh').read_text()
        code=source.split("<<'PYTHON'\n",1)[1].split('\nPYTHON\n',1)[0]
        N={'__name__':'fixture'};exec(compile(code,'lineage-check','exec'),N)
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'dawn-edge';root.mkdir(mode=0o700);owner=os.geteuid()
            original=Path.lstat
            def metadata(path):
                return original(root) if path in root.parents else original(path)
            with patch.object(Path,'lstat',metadata),patch('builtins.open',side_effect=AssertionError('file open forbidden')),patch.object(Path,'open',side_effect=AssertionError('file open forbidden')):
                count,row=N['runtime_metadata'](root,owner);self.assertEqual(count,0);self.assertFalse(any(row.values()))
                cand=root/('runtime-'+'a'*64);cand.mkdir(mode=0o700)
                (cand/'public-candidate').mkdir(mode=0o755)
                count,row=N['runtime_metadata'](root,owner);self.assertEqual(count,1);self.assertIn('METADATA',row['PRIVATE_DIR'])
                (cand/'runtime-private').mkdir(mode=0o750)
                count,row=N['runtime_metadata'](root,owner);self.assertFalse(any(row.values()))
                (cand/'runtime-private').chmod(0o770)
                count,row=N['runtime_metadata'](root,owner);self.assertIn('WRITE_MODE',row['PRIVATE_DIR'])

    def test_shell_guard_order(self):
        self.assertLess(SOURCE.index('bootstrap.py "$carrier"'),SOURCE.index('install-edge.py "$work/private.tar.gz"'))
        self.assertEqual(SOURCE.count('bootstrap.py "$carrier"'),1)
        self.assertEqual(SOURCE.count('install-edge.py "$work/private.tar.gz"'),1)
        for term in ('Type START','manually stop','systemctl stop','iptables','install-edge.py check','seed-path'):
            self.assertNotIn(term,SOURCE)
    def test_only_missing_credential_prompt_and_pinned_archive(self):
        prompts=[line for line in SOURCE.splitlines() if 'read -r' in line]
        self.assertEqual(len(prompts),1)
        self.assertIn('GHCR read:packages token',prompts[0])
        self.assertIn("pin='"+M.ARCHIVE_PIN+"'",SOURCE)
        self.assertEqual(SOURCE.count('sha256sum --strict -c -'),4)
        self.assertNotIn('pin=$(sha256sum',SOURCE)
        self.assertLess(SOURCE.index("pin='"+M.ARCHIVE_PIN+"'"),SOURCE.index('install-edge.py "$work/private.tar.gz"'))
        self.assertLess(SOURCE.rindex('sha256sum --strict -c -'),SOURCE.index('install-edge.py "$work/private.tar.gz"'))
