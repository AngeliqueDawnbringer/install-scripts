import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
class NormalReceiveHeld(unittest.TestCase):
    def test_exact_readonly_package(self):
        path=Path(__file__).with_name('install-app-route.sh')
        source=path.read_text()
        expected={'normal_receive.py': 'f0ce1390d2ce74721607e4e7517178f20cd134bc06b0a51e7cb7748023076b0e', 'normal_plan.py': '38a6dc891d4d569f78ec59e505055935f3777e31993c4d2cdf08719694a20223', 'normal_authority.py': 'de338cb1995a136800ed608277ddaefa7779f326b2b22e9ff6e59308499a5ea6', 'normal_apply.py': '195128bb9114e16446bfdf60fdeb461df72f9d58f552d728b20cac88867cbf33', 'normal_builder.py': '39375a0bdd830fce236a19a1175fdc96d37d7573d6d2a0b85c493a0e6e6515f7', 'normal_target.py': '9817d416aa992b5e1d2391e05eb3af139b0fc88c41e7d448468bceba63bb1bce', 'normal-entry.py': '5783b22af5ee482e0436af5ae036c079060d99a678ea0dc150aa74084b913ff4', 'normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'}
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
            # The exact outer handler captures invocation diagnostics before
            # authenticated adopter load_roll clobbers global sys.argv.
            def clobber_and_hold():
                entry.sys.argv=['candidate-roll.py','api','status']
                entry.CURRENT_STAGE='PAUSED_SOURCE_AND_LOCKS'
                raise FileNotFoundError('PRIVATE_SENTINEL')
            for flags in ([],['--verbose'],['--debug']):
                with self.subTest(flags=flags),patch.object(entry,'main',side_effect=clobber_and_hold),patch.object(entry.sys,'argv',[entry.__file__,*flags]),contextlib.redirect_stdout(io.StringIO()) as out,self.assertRaises(SystemExit) as failure:
                    entry.entrypoint()
                self.assertIn('HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS',str(failure.exception));self.assertNotIn('PRIVATE_SENTINEL',str(failure.exception))
                self.assertEqual(out.getvalue(), 'DEBUG API_NORMAL_RECEIVE FileNotFoundError\n' if flags==['--debug'] else '')
            entry.CURRENT_STAGE='ENTRY'
            # Exercise the actual run_verified custody seam using real
            # unpacked members, with only root-owned-file access mocked on
            # this disposable unprivileged fixture. V13 stale embedded pin
            # would reach this exact predicate and fail before any host read.
            trusted=types.SimpleNamespace(trusted_root_file=lambda p:p.read_bytes())
            self.assertEqual(set(entry.NORMAL_MEMBERS),set(expected)-{'normal-entry.py','normal-target-receipt.json'})
            self.assertEqual(entry.verify_normal_members(trusted,members),{n:(members/n).read_bytes() for n in entry.NORMAL_MEMBERS})
            self.assertIn(b'nfiles=verify_normal_members(base,normal)',raw)
            stale=dict(entry.NORMAL_MEMBERS)
            stale['normal_authority.py']='87a1770443b5f46043c9f1c4d2469d0861866a0089ee15c3c405c2bb24cd7a48'
            with patch.object(entry,'NORMAL_MEMBERS',stale),self.assertRaisesRegex(RuntimeError,'HOLD_API_FRESH_RECEIVE'):
                entry.verify_normal_members(trusted,members)
            for name in entry.NORMAL_MEMBERS:
                foreign=types.SimpleNamespace(trusted_root_file=lambda p:p.read_bytes()+b'x' if p.name==name else p.read_bytes())
                with self.subTest(member=name),self.assertRaisesRegex(RuntimeError,'HOLD_API_FRESH_RECEIVE'):
                    entry.verify_normal_members(foreign,members)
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
            def obs_stage(name):
                obs_stages.append(name)
                if current['fail']==name and name in ('OBSERVE_ACTIVE_MOUNTS','OBSERVE_RETAINED_MOUNTS'):raise RuntimeError('PRIVATE_SENTINEL')
            def event(name,value):
                current['seen'].append(name)
                if current['fail']==name:raise RuntimeError('PRIVATE_SENTINEL')
                return value
            state={'active':'blue','previous':'green','order':[2,1]};active={'slot':'blue'};retained={'slot':'green'}
            def signed(p):return event('OBSERVE_SIGNED_ACTIVE_JOBS' if p is active else 'OBSERVE_SIGNED_RETAINED_JOBS',({'run':2,'attempt':1},{'broker':{'Mounts':[{'Destination':'/socket'}]}},(True,True) if p is active and current['fail']!='OBSERVE_SIGNED_JOB_STATE' else (False,False),{}))
            def stable():return event(obs_stages[-1],None)
            def mounts(p):return event('OBSERVE_ACTIVE_MOUNTS' if p is active else 'OBSERVE_RETAINED_MOUNTS',{'broker':[{'Destination':'/socket'}]})
            def retained_fn(slot,s,**kw):return event('OBSERVE_ACTIVE_PROOF' if slot=='blue' else 'OBSERVE_RETAINED_PROOF',active if slot=='blue' else retained)
            env={'stage':obs_stage,'source_stable':stable,'N':types.SimpleNamespace(need=need),'fresh':types.SimpleNamespace(fresh_edge_identity=lambda a:'edge',PACKAGE='pkg'),'edge':'edge','adapter':types.SimpleNamespace(raw=canonical,strict=json.loads),'before':canonical(state),'ops':types.SimpleNamespace(read=lambda:event('OBSERVE_STATE_READ',state),pair=lambda:event('OBSERVE_EDGE_VECTOR',[{'api':'blue'}]),broker_snapshot=lambda:event('OBSERVE_SNAPSHOT_PIN',{'mounts':[]})),'retained_diagnostic':lambda builder,slot,state,**kw:retained_fn(slot,state,**kw),'builder':types.SimpleNamespace(retained=retained_fn,verify_active=lambda p:event('OBSERVE_ACTIVE_HEALTH',True)),'authority':types.SimpleNamespace(signed_observation=signed,enrollment_observation=lambda a,b,sa,sb:event('OBSERVE_ENROLLMENT_NAMESPACE',{'state':'not-commissioned'})),'R':types.SimpleNamespace(order=tuple),'expected':{k:'a'*64 for k in ('manifest_sha256','marker_sha256','water_sha256')},'expected_pair':[b'pair'],'sha':lambda x:hashlib.sha256(x).hexdigest(),'lock':lambda:None}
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
            # Exercise the exact normal retained candidate search with fixed fake
            # immutable labels and verifier results, preserving unique-match rules.
            from unittest.mock import patch
            import re
            signed_tree=ast.parse((members/'normal_authority.py').read_text())
            defs=[x for x in signed_tree.body if isinstance(x,ast.FunctionDef) and x.name=='retained_reason' or isinstance(x,ast.Assign) and any(isinstance(y,ast.Name) and y.id in ('SIGNED_REASONS','ROLE_NAMES','SIGNED_SAFE') for y in x.targets)]
            diag={};exec(compile(ast.Module(body=defs,type_ignores=[]),'fixture-signed-reason','exec'),diag)
            retained_node=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='retained_diagnostic')
            rn={'N':types.SimpleNamespace(need=need),'A':types.SimpleNamespace(retained_reason=diag['retained_reason']),'subprocess':subprocess,'base64':base64,'re':re,'sha':lambda x:hashlib.sha256(x).hexdigest(),'builder_strict':json.loads};exec(compile(ast.Module(body=[retained_node],type_ignores=[]),'fixture-retained','exec'),rn)
            roles=('public','broker','intake','review','notify','observer','issuer');name='repo/api-release';ids={role:str(i) for i,role in enumerate(roles)};before={'versions':{'green':'v'},'ids':{'green':['a','b']}}
            def label(version):return {'Id':'config','Config':{'Labels':{'net.dawn.release':base64.b64encode(json.dumps({'version':version,'images':['i','j'],'sha':'rev'}).encode()).decode()}}}
            ref1=name+'@sha256:'+'1'*64;ref2=name+'@sha256:'+'2'*64;images={ref1:label('v'),ref2:label('unrelated')};mode={'error':None,'jobs':(False,False),'names':ids}
            def rows(*args):return b'\n'.join(canonical({'Repository':name,'Digest':r.split('@')[1]}) for r in images)
            def verify(proof):
                if mode['error']:raise mode['error']
                return {},{},mode['jobs']
            builder=types.SimpleNamespace(_named=lambda slot:mode['names'],docker=rows,a=types.SimpleNamespace(inspect=lambda kind,ref:images[ref],carrier_inspect=lambda ref:images[ref],signed=verify))
            mods={'broker_mounts':types.SimpleNamespace(ROLES=roles),'api_route_authority_v3':types.SimpleNamespace(API_POLICY={'carrier':name})}
            with patch.dict(sys.modules,mods):
                check=lambda:rn['retained_diagnostic'](builder,'green',before)
                self.assertEqual(check()['carrier_ref'],ref1)
                mode['names']={}
                with self.assertRaisesRegex(RuntimeError,'RETAINED_NAMES_EMPTY'):check()
                mode['names']=ids;mode['error']=ValueError('HTTP not healthy')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_HTTP_HEALTH'):check()
                mode['error']=RuntimeError('API_NORMAL_PLAN_SIGNED_HTTP_HEALTH_BROKER')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_HTTP_HEALTH_BROKER'):check()
                mode['error']=RuntimeError('PRIVATE_SECRET_SENTINEL')
                with self.assertRaisesRegex(RuntimeError,'RETAINED_MATCHING_REJECTED'):check()
                mode['error']=subprocess.CalledProcessError(1,['private'])
                with self.assertRaisesRegex(RuntimeError,'RETAINED_MATCHING_IO'):check()
                mode['error']=None;mode['jobs']=(True,False)
                with self.assertRaisesRegex(RuntimeError,'RETAINED_SINGLETON_STATE'):check()
                mode['jobs']=(False,False);images[ref2]=label('v')
                with self.assertRaisesRegex(RuntimeError,'RETAINED_AMBIGUOUS_MATCH'):check()
                images[ref1]=label('other');images[ref2]=label('other')
                with self.assertRaisesRegex(RuntimeError,'RETAINED_NO_VERSION_MATCH'):check()
                # Actual active search uses identical immutable candidates but
                # requires both active singleton jobs. Typed reason enters
                # the exact outer entrypoint handler; no host or raw stderr.
                images[ref1]=label('v');images[ref2]=label('unrelated')
                before['versions']['blue']='v';before['ids']['blue']=['a','b']
                active_check=lambda:rn['retained_diagnostic'](builder,'blue',before,active=True)
                mode['jobs']=(True,True)
                self.assertEqual(active_check()['carrier_ref'],ref1)
                for jobs in ((False,False),(True,False),(False,True)):
                    mode['jobs']=jobs
                    with self.assertRaisesRegex(RuntimeError,'ACTIVE_SINGLETON_STATE'):active_check()
                mode['jobs']=(True,True);mode['error']=RuntimeError('API_NORMAL_PLAN_SIGNED_HTTP_HEALTH_PUBLIC')
                def active_hold():
                    entry.CURRENT_STAGE='OBSERVE_ACTIVE_PROOF'
                    active_check()
                for flags in ([],['--debug']):
                    with patch.object(entry,'main',side_effect=active_hold),patch.object(entry.sys,'argv',[entry.__file__,*flags]),contextlib.redirect_stdout(io.StringIO()) as out,self.assertRaises(SystemExit) as failure:
                        entry.entrypoint()
                    self.assertIn('stage=OBSERVE_ACTIVE_PROOF; reason=SIGNED_HTTP_HEALTH_PUBLIC',str(failure.exception));self.assertIn('no pull, apply, role or timer action',str(failure.exception))
                    self.assertEqual(out.getvalue(),'DEBUG API_NORMAL_RECEIVE RuntimeError\n' if flags else '')
                mode['error']=RuntimeError('PRIVATE_SECRET_SENTINEL')
                with patch.object(entry,'main',side_effect=active_hold),patch.object(entry.sys,'argv',[entry.__file__,'--debug']),contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit) as failure:entry.entrypoint()
                self.assertNotIn('PRIVATE_SECRET_SENTINEL',str(failure.exception));self.assertIn('reason=RETAINED_MATCHING_REJECTED',str(failure.exception))
                mode['error']=None
                images[ref2]=label('v')
                with self.assertRaisesRegex(RuntimeError,'ACTIVE_AMBIGUOUS_MATCH'):active_check()
                images[ref1]=label('other');images[ref2]=label('other')
                with self.assertRaisesRegex(RuntimeError,'ACTIVE_NO_VERSION_MATCH'):active_check()
                entry.CURRENT_STAGE='ENTRY'
            # Run the actual new normal-only signed wrapper with the legacy
            # verifier as an injected boundary; failure must not emit a proof.
            signed_node=next(x for x in signed_tree.body if isinstance(x,ast.FunctionDef) and x.name=='typed_signed')
            signed_ns={'N':types.SimpleNamespace(need=need),'time':types.SimpleNamespace(time=lambda:123)};signed_ns.update(diag);exec(compile(ast.Module(body=[signed_node],type_ignores=[]),'fixture-typed-signed','exec'),signed_ns)
            http=roles[:5];jobs_roles=roles[5:];root='/var/lib/dawn-api';proof={'slot':'green','carrier_ref':ref1,'roles':{role:{'container_id':role,'config':role+'-config'} for role in roles}}
            actual={role:{'State':{'Running':role in http,'Restarting':False,'Pid':1 if role in http else 0,'Health':{'Status':'healthy'}},'Mounts':[{'Type':'bind','Source':root+'/green/'+role,'Destination':'/socket','RW':True}] if role in http else []} for role in roles}
            options={'error':None,'inspect':None,'custody':False};calls=[]
            def inspected(kind,ref):
                calls.append((kind,ref))
                if options['inspect']==(kind,ref):raise RuntimeError('private')
                return actual[ref] if kind=='container' else {}
            def checked():
                if options['custody']:raise RuntimeError('private custody')
            def verifier(*args,**kwargs):
                self.assertEqual(args[5],123);self.assertEqual(kwargs,{'fresh':False,'jobs_running':False,'checkpoint_jobs':(False,False)})
                if options['error']:raise options['error']
                return {'verified':True}
            mod=types.SimpleNamespace(verify_api=verifier,verify_key=lambda *a:True);auth=types.SimpleNamespace(inspect=inspected,checked=checked)
            modules={'broker_mounts':types.SimpleNamespace(ROLES=roles,API_ROOT=root),'api_route_contract':types.SimpleNamespace(HTTP=http,JOBS=jobs_roles)}
            with patch.dict(sys.modules,modules):
                run=lambda:signed_ns['typed_signed'](auth,mod,proof)
                self.assertEqual(run()[0],{'verified':True});self.assertEqual(len(calls),15)
                options['error']=ValueError('HTTP not healthy');actual['broker']['State']['Health']['Status']='unhealthy'
                with self.assertRaisesRegex(RuntimeError,'SIGNED_HTTP_HEALTH_BROKER'):run()
                actual['broker']['State']['Health']['Status']='healthy';options['error']=ValueError('release clock')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_CLOCK'):run()
                options['error']=ValueError('signature failed')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_SIGNATURE'):run()
                options['error']=None;options['inspect']=('container','broker')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_CONTAINER_INSPECT_BROKER'):run()
                options['inspect']=('container','review')
                with self.assertRaisesRegex(RuntimeError,'SIGNED_CONTAINER_INSPECT_REVIEW'):run()
                options['inspect']=None;actual['broker']['Mounts'][0]['Source']='/foreign'
                with self.assertRaisesRegex(RuntimeError,'SIGNED_SOCKET_MOUNT_BROKER'):run()
                actual['broker']['Mounts'][0]['Source']=root+'/green/broker';options['custody']=True
                with self.assertRaisesRegex(RuntimeError,'private custody'):run()
            # Actual normal-only enrollment observation method uses same
            # authenticated full signed rows and images, only re-inspects
            # exact two brokers; optional marker/identity remain mandatory.
            build=next(x for x in signed_tree.body if isinstance(x,ast.FunctionDef) and x.name=='build_authority')
            en={'N':types.SimpleNamespace(need=need),'deepcopy':copy.deepcopy,'hashlib':hashlib,'typed_signed':lambda *a,**k:(_ for _ in ()).throw(AssertionError('redundant signed read'))}
            namespace_calls=[];en['namespace_absence']=lambda pid:namespace_calls.append(pid) or ('namespace-path-absent',(pid,1,1))
            exec(compile(ast.Module(body=[build],type_ignores=[]),'fixture-enrollment','exec'),en)
            proofa={'slot':'blue','roles':{role:{'container_id':'blue-'+role,'config':role+'-config'} for role in roles}}
            proofb={'slot':'green','roles':{role:{'container_id':'green-'+role,'config':role+'-config'} for role in roles}}
            def observation(p):
                rows={role:{'Id':p['roles'][role]['container_id'],'Image':p['roles'][role]['config'],'State':{'Running':True,'Restarting':False,'Pid':11 if p is proofa else 12},'Mounts':[{'Type':'bind','Destination':'/socket','Source':root+'/'+p['slot']+'/'+role,'RW':True}]} for role in roles}
                return ({'run':2,'attempt':1},rows,(True,True) if p is proofa else (False,False),{role:{'Id':p['roles'][role]['config'],'Config':{'Labels':{}}} for role in roles})
            oa,ob=observation(proofa),observation(proofb);actual_brokers={x[1]['broker']['Id']:copy.deepcopy(x[1]['broker']) for x in (oa,ob)};reads=[]
            class Common:
                def checked(self):pass
                def docker(self,*args):raise AssertionError('unexpected docker read')
                def inspect(self,kind,ref):
                    reads.append((kind,ref));self_test.assertEqual(kind,'container');return actual_brokers[ref]
                def jobs(self,*a):pass
                exact_job=health=broker_stage_mounts=broker_capability=jobs
            self_test=self
            bm=types.SimpleNamespace(ROLES=roles,API_ROOT=root,NAMES=('decisions','issued','public','drone0-vault'),wanted=lambda:('/drone-enroll','/drone-vault'),path_ok=lambda s:type(s) is str and s.startswith('/'),overlap=lambda a,b:a==b or a.startswith(b+'/') or b.startswith(a+'/'))
            with patch.dict(sys.modules,{'broker_mounts':bm,'normal_builder':types.SimpleNamespace(normal_profile_from_observation=lambda *a:'legacy')}):
                auth=en['build_authority'](types.SimpleNamespace(Authority=Common),lambda *_:None,None)
                out=auth.enrollment_observation(proofa,proofb,oa,ob)
                self.assertEqual(out,{'state':'not-commissioned','active_marker':False,'retained_marker':False})
                self.assertEqual(reads,[('container','blue-broker')]*3+[('container','green-broker')]*3)
                self.assertEqual(namespace_calls,[11,11,12,12])
                changed=copy.deepcopy(oa);changed[1]['review']['Mounts'].append({'Type':'bind','Destination':'/drone-vault','Source':'/foreign'})
                with self.assertRaisesRegex(RuntimeError,'RESERVED_DESTINATION'):auth.enrollment_observation(proofa,proofb,changed,ob)
                actual_brokers['blue-broker']['State']['Pid']=99
                with self.assertRaisesRegex(RuntimeError,'ENROLLMENT_ACTIVE_BROKER_PROCESS'):auth.enrollment_observation(proofa,proofb,oa,ob)
                actual_brokers['blue-broker']['State']['Pid']=11
                # Complete rows, only outer list order may vary.
                extra={'Type':'bind','Destination':'/pg','Source':root+'/pg-socket','RW':False,'Propagation':'rprivate'}
                oa[1]['broker']['Mounts'].append(extra)
                actual_brokers['blue-broker']['Mounts']=list(reversed(copy.deepcopy(oa[1]['broker']['Mounts'])))
                self.assertEqual(auth.enrollment_observation(proofa,proofb,oa,ob),out)
                for key,value in [('RW',True),('RW',0),('Source','/foreign'),('Propagation','shared'),('Mode','ro')]:
                    actual_brokers['blue-broker']['Mounts']=list(reversed(copy.deepcopy(oa[1]['broker']['Mounts'])))
                    actual_brokers['blue-broker']['Mounts'][0][key]=value
                    with self.subTest(key=key,value=value),self.assertRaisesRegex(RuntimeError,'ENROLLMENT_ACTIVE_BROKER_MOUNTS'):auth.enrollment_observation(proofa,proofb,oa,ob)
                actual_brokers['blue-broker']['Mounts']=copy.deepcopy(oa[1]['broker']['Mounts'])*2
                with self.assertRaisesRegex(RuntimeError,'ENROLLMENT_ACTIVE_BROKER_MOUNTS'):auth.enrollment_observation(proofa,proofb,oa,ob)
                actual_brokers['blue-broker']['Mounts']=copy.deepcopy(oa[1]['broker']['Mounts'])
                actual_brokers['green-broker']['State']['Restarting']=True
                with self.assertRaisesRegex(RuntimeError,'ENROLLMENT_RETAINED_BROKER_RESTART'):auth.enrollment_observation(proofa,proofb,oa,ob)
                actual_brokers['green-broker']['State']['Restarting']=False
                for late,reason in [(('marker-absent',(11,1,1)),'NAMESPACE_CLASS'),(('namespace-path-absent',(11,2,1)),'PROCESS_IDENTITY')]:
                    with patch.dict(en,{'namespace_absence':__import__('unittest').mock.Mock(side_effect=[('namespace-path-absent',(11,1,1)),late])}):
                        with self.assertRaisesRegex(RuntimeError,'ENROLLMENT_ACTIVE_'+reason):auth.enrollment_observation(proofa,proofb,oa,ob)
                with patch.dict(en,{'namespace_absence':lambda _:need(False,'READINESS_NAMESPACE_PRESENT')}):
                    with self.assertRaisesRegex(RuntimeError,'READINESS_NAMESPACE_PRESENT'):auth.enrollment_observation(proofa,proofb,oa,ob)
            prof_tree=ast.parse((members/'normal_builder.py').read_text())
            prof_node=next(x for x in prof_tree.body if isinstance(x,ast.FunctionDef) and x.name=='normal_profile_from_observation')
            profile={'compose_blob':'known'};prof_calls=[]
            def consume(target,a,b,verify):
                self.assertEqual(verify(target,tuple(target['order'])),{'run':2,'attempt':1});return profile
            pn={'need':need,'P':types.SimpleNamespace(canon=canonical,consume=consume,verify_created=lambda p,role,row:prof_calls.append(role) or True,sha=lambda b:hashlib.sha256(b).hexdigest()),'T':types.SimpleNamespace(COMPOSE_BLOB='known')}
            exec(compile(ast.Module(body=[prof_node],type_ignores=[]),'fixture-normal-profile','exec'),pn)
            q=copy.deepcopy(proofa);q['revision']='a'*64
            for role in roles:q['roles'][role]['manifest']='sha256:'+'b'*64
            aimg=copy.deepcopy(oa[3]['public']);bimg=copy.deepcopy(oa[3]['broker']);f=lambda:pn['normal_profile_from_observation'](q,oa[0],oa[1],aimg,bimg)
            self.assertEqual(f(),'legacy');aimg['Config']['Labels']['net.dawn.broker-capability']='foreign'
            with self.assertRaisesRegex(RuntimeError,'INCUMBENT_FEATURE_CODE'):f()
            aimg['Config']['Labels']['net.dawn.broker-capability']=bimg['Config']['Labels']['net.dawn.broker-capability']='drone0-private-bootstrap-code-support-v1'
            self.assertEqual(f(),hashlib.sha256(canonical(profile)).hexdigest());self.assertEqual(prof_calls,list(roles))
            # Diagnostic details are exact enums only, never raw content.
            for exc,reason in [(RuntimeError('API_NORMAL_PLAN_FINAL_LAYOUT'),'FINAL_LAYOUT'),(RuntimeError('BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'),'BROKER_MOUNT_ACTUAL_MOUNT_MISMATCH'),(ValueError('API_FIRST_TARGET_SCOPE_HOLD'),'FIRST_TARGET_SCOPE_HOLD')]:
                self.assertIn('reason='+reason,entry.diagnostic(exc)[0])

    def test_actual_packed_active_composition(self):
        # Full unpack and real observe -> search -> typed signed -> verifier
        # on bounded synthetic Docker rows; no Docker socket or host reads.
        source=Path(__file__).with_name('install-app-route.sh').read_text()
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            root=Path(td);work=Path(wd);script=work/'fixture.sh'
            script.write_text(source.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\nunpack_api_normal_held "$1"\n')
            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
            subprocess.run(['/bin/bash',str(script),td],env=env,capture_output=True,check=True,timeout=30)
            fixture=work/'proof.py';fixture.write_text(ACTIVE_COMPOSE_FIXTURE)
            env['PYTHONPATH']=':'.join(str(root/n) for n in ('normal-receive','fresh-receive','candidate'))
            for flags in ([],['-O']):
                result=subprocess.run(['/usr/bin/python3','-B',*flags,str(fixture),td],env=env,capture_output=True,timeout=90)
                self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:])
                self.assertIn(b'CONTROLLED_CARRIER_COMPOSITION 18/18',result.stdout)

    def test_actual_packed_final_pair_and_lock_retry(self):
        # Actual full unpack, real canonical pair comparison and actual
        # disposable Linux flock; only fixture metadata/clock projected.
        source=Path(__file__).with_name('install-app-route.sh').read_text()
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            root=Path(td);work=Path(wd);script=work/'fixture.sh'
            script.write_text(source.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\nunpack_api_normal_held "$1"\n')
            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
            unpack=subprocess.run(['/bin/bash',str(script),td],env=env,capture_output=True,check=True,timeout=30)
            self.assertEqual(unpack.stdout,NATIVE_CLEAN_UNPACK_STDOUT);self.assertEqual(unpack.stderr,b'')
            fixture=work/'final-proof.py';fixture.write_text(FINAL_PAIR_LOCK_FIXTURE)
            env['PYTHONPATH']=':'.join(str(root/n) for n in ('normal-receive','fresh-receive','candidate'))
            for flags in ([],['-O']):
                result=subprocess.run(['/usr/bin/python3','-B',*flags,str(fixture),td],env=env,capture_output=True,timeout=90)
                self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:])
                self.assertIn(b'Ran 20 tests',result.stderr)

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

    def test_exact_native_result_shape(self):
        positive=subprocess.CompletedProcess([],1,NATIVE_CLEAN_STDOUT,NATIVE_CLEAN_STDERR)
        verify_native_entrypoint_result(positive)
        lines=positive.stdout.splitlines(keepends=True)
        for out,err,rc in [
            (positive.stdout.replace(b'VERIFIED_LOCAL_SOURCE_AND_TARGET',b'ENTRY'),positive.stderr,1),
            (positive.stdout,positive.stderr,0),
            (positive.stdout,positive.stderr.replace(b'PAUSED_SOURCE_OR_LOCKS',b'PACKAGE_CUSTODY'),1),
            (positive.stdout+b'PASS_API_NORMAL_READ_ONLY_RECEIVE',positive.stderr,1),
            (positive.stdout.replace(b'RuntimeError',b'PermissionError'),positive.stderr,1),
            (positive.stdout+b'API_NORMAL_RECEIVE_APP_LOCK_BUSY retry_in_seconds=10 remaining_seconds=300\n',positive.stderr,1),
            (positive.stdout+b'PRIVATE_RAW_SENTINEL\n',positive.stderr,1),
            (b''.join(lines[1:]),positive.stderr,1),
            (b''.join([lines[1],lines[0],*lines[2:]]),positive.stderr,1),
            (positive.stdout,positive.stderr+b'\n',1),
        ]:
            with self.assertRaises(RuntimeError):verify_native_entrypoint_result(subprocess.CompletedProcess([],rc,out,err))

ACTIVE_COMPOSE_FIXTURE=r"""

import ast,base64,contextlib,copy,hashlib,io,json,subprocess,sys,tempfile,types
from pathlib import Path
from unittest.mock import patch
import normal_receive as R,normal_authority as A,stage_builder as SB,signed_authority as SA
import api_route_authority_v3 as V,api_route_contract as AC,broker_mounts as B
root=Path(sys.argv[1]);members=root/'normal-receive'
import runtime_adapter as L
B0=types.ModuleType('actual_base');B0.__file__=str(root/'api-receive-check.py');exec(compile(Path(B0.__file__).read_bytes(),B0.__file__,'exec'),B0.__dict__)
receipt=json.loads((members/'normal-target-receipt.json').read_bytes());doc=json.loads(base64.b64decode(receipt['release_payload']))
car=receipt['carrier'];ref=car['name']+'@'+car['digest'];roles=tuple(AC.HTTP)+AC.JOBS
entry=types.ModuleType('fixture_outer');entry.__file__=str(members/'normal-entry.py');exec(compile(Path(entry.__file__).read_bytes(),entry.__file__,'exec'),entry.__dict__)
def need(ok):
 if not ok:raise RuntimeError('FIXTURE_ASSERTION')
raw=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
tree=ast.parse((members/'normal_receive.py').read_text())
observe=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='observe')
def scenario(active,variant):
 other='green' if active=='blue' else 'blue';version=doc['version'];ids={};containers={}
 ari,bri=receipt['roles'][:2];config=ari['config_id']
 need(config==bri['config_id'])
 image={'Id':config,'RepoDigests':[x['name']+'@'+x['digest'] for x in (ari,bri)],'Config':{'Labels':{'org.opencontainers.image.revision':doc['sha'],'org.opencontainers.image.source':'https://github.com/'+doc['repo']}}}
 carrier={'Id':car['config_id'],'RepoDigests':[ref],'Config':{'Labels':{'net.dawn.release':receipt['release_payload'],'net.dawn.signature':receipt['release_signature']}}}
 for slot in ('blue','green'):
  ids[slot]={}
  for i,role in enumerate(roles):
   cid=hashlib.sha256((slot+role).encode()).hexdigest();ids[slot][role]=cid
   run=role in AC.HTTP or slot==active;uid=V.ROLE_UID[role];gid=33 if role in AC.HTTP else uid
   command=['gunicorn','unix:/socket/http.sock',V.ROLE_APP[role]] if role in AC.HTTP else ['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]]
   containers[cid]={'Id':cid,'Image':config,'Name':'/'+AC.container_name(slot,role),'Config':{'Labels':{'net.dawn.slot':'api-'+slot},'User':f'{uid}:{gid}','Entrypoint':[],'Cmd':command},'State':{'Running':run,'Restarting':False,'Pid':100+i if run else 0,'Health':{'Status':'healthy'} if role in AC.HTTP else {},'Status':'running' if run else 'exited'},'Mounts':[{'Type':'bind','Source':B.API_ROOT+'/'+slot+'/'+role,'Destination':'/socket','RW':True}] if role in AC.HTTP else []}
 state={'active':active,'previous':other,'order':[doc['run'],doc['attempt']],'versions':{active:version,other:version},'ids':{active:[config,config],other:[config,config]}}
 if variant=='active_public_stopped':containers[ids[active]['public']]['State'].update(Running=False,Pid=0,Status='exited',Health={'Status':'unhealthy'})
 elif variant=='active_observer_stopped':containers[ids[active]['observer']]['State'].update(Running=False,Pid=0,Status='exited')
 elif variant=='active_broker_foreign_image':containers[ids[active]['broker']]['Image']='sha256:'+'1'*64
 elif variant=='active_broker_socket':containers[ids[active]['broker']]['Mounts'][0]['Source']='/foreign'
 elif variant=='active_no_version':state['versions'][active]='2027.01.01-001.1'
 elif variant=='active_signature':carrier['Config']['Labels']['net.dawn.signature']=base64.b64encode(b'0'*64).decode()
 elif variant=='retained_review_stopped':containers[ids[other]['review']]['State'].update(Running=False,Pid=0,Status='exited',Health={'Status':'unhealthy'})
 elif variant=='retained_issuer_running':containers[ids[other]['issuer']]['State'].update(Running=True,Pid=123,Status='running')
 events=[]
 def runner(args,**kw):
  need(args[0]=='/usr/bin/docker' and kw.get('env')==L.ENV and kw.get('check') is True and kw.get('stdout')==kw.get('stderr')==subprocess.PIPE and type(kw.get('timeout')) is int and kw['timeout']<=60)
  a=args[1:];events.append(tuple(a))
  if a[0]=='ps':
   name=a[-1].removeprefix('name=^/').removesuffix('$');hits=[cid for cid,row in containers.items() if row['Name']=='/'+name]
   out=('\n'.join(hits)+'\n').encode()
  elif a[:2]==['image','ls']:out=raw({'Repository':car['name'],'Digest':car['digest']})+b'\n'
  elif a[:2]==['container','inspect']:out=raw([containers[a[-1]]])
  elif a[:2]==['image','inspect']:out=raw([carrier if a[-1]==ref else image])
  else:raise RuntimeError('unexpected fixture operation')
  return types.SimpleNamespace(stdout=out,returncode=0)
 def verify(key,body,sig):
  need(key==V.API_POLICY['key'])
  with tempfile.TemporaryDirectory() as td:
   t=Path(td);(t/'der').write_bytes(base64.b64decode(receipt['signer_public_der']));(t/'body').write_bytes(body);(t/'sig').write_bytes(sig)
   p=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(t/'der'),'-in',str(t/'body'),'-sigfile',str(t/'sig')],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
   return p.returncode==0
 ops=types.SimpleNamespace(checked=lambda:None,read=lambda:copy.deepcopy(state),pair=lambda:[{'api':active}],broker_snapshot=lambda:{})
 checked_runner=B0.read_runner(runner,L.ENV)
 auth=A.build_authority(SA,lambda _:None,checked_runner)
 builder=SB.Builder(ops,auth,None,runner=checked_runner)
 # The only nonproof boundaries are synthetic source/Edge/vault namespace
 # and snapshot callbacks. Actual packed candidate search, typed signed,
 # role verifier, Ed25519 verification, IDs, mounts and jobs are real code.
 def stage(name):R.stage(name)
 env=vars(R).copy();env.update(stage=stage,source_stable=lambda:None,fresh=types.SimpleNamespace(fresh_edge_identity=lambda a:'edge',PACKAGE='pkg'),edge='edge',adapter=types.SimpleNamespace(raw=raw,strict=json.loads),before=raw(state),ops=ops,builder=builder,authority=auth,expected={k:'a'*64 for k in ('manifest_sha256','marker_sha256','water_sha256')},expected_pair=[b'pair'],lock=lambda:None)
 exec(compile(ast.Module(body=[observe],type_ignores=[]),'exact-packed-observe','exec'),env)
 with patch.object(SA,'verify_key',side_effect=verify),patch.object(A.time,'time',return_value=doc['time']+1),patch.object(auth,'enrollment_observation',return_value={'state':'not-commissioned'}):
  if variant=='good':
   with contextlib.redirect_stdout(io.StringIO()):result=env['observe']()
   need(result['active']['slot']==active and result['retained']['slot']==other and result['active_jobs']==[True,True] and result['retained_jobs']==[False,False])
   need(len([a for a in events if a[:2]==('image','ls')])==2)
  else:
   expected={'active_public_stopped':('OBSERVE_ACTIVE_PROOF','SIGNED_HTTP_HEALTH_PUBLIC'),'active_observer_stopped':('OBSERVE_ACTIVE_PROOF','ACTIVE_SINGLETON_STATE'),'active_broker_foreign_image':('OBSERVE_ACTIVE_PROOF','SIGNED_IMAGE_IDENTITY'),'active_broker_socket':('OBSERVE_ACTIVE_PROOF','SIGNED_SOCKET_MOUNT_BROKER'),'active_no_version':('OBSERVE_ACTIVE_PROOF','ACTIVE_NO_VERSION_MATCH'),'active_signature':('OBSERVE_ACTIVE_PROOF','SIGNED_SIGNATURE'),'retained_review_stopped':('OBSERVE_RETAINED_PROOF','SIGNED_HTTP_HEALTH_REVIEW'),'retained_issuer_running':('OBSERVE_RETAINED_PROOF','RETAINED_SINGLETON_STATE')}[variant]
   def main():
    entry.CURRENT_STAGE='VERIFIED_LOCAL_SOURCE_AND_TARGET';env['observe']()
   with patch.dict(sys.modules,{'normal_receive':R}),patch.object(entry,'main',side_effect=main),patch.object(sys,'argv',[entry.__file__,'--debug']),contextlib.redirect_stdout(io.StringIO()) as out:
    try:entry.entrypoint()
    except SystemExit as exc:
     msg=str(exc);need('stage='+expected[0]+'; reason='+expected[1] in msg and 'no pull, apply, role or timer action' in msg and 'PASS' not in msg and 'PRIVATE' not in msg)
    else:raise RuntimeError('unexpected proof')
   need('DEBUG API_NORMAL_RECEIVE RuntimeError' in out.getvalue() and 'PASS_API_NORMAL_READ_ONLY_RECEIVE' not in out.getvalue())
for active in ('blue','green'):
 for v in ('good','active_public_stopped','active_observer_stopped','active_broker_foreign_image','active_broker_socket','active_no_version','active_signature','retained_review_stopped','retained_issuer_running'):scenario(active,v)
print('CONTROLLED_CARRIER_COMPOSITION 18/18: actual packed read_runner, inspect, signed authority; synthetic daemon rows')
"""

FINAL_PAIR_LOCK_FIXTURE=r'''
import contextlib,io
import ast,copy,hashlib,json,sys,types,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
ROOT=Path(sys.argv.pop(1))/'normal-receive'
import api_route_contract as AC,api_adoption_gate as EG,runtime_adapter as L
def load(n,p):
 m=types.ModuleType(n);m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m
legacy=ROOT.parent/'api-receive-check.py'
B=load('fixture_base',legacy)
R=load('fixture_normal',ROOT/'normal_receive.py')
E=load('fixture_entry',ROOT/'normal-entry.py')
class FinalCases(unittest.TestCase):
 def setUp(self):
  self.vector={k:'blue' for k in EG.APPS}
  self.edge=(b'manifest',b'marker',b'water')
  self.pair=[self.vector]
  paths=AC.paths()
  for i in (1,2):
   meta={p:dict(host_dev=1,host_inode=100+j,bound_dev=1,bound_inode=100+j,uid=uid,gid=33,mode=0o750,resolved=p,acl_free=True,members=['http.sock'] if j%2 else [],stable=True) for j,(p,uid) in enumerate(paths.items())}
   self.pair.append(dict(carrier='sha256:'+str(i)*64,container_id=str(i+2)*64,vector=copy.deepcopy(self.vector),signed_mounts=AC.mount_contract(),actual_mounts=[dict(Type='bind',Source=p,Destination=p,RW=False,Propagation='rprivate') for p in paths],mount_metadata=meta,route_scope=list(EG.APPS),generation_sha256='5'*64))
  self.pair=tuple(self.pair);self.expected=[R.normal_pair_identity(B,L,self.pair)];self.trace=[]
  self.stage=[];self.actual=copy.deepcopy(self.pair);self.source=self.edge
  self.fresh=types.SimpleNamespace(fresh_edge_identity=lambda adapter:self.event('source',self.source))
  self.ops=types.SimpleNamespace(pair=lambda:self.event('child',self.actual))
  self.fail={}
 def event(self,key,value=None):
  self.trace.append(key)
  if key in self.fail:raise self.fail[key]
  return value
 def check(self):R.final_edge_reproof(B,L,self.fresh,self.edge,self.ops,self.expected,lambda:self.event('custody'),lambda:self.event('lock'))
 def test_current_v17_exact_compound_pass_and_same_read_order(self):
  # Exact historical V17 final expression and custody/fence callbacks.
  original=copy.deepcopy(self.actual)
  R.N.need(self.fresh.fresh_edge_identity(L)==self.edge and R.normal_pair_identity(B,L,self.ops.pair())==self.expected[0],'FINAL_PAIR');self.event('custody');self.event('lock')
  trace=self.trace.copy();self.trace.clear();self.check();self.assertEqual(self.trace,trace);self.assertEqual(self.actual,original)
  for role in self.actual[1:]:
   role['actual_mounts'].reverse();role['signed_mounts'].reverse()
   for row in role['mount_metadata'].values():row['members']=[] if row['members'] else ['http.sock']
  self.check()
 def test_full_identity_drift_not_relaxed(self):
  self.actual[1]['container_id']='9'*64
  with self.assertRaisesRegex(RuntimeError,'FINAL_PAIR'):self.check()
  self.actual=copy.deepcopy(self.pair)
  for role in self.actual[1:]:
   row=next(iter(role['mount_metadata'].values()));row['host_inode']+=10;row['bound_inode']+=10
  with self.assertRaisesRegex(RuntimeError,'FINAL_PAIR'):self.check()
  self.actual=copy.deepcopy(self.pair);self.actual[2]['generation_sha256']='8'*64
  with self.assertRaisesRegex(RuntimeError,'FINAL_EDGE_IDENTITY'):self.check()
 def test_every_final_boundary_holds_short_circuit(self):
  for key,reason,order in [('source','FINAL_EDGE_SOURCE_READ',['source']),('child','FINAL_EDGE_CHILD_PROOF',['source','child']),('custody','FINAL_SOURCE_CUSTODY',['source','child','custody']),('lock','FINAL_LOCK_CUSTODY',['source','child','custody','lock'])]:
   self.trace.clear();self.fail={key:RuntimeError('PRIVATE_SECRET')}
   with self.subTest(key=key),self.assertRaisesRegex(RuntimeError,reason) as exc:self.check()
   self.assertEqual(self.trace,order);self.assertNotIn('PRIVATE_SECRET',str(exc.exception));E.CURRENT_STAGE='FINAL_EDGE_PAIR';self.assertIn('reason='+reason,E.diagnostic(exc.exception)[0])
  self.trace.clear();self.fail={};self.source=(b'changed',*self.edge[1:])
  with self.assertRaisesRegex(RuntimeError,'FINAL_EDGE_SOURCE_DRIFT'):self.check()
  self.assertEqual(self.trace,['source'])
 def test_existing_typed_child_custody_reasons_retained(self):
  for key,reason in [('child','EDGE_CHILD_READ'),('child','EDGE_INVARIANT_DRIFT'),('child','EDGE_SOCKET_MEMBERS'),('custody','SOURCE_DRIFT')]:
   self.fail={key:RuntimeError('API_NORMAL_PLAN_'+reason)}
   with self.assertRaisesRegex(RuntimeError,reason):self.check()
 def test_actual_readonly_ops_pair_full_fence(self):
  trace=[]
  adapter=types.SimpleNamespace(raw=L.raw,strict=L.strict,ENV={},LOCKS=('a','b','c','d'))
  proxy=types.SimpleNamespace(pair_identity=B.pair_identity,read_runner=lambda *a:None,pair_read=lambda *a:(trace.append('actual_child_boundary') or self.actual))
  read,_=R.normal_readonly_adapters(proxy,adapter,None,None,None,{'source':'exact'},self.expected)
  self.ops=read((1,2,3,4),lambda x:None,None)
  self.check();self.assertEqual(trace,['actual_child_boundary'])
  self.actual[1]['container_id']='9'*64
  with self.assertRaisesRegex(RuntimeError,'EDGE_INVARIANT_DRIFT'):self.check()

 def test_actual_entrypoint_final_reason_no_raw_or_authority(self):
  for key,reason in (('source','FINAL_EDGE_SOURCE_READ'),('child','FINAL_EDGE_CHILD_PROOF'),('custody','FINAL_SOURCE_CUSTODY'),('lock','FINAL_LOCK_CUSTODY')):
   self.fail={key:RuntimeError('PRIVATE_SECRET')}
   def main():
    E.CURRENT_STAGE='FINAL_EDGE_PAIR';self.check()
   with patch.object(E,'main',side_effect=main),patch.object(E.sys,'argv',[E.__file__,'--debug']),contextlib.redirect_stdout(io.StringIO()) as out,self.assertRaises(SystemExit) as exc:E.entrypoint()
   msg=str(exc.exception);self.assertIn('stage=FINAL_EDGE_PAIR; reason='+reason,msg);self.assertIn('no pull, apply, role or timer action',msg);self.assertNotIn('PRIVATE_SECRET',msg);self.assertNotIn('PASS',out.getvalue());self.assertEqual(out.getvalue(),'DEBUG API_NORMAL_RECEIVE RuntimeError\n')

import os,errno,fcntl,stat,tempfile,types,unittest,contextlib,io
from pathlib import Path
from unittest.mock import patch
import runtime_adapter as L
class RootProjection:
 def __init__(self,st):
  for n in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,n,getattr(st,n))
  self.st_uid=self.st_gid=0
class P:
 def __init__(self,p):self.p=p
 def __str__(self):return str(self.p)
 def __fspath__(self):return str(self.p)
 @property
 def parent(self):return self.p.parent
 def lstat(self):return RootProjection(self.p.lstat())
class LockCases(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.paths=[P(Path(self.tmp.name)/str(i)) for i in range(4)]
  for p in self.paths:p.p.touch(mode=0o600)
  self.opened=[];self.closed=[];self.sleeps=[];self.now=0
  self.real_open=os.open;self.real_close=os.close
  def op(path,*args):
   fd=self.real_open(path,*args);self.opened.append(fd);return fd
  def close(fd):self.closed.append(fd);self.real_close(fd)
  self.os=types.SimpleNamespace(open=op,close=close,fstat=lambda fd:RootProjection(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK)
  self.adapter=types.SimpleNamespace(LOCKS=tuple(self.paths),os=self.os,stat=stat,fcntl=fcntl,dircheck=lambda p:None,identity=L.identity,need=L.need)
 def sleep(self,n):
  self.assertEqual(len(self.opened),len(self.closed))
  for fd in set(self.opened):
   with self.assertRaises(OSError):os.fstat(fd)
  self.sleeps.append(n);self.now+=n
 def test_actual_flock_busy_releases_all_before_retry(self):
  blocker=os.open(self.paths[2],os.O_RDWR);self.addCleanup(os.close,blocker);fcntl.flock(blocker,fcntl.LOCK_EX|fcntl.LOCK_NB)
  def release(n):self.sleep(n);fcntl.flock(blocker,fcntl.LOCK_UN)
  with patch.object(R.time,'monotonic',side_effect=lambda:self.now),patch.object(R.time,'sleep',side_effect=release),contextlib.redirect_stdout(io.StringIO()) as out:
   with R.normal_app_locks(self.adapter) as (fds,fence):self.assertEqual(len(fds),4);fence(tuple(map(str,self.paths)))
  self.assertEqual(self.sleeps,[10]);self.assertEqual(len(self.closed),7);self.assertIn('retry_in_seconds=10',out.getvalue())
 def test_bounded_busy_actual_and_no_leak(self):
  blocker=os.open(self.paths[1],os.O_RDWR);self.addCleanup(os.close,blocker);fcntl.flock(blocker,fcntl.LOCK_EX|fcntl.LOCK_NB)
  with patch.object(R.time,'monotonic',side_effect=lambda:self.now),patch.object(R.time,'sleep',side_effect=self.sleep),contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(RuntimeError,'APP_FLOCK_BUSY_TIMEOUT'):
   with R.normal_app_locks(self.adapter):self.fail('yield')
  self.assertEqual(sum(self.sleeps),300);self.assertEqual(self.sleeps,[10,20,30,40,50,60,70,20]);self.assertEqual(len(self.opened),len(self.closed))
 def test_open_eagain_not_flock_no_retry(self):
  self.os.open=lambda *a:(_ for _ in ()).throw(BlockingIOError(errno.EAGAIN,'private'))
  with patch.object(R.time,'sleep',side_effect=AssertionError('unexpected sleep')),self.assertRaisesRegex(RuntimeError,'APP_LOCK_ACQUISITION_CUSTODY'):
   with R.normal_app_locks(self.adapter):self.fail('yield')
 def test_postyield_busy_not_retried_and_fds_close(self):
  with patch.object(R.time,'sleep',side_effect=AssertionError('unexpected sleep')),self.assertRaisesRegex(BlockingIOError,'private'):
   with R.normal_app_locks(self.adapter):raise BlockingIOError(errno.EAGAIN,'private')
  self.assertEqual(len(self.opened),len(self.closed))
 def test_mode_drift_or_inode_swap_not_retried(self):
  self.paths[1].p.chmod(0o644)
  with patch.object(R.time,'sleep',side_effect=AssertionError('unexpected sleep')),self.assertRaisesRegex(RuntimeError,'APP_LOCK_ACQUISITION_CUSTODY'):
   with R.normal_app_locks(self.adapter):self.fail('yield')
  self.assertEqual(len(self.opened),len(self.closed))
 def test_busy_with_inode_drift_does_not_retry(self):
  real_flock=fcntl.flock
  def bad(fd,mode):
   if len(self.opened)==2:
    self.paths[0].p.rename(self.paths[0].p.with_suffix('.retained'));self.paths[0].p.touch(mode=0o600)
    raise BlockingIOError(errno.EAGAIN,'private')
   return real_flock(fd,mode)
  self.adapter.fcntl=types.SimpleNamespace(flock=bad,LOCK_EX=fcntl.LOCK_EX,LOCK_NB=fcntl.LOCK_NB)
  with patch.object(R.time,'sleep',side_effect=AssertionError('unexpected sleep')),self.assertRaisesRegex(RuntimeError,'APP_LOCK_ACQUISITION_CUSTODY'):
   with R.normal_app_locks(self.adapter):self.fail('yield')
  self.assertEqual(len(self.opened),len(self.closed))
 def test_postyield_fence_failure_is_typed_no_retry(self):
  with patch.object(R.time,'sleep',side_effect=AssertionError('unexpected sleep')),self.assertRaisesRegex(RuntimeError,'APP_LOCK_FENCE'):
   with R.normal_app_locks(self.adapter):
    self.paths[0].p.rename(self.paths[0].p.with_suffix('.retained'));self.paths[0].p.touch(mode=0o600)
  self.assertEqual(len(self.opened),len(self.closed))
 def test_busy_contender_renamed_during_sleep_never_enters_new_domain(self):
  path=self.paths[2].p;blocker=os.open(path,os.O_RDWR);self.addCleanup(os.close,blocker);fcntl.flock(blocker,fcntl.LOCK_EX|fcntl.LOCK_NB)
  initial_inode=os.fstat(blocker).st_ino
  def replace(n):
   self.sleep(n);path.rename(path.with_suffix('.retained'));path.touch(mode=0o600)
   self.assertNotEqual(path.stat().st_ino,initial_inode)
   # Retained original inode stays locked during the retry boundary.
   witness=os.open(path.with_suffix('.retained'),os.O_RDWR)
   try:
    with self.assertRaises(BlockingIOError):fcntl.flock(witness,fcntl.LOCK_EX|fcntl.LOCK_NB)
   finally:os.close(witness)
  with patch.object(R.time,'monotonic',side_effect=lambda:self.now),patch.object(R.time,'sleep',side_effect=replace),contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(RuntimeError,'APP_LOCK_ACQUISITION_CUSTODY'):
   with R.normal_app_locks(self.adapter):self.fail('yield new lock domain')
  self.assertEqual(self.sleeps,[10]);self.assertEqual(len(self.opened),3);self.assertEqual(len(self.opened),len(self.closed))
 def test_truncating_contender_same_inode_not_false_custody_failure(self):
  with R.normal_app_locks(self.adapter) as (fds,fence):
   path=self.paths[1];old=RootProjection(os.fstat(fds[1]));old_full=L.identity(old)
   # Actual losing legacy contender opens w/O_TRUNC before nonblocking
   # flock; no successful contender lock, same canonical root-owned inode.
   import time
   time.sleep(0.002)
   contender=os.open(path,os.O_RDWR|os.O_TRUNC)
   try:
    with self.assertRaises(BlockingIOError):fcntl.flock(contender,fcntl.LOCK_EX|fcntl.LOCK_NB)
    current=RootProjection(os.fstat(fds[1]))
    self.assertEqual(R.app_lock_identity(old),R.app_lock_identity(current))
    self.assertNotEqual(old_full,L.identity(current))
    fence(tuple(map(str,self.paths)))
   finally:os.close(contender)
  self.assertEqual(len(self.opened),len(self.closed))
 def test_same_inode_truncate_during_busy_retry_is_allowed(self):
  blocker=os.open(self.paths[2],os.O_RDWR);self.addCleanup(os.close,blocker);fcntl.flock(blocker,fcntl.LOCK_EX|fcntl.LOCK_NB)
  def release(n):
   self.sleep(n);q=os.open(self.paths[0],os.O_RDWR|os.O_TRUNC);os.close(q);fcntl.flock(blocker,fcntl.LOCK_UN)
  with patch.object(R.time,'monotonic',side_effect=lambda:self.now),patch.object(R.time,'sleep',side_effect=release),contextlib.redirect_stdout(io.StringIO()):
   with R.normal_app_locks(self.adapter) as (fds,fence):self.assertEqual(len(fds),4);fence(tuple(map(str,self.paths)))
  self.assertEqual(self.sleeps,[10]);self.assertEqual(len(self.opened),len(self.closed))
 def test_same_inode_permission_or_link_drift_still_denied(self):
  for change,restore in ((lambda p:p.chmod(0o644),lambda p:p.chmod(0o600)),(lambda p:os.link(p,p.with_suffix('.hardlink')),lambda p:p.with_suffix('.hardlink').unlink())):
   path=self.paths[1].p
   try:
    with self.assertRaisesRegex(RuntimeError,'APP_LOCK_FENCE'):
     with R.normal_app_locks(self.adapter):change(path)
   finally:restore(path)
  self.assertEqual(len(self.opened),len(self.closed))


"""Actual controlled carrier read and real disposable lock fence."""
import ast,base64,copy,fcntl,hashlib,json,os,subprocess,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import normal_authority as A
import signed_authority as SA
from api_route_authority_v3 import API_POLICY
REF=API_POLICY['carrier']+'@sha256:'+'1'*64
class CarrierCases(LockCases):
    # Only add these tests; previous kernel lock suite remains separate.
    def authority(self,runner,fence):
        return A.build_authority(SA,fence,B.read_runner(runner,L.ENV))
    def controlled(self,args,**kw):
        self.assertEqual(args,['/usr/bin/docker','image','inspect',REF])
        self.assertEqual(kw,dict(env=L.ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30))
    def test_controlled_inspect_truncating_contender_pass_and_real_replacement_hold(self):
        def runner(args,**kw):
            self.controlled(args,**kw)
            contender=os.open(self.paths[2],os.O_RDWR|os.O_TRUNC)
            try:
                with self.assertRaises(BlockingIOError):fcntl.flock(contender,fcntl.LOCK_EX|fcntl.LOCK_NB)
            finally:os.close(contender)
            return types.SimpleNamespace(stdout=b'[{"Config":{"Labels":{"net.dawn.release":"x"}}}]')
        with patch.object(SA,'LOCKS',tuple(self.paths)):
            with R.normal_app_locks(self.adapter) as (fds,fence):
                row=self.authority(runner,fence).carrier_inspect(REF)
                self.assertEqual(row['Config']['Labels']['net.dawn.release'],'x')
        def replaced(args,**kw):
            self.controlled(args,**kw);q=self.paths[0].p;q.rename(q.with_suffix('.retained'));q.touch(mode=0o600)
            return types.SimpleNamespace(stdout=b'[{}]')
        with patch.object(SA,'LOCKS',tuple(self.paths)),self.assertRaisesRegex(RuntimeError,'APP_LOCK_FENCE'):
            with R.normal_app_locks(self.adapter) as (fds,fence):
                with self.assertRaisesRegex(RuntimeError,'CARRIER_LOCK_AFTER'):self.authority(replaced,fence).carrier_inspect(REF)
    def test_fixed_inspect_stage_failures_and_safe_outer(self):
        modes=[('CARRIER_DOCKER_READ',subprocess.CalledProcessError(1,['private'],stderr=b'PRIVATE')),('CARRIER_DOCKER_OUTPUT',b''),('CARRIER_DOCKER_OUTPUT',b'x'*2097153),('CARRIER_JSON',b'[{"a":1,"a":2}]'),('CARRIER_SHAPE',b'[]'),('CARRIER_SHAPE',b'[null]')]
        with patch.object(SA,'LOCKS',tuple(self.paths)):
            with R.normal_app_locks(self.adapter) as (fds,fence):
                for reason,result in modes:
                    def runner(args,**kw):
                        self.controlled(args,**kw)
                        if isinstance(result,Exception):raise result
                        return types.SimpleNamespace(stdout=result)
                    with self.assertRaisesRegex(RuntimeError,reason) as exc:self.authority(runner,fence).carrier_inspect(REF)
                    E.CURRENT_STAGE='OBSERVE_ACTIVE_PROOF';msg,_=E.diagnostic(exc.exception);self.assertIn('reason='+reason,msg);self.assertNotIn('PRIVATE',msg)
                def no_call(*a,**kw):self.fail('daemon must not run')
                def bad_fence(*a):raise RuntimeError('private fence')
                with self.assertRaisesRegex(RuntimeError,'CARRIER_LOCK_BEFORE'):self.authority(no_call,bad_fence).carrier_inspect(REF)
    def test_search_absolute_controlled_ref_and_missing_labels(self):
        import stage_builder as SB
        from broker_mounts import ROLES
        state={'versions':{'blue':'known'},'ids':{'blue':['a','b']}}
        def runner(args,**kw):
            tail=args[1:];self.assertEqual(args[0],'/usr/bin/docker')
            if tail[0]=='ps':return types.SimpleNamespace(stdout=hashlib.sha256(tail[-1].encode()).hexdigest().encode()+b'\n')
            if tail[:2]==['image','ls']:return types.SimpleNamespace(stdout=json.dumps({'Repository':API_POLICY['carrier'],'Digest':'sha256:'+'1'*64}).encode()+b'\n')
            if tail[:2]==['image','inspect']:return types.SimpleNamespace(stdout=b'[{"Config":{}}]')
            self.fail('unexpected read')
        with patch.object(SA,'LOCKS',tuple(self.paths)):
            with R.normal_app_locks(self.adapter) as (fds,fence):
                checked=B.read_runner(runner,L.ENV);auth=A.build_authority(SA,fence,checked);builder=SB.Builder(types.SimpleNamespace(checked=lambda:None),auth,None,runner=checked)
                with self.assertRaisesRegex(RuntimeError,'CARRIER_LABELS'):R.retained_diagnostic(builder,'blue',state,active=True)


del LockCases
if __name__=="__main__":unittest.main()
'''


# Actual wrapper entrypoint, run only once in the existing hosted API Docker
# matrix after its existing fixture image has already been built.
NATIVE_CLEAN_SCRIPT=r"""
set -eu
test "$(id -u)" = 0
test ! -e /run/docker.sock && test ! -e /var/run/docker.sock
test ! -e /var/lib/dawn-rollout && test ! -e /var/lib/dawn-api
for path in /run/dawn-patch.lock /run/dawn-new.lock /run/dawn-api-bootstrap.lock /run/dawn-api-admin.lock; do
    test ! -e "$path" && test ! -L "$path"
done
umask 077
cat > /root/normal-receive-fixture.sh
exec /bin/bash /root/normal-receive-fixture.sh api --receive-check-normal --debug
"""
def native_entrypoint():
    import re
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise RuntimeError('NORMAL_ENTRY_FIXTURE_HOSTED_ONLY')
    env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
    ref='dawn-patch-api:tested'
    im=subprocess.run(['/usr/bin/docker','image','inspect','--format','{{.Id}}',ref],env=env,capture_output=True,check=True,timeout=15).stdout.decode('ascii').strip()
    if not re.fullmatch(r'sha256:[a-f0-9]{64}',im):
        raise RuntimeError('NORMAL_ENTRY_FIXTURE_IMAGE')
    body=Path(__file__).with_name('install-app-route.sh').read_bytes()
    result=subprocess.run(['/usr/bin/docker','run','--rm','-i','--pull=never','--network','none','--read-only','--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges','--tmpfs','/root:rw,nosuid,nodev,mode=0700,size=16m','--tmpfs','/run:rw,nosuid,nodev,mode=0755,size=1m','--tmpfs','/tmp:rw,nosuid,nodev,mode=1777,size=1m','--entrypoint','/bin/bash',im,'-c',NATIVE_CLEAN_SCRIPT],input=body,env=env,capture_output=True,timeout=90)
    verify_native_entrypoint_result(result)
    print('Actual isolated normal receive wrapper: package custody and embedded target binding passed; missing API locks correctly held')
# Exact deterministic checksum lines from actual unchanged four unpack
# functions, followed only by the clean-root stage and debug output.
NATIVE_CLEAN_UNPACK_STDOUT=b'adopt-controller.py: OK\napi-source-adopt.py: OK\ncandidate-roll.py: OK\ncandidate/SHA256SUMS: OK\ncandidate/api_adoption_gate.py: OK\ncandidate/api_route_authority_v3.py: OK\ncandidate/api_route_contract.py: OK\ncandidate/broker_inactive_stage.py: OK\ncandidate/broker_mounts.py: OK\ncandidate/canonical-roll.py: OK\ncandidate/controller.py: OK\ncandidate/controller_capability.py: OK\ncandidate/edge-checkpoint-reader.py: OK\ncandidate/edge-reader.py: OK\ncandidate/edge_checkpoint_reader.py: OK\ncandidate/fifth_scope.py: OK\ncandidate/release_anchor.py: OK\ncandidate/route_authority.py: OK\ncandidate/route_core_v3.py: OK\ncandidate/route_generation_v3.py: OK\ncandidate/route_handoff.py: OK\ncandidate/route_local.py: OK\ncandidate/route_local_v3.py: OK\ncandidate/route_mount_contract_v3.py: OK\ncandidate/route_runtime.py: OK\ncandidate/route_scope_migration.py: OK\ncandidate/route_store.py: OK\ncandidate/runtime.py: OK\ncandidate/runtime_adapter.py: OK\ncandidate/signed_authority.py: OK\ncandidate/stage_builder.py: OK\ncandidate/stage_transaction.py: OK\napi-receive-check.py: OK\ncombined-sequence.py: OK\ninstall-edge-source.py: OK\ncapacity_profile.py: OK\ncheck.py: OK\nfirst_target.py: OK\nreceipt.json: OK\nreceive_target.py: OK\nnormal_plan.py: OK\nnormal_authority.py: OK\nnormal_target.py: OK\nnormal_builder.py: OK\nnormal_receive.py: OK\nnormal_apply.py: OK\nnormal-entry.py: OK\nnormal-target-receipt.json: OK\n'
NATIVE_CLEAN_STDOUT=NATIVE_CLEAN_UNPACK_STDOUT+b'API_NORMAL_RECEIVE_STAGE FIXED_PACKAGE_CUSTODY\nAPI_NORMAL_RECEIVE_STAGE VERIFIED_LOCAL_SOURCE_AND_TARGET\nAPI_NORMAL_RECEIVE_STAGE PAUSED_SOURCE_AND_LOCKS\nDEBUG API_NORMAL_RECEIVE RuntimeError\n'
NATIVE_CLEAN_STDERR=b'HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason=APP_LOCK_ACQUISITION_CUSTODY; no pull, apply, role or timer action\n'
def verify_native_entrypoint_result(result):
    if result.returncode!=1 or result.stdout!=NATIVE_CLEAN_STDOUT or result.stderr!=NATIVE_CLEAN_STDERR:
        raise RuntimeError('NORMAL_ENTRY_FIXTURE_UNEXPECTED_RESULT')

if __name__=='__main__':unittest.main()
