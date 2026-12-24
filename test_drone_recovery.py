"""Offline recovery receipt tests. No Docker or host calls."""
import hashlib
import json
import os
import pathlib
import runpy
import socket
import tempfile
import unittest
from unittest.mock import patch

HERE=pathlib.Path(__file__).parent
ROOT='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
REVIEW='8355fa44918ec9406370febecb491e46e18dcae23ef523cdfee1cc0dd507f774'
OLD='c19b63bb2fcac6e712f788d6ef256f159261a2af0938e8baf866857cd721ad96'
NEW='fa6c07f8d0920cd934b1a3dc902bd30f9c14be832466570a4ced29649e88a6a8'
FP='d'*64
ORIGINAL=b'location = /exchange {\n    if ($ssl_client_verify != SUCCESS) { return 403; }\n    proxy_pass http://unix:/var/lib/dawn-api/sockets/broker/http.sock:/exchange;\n    proxy_cache off;\n}\n'
CONFIG=('location = /exchange {\n    if ($ssl_client_verify != SUCCESS) { return 403; }\n    error_page 418 = @dawn_drone;\n    if ($ssl_client_s_dn = "CN=dawn-'+FP[:16]+'") { return 418; }\n    proxy_pass http://unix:/var/lib/dawn-api/sockets/broker/http.sock:/exchange;\n    proxy_cache off;\n}\n\nlocation @dawn_drone {\n    if ($ssl_client_verify != SUCCESS) { return 403; }\n    proxy_pass http://unix:/var/lib/dawn-api/sockets/drone-standby/http.sock;\n    proxy_cache off;\n    proxy_buffering off;\n    proxy_max_temp_file_size 0;\n}\n').encode()
N='drone-standby-v1'
CUTOFF='1798250217'
CORE='a'*64; EXTRA='b'*64; CTL='e'*64; IMAGE='sha256:'+'c'*64
STAMP='2026-12-24T00:12:00Z'; NOW=1798250000
CORE_CHECKS={'/app/basic.py':'38ee4303065ea43f385773c3b694892ef6a5e2f8a6c85733586d65ab57fa5d87',
'/app/broker.py':'a612028b018fc057ae91e973f82b62891830524e9f9aa58518fa4745bb0005ff',
'/app/observe.py':'d3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc',
'/app/pgstore.py':'38c3f495dfb158fb0da85da0f7ff3d2899f311b141796b2f72ad8297c3d4221e'}
EXT_CHECKS={'/dawn-extension/standby.py':'1295d4eed7243f6e630cf4af317d61b4733aaca33e1e6af5d153c9a458c1b4ee',
'/dawn-extension/dawn_orders.py':'e2c0fe500601a67d2acf109980195f20184f850b4c14499a9eb7aac5bcba5cfc',
'/dawn-extension/release.json':'c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345'}

PERM_EXT={'/dawn-extension/prepare_order.py': 'bfe85a0719228c2e38775de9b9d96bd7433845a84250eaab3fcf9067fed3699c', '/dawn-extension/github-prep.json': 'e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14', '/dawn-extension/trigger_prepare.py': 'd75f6a3ce33cf7438753c755e26ed75dbe9915d52c085266f7826e55e784cb9f', '/dawn-extension/fleet_control.py': '29b56fc7b57c681c179f29a757ba9983b8089280bc3425006d8440dd8b4ae646', '/dawn-extension/fleet_admin.py': '24224b3cd4aa67a473aeb1c815ae0dd70eb6e50888ea0e6413910bd4d1ff42fd', '/dawn-extension/permanent-prep.json': '19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e', '/dawn-extension/fleet-release-v2.json': 'c65956f7fee9f194077177a9b77874a75fcadea3b10d242062b808ae44c118c6', '/dawn-extension/standby.py': '501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71'}

class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=pathlib.Path(self.tmp.name);self.dev=p/'dev';self.state=p/'state';self.conf=p/'conf'
        self.base=self.state/'drone-standby'
        self.sockdir=self.state/'sockets/drone-standby'
        for d in (self.dev,self.base,self.conf,self.state/'decisions',self.sockdir):d.mkdir(parents=True,mode=0o700)
        (self.sockdir/'http.sock').touch()
        self.old=dict(release=N,revision=ROOT,sha256=OLD,until=CUTOFF,started=NOW-100)
        self.write(self.dev/(N+'.attempt'),json.dumps(self.old).encode())
        self.oldbytes=(self.dev/(N+'.attempt')).read_bytes()
        h=hashlib.sha256(self.oldbytes).hexdigest();self.archive=self.dev/(N+'.failed-'+h+'.json')
        self.write(self.archive,self.oldbytes)
        self.start=dict(release=N+'-recovery',revision=ROOT,review=REVIEW,sha256=NEW,old_attempt_sha256=h,until=CUTOFF,started=NOW-60)
        self.write(self.dev/(N+'.recovery.attempt'),json.dumps(self.start).encode())
        self.done=dict(self.start,verified=NOW-10)
        self.write(self.dev/(N+'.recovery.done'),json.dumps(self.done).encode())
        for path,value in [(self.dev/'api-active',ROOT),(self.dev/'until',CUTOFF),(self.dev/'release-window',CUTOFF),
                           (self.base/'active',FP),(self.state/'decisions'/FP,'approve'),(self.base/'image',IMAGE),
                           (self.base/'activated.inc',CONFIG.decode()),(self.conf/'workers.inc',CONFIG.decode())]:
            self.write(path,value.encode())
        self.write(self.base/'original.inc',ORIGINAL)
        self.approval=dict(until=CUTOFF,catalog={N:[ROOT,'migrations/drone-standby-v1.sh',OLD], 'history-v1':['876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a','migrations/history.sh','685851089e658c1ca93bef3525bae164ed6f9a003b95d6138930242d013afb53']})
        self.write(self.dev/'migration-approval.json',json.dumps(self.approval).encode())
        self.override={}
        self.ext_checks=EXT_CHECKS.copy();self.ctl_checks={};self.backup_root=p/'backups';self.backup_root.mkdir()
        self.functions=[runpy.run_path(str(HERE/p))['drone_recovery_status'] for p in ('site.py','monitor.py')]
        for f in self.functions:f.__globals__['DRONE_RECOVERY_ORIGINAL_INC_SHA']=hashlib.sha256(ORIGINAL).hexdigest()
    def write(self,path,data):
        path.write_bytes(data);path.chmod(0o600)
    def cmd(self,*args):
        for k,v in self.override.items():
            if k in args:return v
        if args[:2]==('docker','ps'):return EXTRA if 'name=^/dawn-drone-standby$' in args else CTL if 'name=^/dawn-github-fleet-control$' in args else CORE
        if args[:2]==('docker','inspect') and 'DRONE_FP' in args[3]:return 'DRONE_FP='+FP
        if args[:2]==('docker','inspect'):return IMAGE+' true '+('healthy ' if args[-1]==CORE else '')+STAMP
        if args[:2]==('docker','exec'):
            checks=CORE_CHECKS if args[2]==CORE else self.ctl_checks if args[2]==CTL else self.ext_checks
            return '\n'.join(checks[p]+'  '+p for p in args[4:])
        if args[0]=='curl':return '403'
        raise AssertionError(args)
    def check(self,expected):
        # Actual files, modes and inode checks; emulate socket and root ownership
        # only because this offline test executes as the unprivileged CI user.
        original_stat=os.stat; original_fstat=os.fstat
        class RootStat:
            st_uid=0
            def __init__(self,result):self.result=result
            def __getattr__(self,key):return getattr(self.result,key)
        with patch('pathlib.Path.is_socket',lambda path:path.is_file()),patch('os.stat',side_effect=lambda *a,**k:RootStat(original_stat(*a,**k))),patch('os.fstat',side_effect=lambda *a,**k:RootStat(original_fstat(*a,**k))):
            for f in self.functions:self.assertEqual(f(self.dev,self.state,self.conf,self.cmd,now=NOW,pilot_backup_root=self.backup_root),expected)
    def test_valid(self):self.check('recovery_verified')
    def permanent(self):
        previous=(self.dev/(N+'.recovery.done')).read_bytes()
        v=dict(release='drone-permanent-v3',previous=hashlib.sha256(previous).hexdigest(),
               deadline=int(CUTOFF),started=NOW-8)
        self.write(self.dev/'drone-permanent-v3.attempt',json.dumps(v).encode())
        self.write(self.dev/'drone-permanent-v3.done',json.dumps(dict(v,verified=NOW-5)).encode())
        self.ext_checks.update(PERM_EXT)
    def test_permanent_verified(self):
        self.permanent();self.check('permanent_verified')
    def test_permanent_missing_done(self):
        self.permanent();(self.dev/'drone-permanent-v3.done').unlink();self.check('permanent_held')
    def test_permanent_bad_prior(self):
        self.permanent()
        p=self.dev/'drone-permanent-v3.done'
        v=json.loads(p.read_bytes());v['previous']='0'*64;self.write(p,json.dumps(v).encode())
        self.check('permanent_unconfirmed')
    def test_permanent_runtime_drift(self):
        self.permanent();self.ext_checks['/dawn-extension/fleet_control.py']='0'*64
        self.check('recovery_unconfirmed')

    def test_pilot_attempt_is_not_success(self):
        self.permanent();self.write(self.dev/'github-pilot-v1.attempt',b'{}');self.check('pilot_held')
    def test_pilot_receipt_without_permanent_denied(self):
        self.write(self.dev/'github-pilot-v1.done',b'{}');self.check('pilot_unconfirmed')
    def test_pilot_fabricated_receipt_denied(self):
        self.permanent();self.write(self.dev/'github-pilot-v1.attempt',b'{}');self.write(self.dev/'github-pilot-v1.done',b'{}');self.check('pilot_unconfirmed')
    def test_old_marker_held(self):
        (self.dev/(N+'.recovery.done')).unlink();self.check('recovery_held')
    def test_archive_mismatch(self):
        self.write(self.archive,b'{}');self.check('recovery_unconfirmed')
    def test_fabricated_original_done(self):
        self.write(self.dev/(N+'.done'),b'{}');self.check('recovery_unconfirmed')
    def test_bad_review_sha(self):
        self.done['review']='0'*64;self.write(self.dev/(N+'.recovery.done'),json.dumps(self.done).encode());self.check('recovery_unconfirmed')
    def test_bad_verified_time(self):
        self.done['verified']=int(CUTOFF);self.write(self.dev/(N+'.recovery.done'),json.dumps(self.done).encode());self.check('recovery_unconfirmed')
    def test_wrong_window(self):
        self.write(self.dev/'until',b'1798250218');self.check('recovery_unconfirmed')
    def test_wrong_active(self):
        self.write(self.dev/'api-active',b'0'*64);self.check('recovery_unconfirmed')
    def test_files_drift(self):
        self.override['sha256sum']='wrong';self.check('recovery_unconfirmed')
    def test_probe_wrong(self):
        self.override['curl']='200';self.check('recovery_unconfirmed')
    def test_bad_socket(self):
        (self.sockdir/'http.sock').unlink();self.check('recovery_unconfirmed')
    def test_policy_hold(self):
        self.write(self.dev/'policy-v1.attempt',b'hold');self.check('recovery_unconfirmed')
    def test_symlink_done(self):
        target=self.dev/(N+'.recovery.done');alt=self.dev/'alter';target.rename(alt);target.symlink_to(alt);self.check('recovery_unconfirmed')
    def test_catalogue_changed(self):
        self.approval['catalog'][N][2]='0'*64;self.write(self.dev/'migration-approval.json',json.dumps(self.approval).encode());self.check('recovery_unconfirmed')
    def test_revoked(self):
        self.write(self.state/'decisions'/FP,b'revoke');self.check('recovery_unconfirmed')
    def test_pending_revision(self):
        p=self.dev.parent/'dawn-patch';p.mkdir();self.write(p/'api.pending',b'pending');self.check('recovery_unconfirmed')
    def test_wrong_identity(self):
        self.write(self.base/'active',b'e'*64);self.check('recovery_unconfirmed')
    def test_original_config_drift(self):
        self.write(self.base/'original.inc',b'other');self.check('recovery_unconfirmed')
    def test_matching_but_wrong_config(self):
        self.write(self.base/'activated.inc',CONFIG+b'# modified');self.write(self.conf/'workers.inc',CONFIG+b'# modified');self.check('recovery_unconfirmed')
    def test_nginx_drift(self):
        self.write(self.conf/'workers.inc',b'other config');self.check('recovery_unconfirmed')

if __name__=='__main__':unittest.main()
