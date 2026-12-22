"""Offline cross-project test of cached verdicts, live links and isolated saved results.

Run as an ordinary user in a clean fixture environment. Provide website/tests and
the matching API checkout on PYTHONPATH. See README for the capture list.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import urlparse, parse_qs
from argparse import ArgumentParser
import json
import time
from amp_browser import API, BASE, DOMAIN, runtime, sync_playwright
from amp_integration import ANSWERS, EXPECTED, observe, broker, basic, check, validated_jobs


STAMP='2026-12-20 09:12:34 UTC'
SAVED={'mx':'Null MX','spf':'v=spf1 -all','dmarc':'2 records · review duplicates',
       'mta_sts':'No MTA-STS identifier found in DNS.','tls_rpt':'Reporting record found. Report delivery not checked.'}


def snapshot(domain):
    assert domain==DOMAIN
    rows={key:dict(time=STAMP,result=value,stale=True) for key,value in EXPECTED.items()}
    for key,prefix in [('spf',''),('dmarc','_dmarc.')]:
        evidence=observe.mail_evidence(key,ANSWERS[prefix+DOMAIN,'TXT'])
        rows[key]['evidence']=dict(evidence,id='00000000-0000-4000-8000-000000000001',stale=True,refresh='unavailable')
    return rows


def tour(browser, folder, width, stored):
    live='/tools/?domain='+DOMAIN+'&record='
    saved='/tools/services/?domain='+DOMAIN+'&saved='
    pages={'/tools/':'overview.html'}
    for key in EXPECTED:
        pages[live+key]='live-'+key+'.html'
        pages[saved+key]='saved-'+key+'.html'
    calls=[]
    page=browser.new_page(viewport=dict(width=width,height=660),service_workers='block')
    page.set_default_timeout(6500)

    def intercept(route):
        req=route.request
        u=urlparse(req.url)
        if runtime(route,u,folder):return
        if req.resource_type=='document' and req.url.startswith(BASE+'/'):
            return route.fulfill(path=folder/pages[req.url[len(BASE):]],content_type='text/html')
        if u.hostname!=API:return route.abort()
        key=u.path.split('/')[-2]
        assert req.method=='GET' and key in {*EXPECTED,'reports'}
        assert u.path=='/v1/basic/amp/'+key+'/'+DOMAIN
        query=parse_qs(u.query)
        query.pop('__amp_source_origin',None)
        if 'saved=' in page.url:
            assert key=='reports' and query==dict(routes=['mx'],policies=['1'],transport=['1'])
        else:
            assert not query, 'A cached result should never trigger another round'
        start=Mock()
        env=dict(REQUEST_METHOD='GET',PATH_INFO=u.path,QUERY_STRING=u.query,
                 HTTP_ORIGIN=req.headers.get('origin'))
        if stored and 'saved=' in page.url:
            # Exercise the actual API projection with a fixture at the storage
            # boundary. No PostgreSQL driver or connection is opened.
            with patch.object(observe,'pgstore',Mock(map_snapshot=snapshot),create=True), \
                    patch.object(observe,'PG',True), \
                    patch.object(basic,'comparisons',return_value=[{'empty':True}]):
                data=basic.application(env,start)
        else:
            data=basic.application(env,start)
        status,headers=start.call_args.args
        assert status=='200 OK'
        assert 'lease' not in json.loads(data[0])['items'][0]
        calls.append(key)
        return route.fulfill(body=data[0],headers=dict(headers))

    with TemporaryDirectory() as work, patch.object(observe,'ROOT',Path(work)), \
            patch.object(observe,'OUT',Path(work)), \
            patch.object(observe,'dns',side_effect=lambda n,k,*,public:ANSWERS[n,k]) as dns, \
            patch.object(broker,'time',Mock(wraps=time,sleep=lambda n:None)):
        try:
            assert not observe.PG and broker.queue_path().parent==Path(work)
            observe.main(['init'])
            broker.init()
            assert not broker.exchange('AA',[])['jobs']
            for key in EXPECTED:
                assert broker.request(DOMAIN,key)['result']=='Pending · refresh'
            jobs=validated_jobs(broker.exchange('AA',[]))
            assert {j['feature'] for j in jobs}==set(EXPECTED) and len(jobs)==5
            assert not broker.exchange('AA',[check(j) for j in jobs])['jobs']
            assert dns.call_count==5
            page.route('**/*',intercept)
            page.goto(BASE+'/tools/',wait_until='load')
            for key,value in EXPECTED.items():
                page.locator('#record'+key.replace('_','')+' [data-reading="'+value+'"]').wait_for()
            for key in EXPECTED:assert calls.count(key)==1
            page.locator('.record-link[href="'+live+'mx"]').click()
            for index,(key,value) in enumerate(EXPECTED.items()):
                if index:
                    page.locator('.saved-switch a[href="'+live+key+'"]').click()
                page.locator('#record'+key.replace('_','')+' [data-reading="'+value+'"]').wait_for()
                assert page.url==BASE+live+key
                assert page.evaluate('document.documentElement.scrollWidth')==width
                page.locator('.related-policy[href="'+saved+key+'"]').click()
                # SQLite stores a verdict only. A successful live answer must not
                # masquerade as a separately published historical observation.
                if stored:
                    page.locator('.saved-value small').wait_for()
                    panel=page.locator('.saved-value')
                    assert panel.locator('strong').inner_text()==SAVED[key]
                    assert 'Last known' in panel.inner_text() and STAMP in panel.inner_text()
                    assert 'reports@example.org' not in panel.inner_text()
                else:
                    page.locator('.saved-value .saved-empty').wait_for()
                assert page.url==BASE+saved+key
                assert page.evaluate('document.documentElement.scrollWidth')==width
                page.locator('.related-policy[href="'+live+key+'"]').click()
                page.locator('#record'+key.replace('_','')+' [data-reading="'+value+'"]').wait_for()
                assert calls.count(key)==3
            assert not broker.exchange('AA',[])['jobs']
            assert dns.call_count==5
            print('PASS',width,'dated' if stored else 'empty','five live → saved → live round trips, zero extra jobs',basic.SOURCE_ID)
        finally:
            page.close()


if __name__=='__main__':
    args=ArgumentParser(description=__doc__)
    args.add_argument('folder',type=Path)
    args.add_argument('--chromium')
    opt=args.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=opt.chromium)
        for width in (320,1280):
            for stored in (False,True):tour(browser,opt.folder,width,stored)
        browser.close()
