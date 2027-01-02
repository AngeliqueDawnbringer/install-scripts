"""Held explicit cache-only acquisition for exact signed ordinary 057.1.

Not part of read-only receive-check. No service/container/timer/route,
mutable alias, registry write, key access beyond existing public verifier,
or feature commissioning. Literal disabled until independent admission.
"""
import json,subprocess
import normal_target as T
import runtime_adapter as L
from signed_authority import verify_key
from api_route_authority_v3 import API_POLICY
READY=False
def need(ok):
    if not ok:raise RuntimeError('API_NORMAL_CACHE_ONLY_HOLD')

def prefetch(raw,incumbent_order,guard,runner,clock):
    need(READY is True and T.READY is True)
    last=[0]
    def now():
        n=clock();need(type(n) is int and 0<n<=2**53-1 and n>=last[0]);last[0]=n;return n
    def signature(b,s):return verify_key(API_POLICY['key'],b,s)
    def evidence():
        guard();r,d,v=T.evidence(raw,signature,now());need(T.order(v['order'])>T.order(incumbent_order));guard();return r,d,v
    r,d,v=evidence()
    refs=(v['carrier_ref'],T.G+'api@'+v['api_manifest'],T.G+'broker@'+v['broker_manifest'])
    configs=(v['carrier_config'],v['api_config'],v['broker_config'])
    need(len(set(refs))==3)
    # Exact authorized existing local Docker context only; caller cannot
    # supply URL, tag, role name, env, shell string or command.
    def call(args,timeout):
        guard();p=runner(['/usr/bin/docker',*args],env=L.ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=timeout)
        need(type(p.stdout) is bytes and len(p.stdout)<=2097152);guard();return p.stdout
    def inspect(kind,ref):
        need(kind=='image' and ref in {*refs,*configs})
        rows=L.strict(call(['image','inspect',ref],60));need(type(rows) is list and len(rows)==1 and type(rows[0]) is dict);return rows[0]
    for ref,expected in zip(refs,configs):
        need(evidence()==(r,d,v))
        # Immutable pulls only. This explicit opt-in route never changes
        # registry pointers or decides a running role; no implicit rebuild.
        # Exact scoped digest inventory is authoritative only on successful
        # bounded Docker listing. An inspect/daemon/permission error never
        # authorizes a pull. No generic "not found" stderr inference.
        repo,digest=ref.rsplit('@',1)
        raw_rows=call(['image','ls','--digests','--no-trunc','--format','{{json .}}',repo],60)
        lines=raw_rows.splitlines();need(len(lines)<=128)
        matches=set()
        for line in lines:
            item=L.strict(line)
            need(type(item) is dict and item.get('Repository')==repo and type(item.get('Digest')) is str and (item['Digest']=='<none>' or T.digest(item['Digest'])) and T.digest(item.get('ID')))
            if item['Digest']==digest:matches.add(item['ID'])
        need(not matches or matches=={expected})
        if not matches:
            call(['pull',ref],300)
        image=inspect('image',ref)
        need(image['Id']==expected and type(image['RepoDigests']) is list and ref in image['RepoDigests'])
    result=T.resolve(raw,incumbent_order,inspect,signature,guard,now)
    need(evidence()==(r,d,v) and result['release']==v and result['activation_authorized'] is False and result['publication_authorized'] is False)
    guard()
    return {'schema':'api-normal-cache-only-v1','target_version':v['version'],'target_revision':v['revision'],'target_order':v['order'],'target_receipt_sha256':T.RECEIPT_SHA,'immutable_refs':list(refs),'read_only_receive_required':True,'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False,'timer_started':False}

def prepare(raw,initial_probe,guard,full_probe,runner,clock):
    need(READY is True and T.READY is True)
    first=initial_probe()
    need(first['schema']=='api-normal-cache-preflight-v1' and first['mode']=='NORMAL_UPGRADE' and first['activation_authorized'] is False and first['publication_authorized'] is False)
    def bound_guard():guard(first)
    bound_guard()
    cache=prefetch(raw,first['incumbent_order'],bound_guard,runner,clock)
    bound_guard()
    # Full authenticated old/Edge/current + signed local role target readback
    # under fresh canonical OFDs after network acquisition is mandatory.
    result=full_probe()
    need(result['schema']=='api-normal-stage-authority-v1' and result['mode']==first['mode'] and all(result[k]==first[k] for k in ('initial_state_sha256','mount_plan_sha256','source')) and result['target']['receipt_sha256']==T.RECEIPT_SHA and result['activation_authorized'] is False and result['publication_authorized'] is False and result['source_controller_applied'] is False)
    bound_guard()
    return result,cache
