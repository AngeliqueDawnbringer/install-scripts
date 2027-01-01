"""Exercise the local standards API, AMP template and staging verifier together.

Run only from trusted, reviewed checkouts. Intercept every browser request.
No PostgreSQL, worker credentials, live requests or service enrolment required.
"""
import argparse
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.parse import urlparse, parse_qs

def exercise(browser,folder,b,v,amp,n,state):
    BASE,MAP,API,DOMAIN=amp.BASE,amp.MAP,amp.API,amp.DOMAIN
    page=browser.new_page(viewport=dict(width=n,height=920),service_workers='block')
    url=BASE+MAP+'&report=standards'
    calls=[]
    def intercept(route):
        u=urlparse(route.request.url)
        if amp.runtime(route,u,folder):return
        if route.request.resource_type=='document' and route.request.url==url:
            return route.fulfill(path=folder/'standards.html',content_type='text/html')
        if u.hostname!=API:return route.abort()
        assert u.scheme=='https' and route.request.method=='GET'
        args=parse_qs(u.query,keep_blank_values=True)
        args.pop('__amp_source_origin',None)
        assert args=={'standards':['1']}
        assert u.path=='/v1/basic/amp/reports/dawnbringer.net'
        current=state if not calls else 'complete'
        env=dict(REQUEST_METHOD=route.request.method,PATH_INFO=u.path,QUERY_STRING=u.query,
                 HTTP_ORIGIN=route.request.headers.get('origin',''))
        db=Mock()
        db.call.return_value=[] if current=='empty' else [
              dict(checked='2026-12-22T21:32:17+00:00',domain=DOMAIN,dnssec='signed',
                   addresses='192.0.2.1 · 2001:db8::1',tlsa='absent')]
        db.map_snapshot.return_value={} if current=='empty' else dict(
            dmarc=dict(result='present',time='2026-12-21 12:00:00 UTC',
                       evidence=dict(id='00000000-0000-4000-8000-000000000001',count=1,
                                     stale=True,refresh='unavailable',policy='quarantine')),
            mx=dict(result='null MX',time='12:31:00 UTC'))
        if current=='partial':db.map_snapshot.side_effect=sqlite3.OperationalError()
        response=[]
        with patch.object(b.obs,'PG',True),patch.object(b.obs,'pgstore',db,create=True),patch.object(
                b.broker,'request',side_effect=AssertionError),patch.object(b.obs,'dns',side_effect=AssertionError):
            body=b.application(env,lambda status,h:response.append((status,dict(h))))[0]
        db.call.assert_called_once_with('published')
        db.map_snapshot.assert_called_once_with(DOMAIN)
        status,h=response[0]
        assert status=='200 OK' and h['Access-Control-Allow-Origin']==BASE
        assert h['Cache-Control']=={'empty':b.UNPUBLISHED_REPORT_CACHE,'partial':'no-store','complete':b.SAVED_REPORT_CACHE}[current]
        assert '00000000-0000' not in body.decode()
        def local(path,origin=v.SITE):
            if (origin,path)==(v.SITE,v.STANDARDS_PAGE):return (folder/'standards.html').read_text()
            assert (origin,path)==(v.API,v.STANDARDS_API)
            return body.decode()
        try:v.verify_standards(local)
        except ValueError:assert current!='complete'
        else:assert current=='complete'
        calls.append(current)
        return route.fulfill(body=body,headers=h)
    page.route('**/*',intercept)
    page.set_default_timeout(5000)
    try:
        page.goto(url,wait_until='domcontentloaded')
        panel=page.locator('#standards-report')
        panel.scroll_into_view_if_needed()
        panel.get_by_text(('0' if state=='empty' else '3')+' of 16',exact=True).wait_for()
        if state=='partial':
            assert 'Unavailable' in panel.locator('[data-check="dmarc"]').inner_text()
            assert panel.locator('[data-check="ipv6"] a').count()==1
        else:panel.get_by_text('no conclusive evidence',exact=False).wait_for()
        page.get_by_role('button',name='Refresh saved results').press('Enter')
        panel.get_by_text('5 of 16',exact=True).wait_for()
        assert 'Declines mail' in panel.locator('[data-check="mx"]').inner_text()
        assert 'Last known' in panel.locator('[data-check="dmarc"]').inner_text()
        assert calls==[state,'complete'],calls
        assert page.evaluate('document.documentElement.scrollWidth')==n
        print('pass browser/API/gate',n,state)
    finally:page.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api',type=Path,required=True,help='reviewed API checkout')
    parser.add_argument('--website',type=Path,required=True,help='reviewed website checkout')
    parser.add_argument('--fixtures',type=Path,required=True,help='standards.html and local AMP scripts')
    parser.add_argument('--chromium',required=True)
    opt=parser.parse_args()
    if not __debug__:parser.error('Assertions must be enabled')
    sys.path[:0]=[str(Path(__file__).resolve().parent),str(opt.api.resolve(strict=True)),
                  str((opt.website/'tests').resolve(strict=True))]
    import amp_browser as amp
    import basic as b
    import verify_release as v
    for module,expected in [(amp,opt.website/'tests/amp_browser.py'),(b,opt.api/'basic.py'),
                            (v,Path(__file__).with_name('verify_release.py'))]:
        assert Path(module.__file__).samefile(expected)
    with amp.sync_playwright() as pw:
        with pw.chromium.launch(executable_path=opt.chromium, chromium_sandbox=True) as browser:
            for n in (320,375,1280):
                for state in ('empty','partial'):exercise(browser,opt.fixtures,b,v,amp,n,state)

if __name__=='__main__':main()
