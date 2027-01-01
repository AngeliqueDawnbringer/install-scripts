import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
class NormalReceiveHeld(unittest.TestCase):
    def test_exact_readonly_package(self):
        path=Path(__file__).with_name('install-app-route.sh')
        source=path.read_text()
        expected={'normal_receive.py': '5d010c0db19a6e94a6d035bcbd8a1285415b30d6600952cc297bff6ef9ebe73b', 'normal_plan.py': '38a6dc891d4d569f78ec59e505055935f3777e31993c4d2cdf08719694a20223', 'normal_authority.py': 'f52355942c215ff310e68e87fc62787f82db691e2c284bb0b6e3611ce422dc81', 'normal_apply.py': '195128bb9114e16446bfdf60fdeb461df72f9d58f552d728b20cac88867cbf33', 'normal_builder.py': '4a7502f6ab5889433eec10e1aa702b2c9138f0b49ab83ce71b67004180e0dc9e', 'normal_target.py': '9817d416aa992b5e1d2391e05eb3af139b0fc88c41e7d448468bceba63bb1bce', 'normal-entry.py': '5507866cb6b01be9ffa8294220712615f7c21ef51f2a363c20d19cd24700f6fc', 'normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'}
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            script=Path(wd)/'fixture.sh'
            script.write_text(source.rsplit('main "$@"\n',1)[0]+'unpack_api_normal_held "$1"\n')
            run=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stderr)
            members=Path(td)/'normal-receive'
            self.assertEqual({p.name for p in members.iterdir()},set(expected))
            for n,h in expected.items(): self.assertEqual(hashlib.sha256((members/n).read_bytes()).hexdigest(),h)
            import json,base64
            receipt=json.loads((members/'normal-target-receipt.json').read_bytes())
            self.assertIsNone(receipt['production_pointer'])
            self.assertEqual(receipt['revision'],'dc5ba3db02c772ac649ffa6eabba26c70f185bc03a21c76ed31e0bc2cc819917')
            self.assertEqual((receipt['run'],receipt['attempt']),(53176195260,1))
            proof=Path(wd);(proof/'der').write_bytes(base64.b64decode(receipt['signer_public_der'],validate=True))
            self.assertEqual(hashlib.sha256((proof/'der').read_bytes()).hexdigest(),'71f1e4b38943570e3b75f833b7c8a0234c3103c9381f6a0fdad09b6af797b0da')
            (proof/'body').write_bytes(base64.b64decode(receipt['release_payload'],validate=True));(proof/'sig').write_bytes(base64.b64decode(receipt['release_signature'],validate=True))
            verify=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(proof/'der'),'-in',str(proof/'body'),'-sigfile',str(proof/'sig')],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
            self.assertEqual(verify.returncode,0)
            self.assertIn('normal_apply.py',expected)
            self.assertNotIn(b"load('normal_apply'",(members/'normal-entry.py').read_bytes())
            r=subprocess.run(['/usr/bin/python3','-I','-B',str(members/'normal-entry.py')],capture_output=True,timeout=10)
            self.assertEqual(r.returncode,1)
            self.assertIn(b'HOLD_API_NORMAL_ENTRY_AUTH; stage=ENTRY',r.stderr)
            import types,sys,io,contextlib
            from unittest.mock import patch
            entry=types.ModuleType('fixture_normal_entry');entry.__file__=str(members/'normal-entry.py')
            raw=(members/'normal-entry.py').read_bytes();exec(compile(raw,entry.__file__,'exec'),entry.__dict__)
            self.assertTrue(entry.READY)
            fixture=b'exact-fresh-test-bytes';fake=types.SimpleNamespace(trusted_root_file=lambda p:fixture)
            with patch.object(entry,'FRESH_CHECK_SHA',hashlib.sha256(fixture).hexdigest()):
                captured=entry.capture_fresh(fake,members)
                self.assertEqual(captured,fixture)
                fake.trusted_root_file=lambda p:b'foreign-swapped'
                with self.assertRaises(RuntimeError):entry.recheck_fresh(fake,members,captured)
            self.assertIn(b"fresh=load('api_normal_fresh_bootstrap',folder/'check.py',fresh_raw)",raw)
            v={'version':receipt['version'],'revision':receipt['revision'],'order':[receipt['run'],receipt['attempt']],'carrier_ref':receipt['carrier']['name']+'@'+receipt['carrier']['digest']}
            target={'release':v,'receipt_sha256':hashlib.sha256((members/'normal-target-receipt.json').read_bytes()).hexdigest(),'both_slots_adopted':False,'activation_authorized':False,'publication_authorized':False}
            result={'target':target,'mode':'NORMAL_UPGRADE','mount_plan_sha256':'a'*64,'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
            entry.SELF_RAW=raw;entry.SELF_SHA=hashlib.sha256(raw).hexdigest()
            calls=[]
            def fixture_verified(root,runner):
                calls.append(root);entry.stage('VERIFIED_LOCAL_SOURCE_AND_TARGET')
                return result
            with patch.object(entry,'run_verified',side_effect=fixture_verified),patch.object(entry.os,'geteuid',return_value=0),patch.object(entry.os,'umask'),patch.object(entry.os,'environ',{}),patch.object(entry.sys,'argv',[entry.__file__]),contextlib.redirect_stdout(io.StringIO()) as out:
                entry.main()
            self.assertEqual(calls,[Path(td)])
            report=json.loads(out.getvalue().splitlines()[-1]);self.assertEqual(report['target_revision'],receipt['revision']);self.assertEqual(report['target_order'],[receipt['run'],receipt['attempt']]);self.assertFalse(report['activation_authorized'])
            self.assertFalse(report['publication_authorized']);self.assertFalse(report['timer_started'])
            msg,_=entry.diagnostic(RuntimeError('SECRET_SENTINEL'));self.assertNotIn('SECRET_SENTINEL',msg)
            msg,_=entry.diagnostic(RuntimeError('API_NORMAL_PLAN_EDGE_INVARIANT_DRIFT'));self.assertIn('reason=EDGE_INVARIANT_DRIFT',msg)
            # Execute only the exact pure reproof functions with bounded
            # fixtures; no host imports or reads are needed for this seam.
            import ast,copy
            tree=ast.parse((members/'normal_receive.py').read_text())
            selected=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in ('same_final','final_reproof')]
            self.assertEqual(len(selected),2)
            stages=[];observations=[]
            def need(ok,reason):
                if not ok:raise RuntimeError('API_NORMAL_PLAN_'+reason)
            def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
            ns={'stage':stages.append,'N':types.SimpleNamespace(need=need,normal_observation=lambda o:o['snapshot']),'F':types.SimpleNamespace(raw=canonical)}
            exec(compile(ast.Module(body=selected,type_ignores=[]),'fixture-reproof','exec'),ns)
            fields=('state','active','retained','source','snapshot','active_mounts','retained_mounts','selected','active_jobs','retained_jobs','enrollment')
            initial={k:{'identity':k} for k in fields}
            def observe():observations.append(True);return copy.deepcopy(initial)
            ns['final_reproof'](initial,initial['snapshot'],observe)
            self.assertEqual(observations,[True]);self.assertEqual(stages,['FINAL_OBSERVATION_CAPTURE','FIRST_OBSERVE_REPROOF','NORMAL_LAYOUT_VALIDATION','NORMAL_LAYOUT_REPROOF'])
            for field in fields:
                changed=copy.deepcopy(initial);changed[field]={'foreign':True}
                with self.subTest(field=field),self.assertRaisesRegex(RuntimeError,'FINAL_'+field.upper()):ns['final_reproof'](initial,initial['snapshot'],lambda:changed)
            for field,key,old_value,new_value in [('active_mounts','uid',32001,32007),('retained_mounts','host_inode',41,42),('snapshot','User','32001:33','32007:33'),('state','active','blue','green'),('source','manifest_sha256','a'*64,'b'*64)]:
                original=copy.deepcopy(initial);original[field]={key:old_value};changed=copy.deepcopy(original);changed[field][key]=new_value
                with self.subTest(field=field,key=key),self.assertRaisesRegex(RuntimeError,'FINAL_'+field.upper()):ns['final_reproof'](original,original['snapshot'],lambda:changed)
            with self.assertRaisesRegex(RuntimeError,'FINAL_LAYOUT'):ns['final_reproof'](initial,{'foreign':True},observe)
            def invalid_layout(_):raise RuntimeError('BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH')
            ns['N'].normal_observation=invalid_layout
            with self.assertRaisesRegex(RuntimeError,'BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'):ns['final_reproof'](initial,initial['snapshot'],observe)
            # Execute the actual nested observation body against fake bounded
            # callbacks; each injected dependency failure must expose only
            # the correct typed phase, never the private exception message.
            observe_node=next(node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name=='observe')
            obs_stages=[];current={'fail':None,'seen':[]}
            def obs_stage(name):obs_stages.append(name)
            def event(name,value):
                current['seen'].append(name)
                if current['fail']==name:raise RuntimeError('PRIVATE_SENTINEL')
                return value
            state={'active':'blue','previous':'green','order':[2,1]};active={'slot':'blue'};retained={'slot':'green'}
            def signed(p):return event('OBSERVE_SIGNED_ACTIVE_JOBS' if p is active else 'OBSERVE_SIGNED_RETAINED_JOBS',({'run':2,'attempt':1},{},(True,True) if p is active and current['fail']!='OBSERVE_SIGNED_JOB_STATE' else (False,False)))
            def stable():return event(obs_stages[-1],None)
            def mounts(p):return event('OBSERVE_ACTIVE_MOUNTS' if p is active else 'OBSERVE_RETAINED_MOUNTS',{'broker':[{'Destination':'/socket'}]})
            def retained_fn(slot,s,**kw):return event('OBSERVE_ACTIVE_PROOF' if slot=='blue' else 'OBSERVE_RETAINED_PROOF',active if slot=='blue' else retained)
            env={'stage':obs_stage,'source_stable':stable,'N':types.SimpleNamespace(need=need),'fresh':types.SimpleNamespace(fresh_edge_identity=lambda a:'edge',PACKAGE='pkg'),'edge':'edge','adapter':types.SimpleNamespace(raw=canonical,strict=json.loads),'before':canonical(state),'ops':types.SimpleNamespace(read=lambda:event('OBSERVE_STATE_READ',state),pair=lambda:event('OBSERVE_EDGE_VECTOR',[{'api':'blue'}]),broker_snapshot=lambda:event('OBSERVE_SNAPSHOT_PIN',{'mounts':[]})),'builder':types.SimpleNamespace(retained=retained_fn,verify_active=lambda p:event('OBSERVE_ACTIVE_HEALTH',True)),'authority':types.SimpleNamespace(signed=signed,enrollment_absent=lambda a,b:event('OBSERVE_ENROLLMENT_NAMESPACE',{'state':'not-commissioned'}),broker_stage_mounts=mounts),'R':types.SimpleNamespace(order=tuple),'expected':{k:'a'*64 for k in ('manifest_sha256','marker_sha256','water_sha256')},'expected_pair':[b'pair'],'sha':lambda x:hashlib.sha256(x).hexdigest(),'lock':lambda:None}
            exec(compile(ast.Module(body=[observe_node],type_ignores=[]),'fixture-observe','exec'),env)
            good=env['observe']();self.assertEqual(good['state'],state)
            expected_stages=('OBSERVE_SOURCE_CUSTODY','OBSERVE_STATE_READ','OBSERVE_ACTIVE_PROOF','OBSERVE_RETAINED_PROOF','OBSERVE_ACTIVE_HEALTH','OBSERVE_SIGNED_ACTIVE_JOBS','OBSERVE_SIGNED_RETAINED_JOBS','OBSERVE_SIGNED_JOB_STATE','OBSERVE_EDGE_VECTOR','OBSERVE_SNAPSHOT_PIN','OBSERVE_ENROLLMENT_NAMESPACE','OBSERVE_ACTIVE_MOUNTS','OBSERVE_RETAINED_MOUNTS','OBSERVE_FINAL_CUSTODY')
            self.assertEqual(tuple(obs_stages),expected_stages)
            for phase in expected_stages:
                current['fail']=phase;obs_stages.clear()
                with self.subTest(phase=phase),self.assertRaisesRegex(RuntimeError,'API_NORMAL_PLAN_SIGNED_INCUMBENT' if phase=='OBSERVE_SIGNED_JOB_STATE' else 'PRIVATE_SENTINEL') as failure:env['observe']()
                self.assertEqual(obs_stages[-1],phase)
                with patch.object(entry,'CURRENT_STAGE',phase):
                    msg,_=entry.diagnostic(failure.exception);self.assertIn('stage='+phase,msg);self.assertNotIn('PRIVATE_SENTINEL',msg)
            with patch.object(entry,'CURRENT_STAGE','INITIAL_LAYOUT_VALIDATION'):
                msg,_=entry.diagnostic(RuntimeError('BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'));self.assertIn('stage=INITIAL_LAYOUT_VALIDATION',msg);self.assertIn('reason=BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH',msg)
            # Diagnostic details are exact enums only, never raw content.
            for exc,reason in [(RuntimeError('API_NORMAL_PLAN_FINAL_LAYOUT'),'FINAL_LAYOUT'),(RuntimeError('BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'),'BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'),(ValueError('API_FIRST_TARGET_SCOPE_HOLD'),'FIRST_TARGET_SCOPE_HOLD')]:
                self.assertIn('reason='+reason,entry.diagnostic(exc)[0])

    def test_selectors_hard_off(self):
        path=Path(__file__).with_name('install-app-route.sh')
        for action,msg in [('--apply-normal',b'HOLD_API_NORMAL_APPLY_NOT_COMMISSIONED')]:
            for args in [[],['--debug'],['--verbose']]:
                with self.subTest(action=action,args=args):
                    r=subprocess.run(['/bin/bash',str(path),'api',action,*args],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
                    self.assertEqual(r.returncode,1);self.assertEqual(r.stdout,b'');self.assertIn(msg,r.stderr)
        self.assertIn('api_normal_held() (\n    local ready=true',path.read_text())
        for args in [['--invalid'],['--debug','--verbose']]:
            r=subprocess.run(['/bin/bash',str(path),'api','--receive-check-normal',*args],capture_output=True,timeout=10)
            self.assertEqual(r.returncode,2)
if __name__=='__main__':unittest.main()
