"""Public read-only deployment check, independent of GitHub release state."""
from concurrent.futures import ThreadPoolExecutor
from urllib.request import HTTPRedirectHandler, build_opener
from html.parser import HTMLParser
import argparse
from functools import lru_cache
from urllib.error import HTTPError
import json
import re

SITE='https://new.dawnbringer.net'

API='https://api.dawnbringer.net/v1/basic/amp/'
MAP='reports/dawnbringer.net?routes=mx&policies=1&transport=1'
CHECKS=('mx','spf','dmarc','mta_sts','tls_rpt')

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def get(path,origin=SITE):
    try:
        response=build_opener(NoRedirect).open(origin+path,timeout=15)
    except HTTPError as exc:
        kind=(exc.headers or {}).get('Content-Type','').partition(';')[0].lower()
        try:
            prefix=exc.read(128) if exc.code==503 else b''
        finally:
            exc.close()
        # Log only the known route and an allowlisted format. No response bodies.
        fmt=' ('+kind+')' if kind in {'text/plain','text/html','application/json'} else ''
        if exc.code==503:
            known=prefix==(b'Site temporarily unavailable.' if origin==SITE else b'{}')
            fmt+=' [application format]' if known else ' [other response]'
        raise ValueError(f'HTTP {exc.code}{fmt} reading {origin}{path}') from None
    with response as reply:
        if reply.geturl()!=origin+path or reply.status!=200:raise ValueError('unexpected redirect or status')
        data=reply.read(2_000_001)
        if len(data)>2_000_000:raise ValueError('Oversized response')
        return data.decode()

class Lists(HTMLParser):
    def __init__(self,body):
        super().__init__()
        self.sources=[]
        self.links=[]
        self.canonical=[]
        self.switches=[]
        self.switch=None
        self.template_depth=0
        self.feed(body)
        self.close()

    def handle_starttag(self,tag,attrs):
        if tag=='template':self.template_depth+=1
        if tag=='nav' and 'saved-switch' in dict(attrs).get('class','').split() and not self.template_depth:
            self.switch=[]
            self.switches.append(self.switch)
        if tag=='a' and self.switch is not None and not self.template_depth:
            self.switch.append((dict(attrs).get('href'),dict(attrs).get('aria-current')))
        if tag=='link' and dict(attrs).get('rel')=='canonical':self.canonical.append(dict(attrs).get('href'))
        if tag=='a':self.links.append(dict(attrs).get('href',''))
        if tag=='amp-list':self.sources.append(dict(attrs).get('src',''))

    def handle_endtag(self,tag):
        if tag=='nav':self.switch=None
        if tag=='template':self.template_depth-=1

# Two known staging documents, one with an editorial cover and one with archive art.
# Never turn an arbitrary feed or document link into an HTTP request.
ARTICLE_PATHS=('/blog/14/linux-one-liners/','/blog/1113/getting-pqc-ready-on-linux/')

class ArticlePage(HTMLParser):
    def __init__(self,body):
        super().__init__()
        self.canonicals=[]
        self.images=[]
        self.urls=[]
        self.preloads=[]
        self.headings=[]
        self.links=[]
        self.feed(body)
        self.close()

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='link' and a.get('rel')=='canonical':self.canonicals.append(a.get('href'))
        if tag=='link' and a.get('rel')=='preload' and a.get('as')=='image':self.preloads.append(a.get('href'))
        if tag=='meta' and a.get('property')=='og:image':self.images.append(a.get('content'))
        if tag=='meta' and a.get('property')=='og:url':self.urls.append(a.get('content'))
        if tag in ('h2','h3') and (a.get('id') or '').startswith('body-'):self.headings.append(a['id'])
        if tag=='a' and 'permalink' in (a.get('class') or '').split():self.links.append(a.get('href'))

def verify_article_links(cards,fetch=get):
    covers={c['url']:c.get('cover') for c in cards}
    for path in ARTICLE_PATHS:
        if path not in covers:raise ValueError('Sample article moved. Review its numeric URL and slug.')
        page=ArticlePage(fetch(path))
        cover=covers[path]
        if (not cover or page.preloads!=[cover] or page.images!=[SITE+cover] or
            page.canonicals!=[SITE+path] or page.urls!=page.canonicals):
            raise ValueError('Article image or canonical mismatch at '+path)
        if (not page.links or len(set(page.links))!=len(page.links) or
            any(not isinstance(link,str) or not link.startswith(path+'#body-') or
                page.headings.count(link.partition('#')[2])!=1 for link in page.links)):
            raise ValueError('Invalid section permalink at '+path)
    print('Verified two staging article covers, canonicals and section links.')

def verify_details(fetch=get):
    # Fetch fixed website HTML paths only. Never traverse links or execute AMP.
    live='/tools/?domain=dawnbringer.net&record='
    root='/tools/services/?domain=dawnbringer.net'
    saved=root+'&saved='
    def check(path):
        page=Lists(fetch(path))
        prefix=live if path.startswith(live) else saved
        expected=[(prefix+k,'page' if prefix+k==path else None) for k in CHECKS]
        if page.switches!=[expected]:
            raise ValueError('Incorrect initial record navigation at '+path)
        sources=[API+MAP]
        if prefix==live:
            key=path[len(prefix):]
            base=API+key+'/dawnbringer.net'
            sources=[base,base+'?follow=1',base+'?follow=1&round=2',API+'reports/dawnbringer.net']
            if saved+key not in page.links:raise ValueError('Missing saved detail link for '+key)
        if sorted(page.sources)!=sorted(sources):
            raise ValueError('Unexpected AMP reads at '+path)
    paths=[root]+[prefix+k for prefix in (live,saved) for k in CHECKS]
    for path in paths:check(path)
    print('Verified initial navigation and AMP sources on the Service Map and ten detail pages.')

def verify_experience(fetch=get):
    from xml.etree import ElementTree
    route='/about/angelique/experience/'
    aliases=['/experience/','/about/experience/']
    paths=['/','/about/',route,*aliases,'/sitemap.xml']
    with ThreadPoolExecutor(max_workers=3) as pool:
        pages=dict(zip(paths,pool.map(fetch,paths)))
    for path in paths[:-1]:
        view=Lists(pages[path])
        if route not in view.links or any(alias in view.links for alias in aliases):
            raise ValueError('Experience navigation out of date at '+path)
        if path in aliases+[route] and (view.canonical!=[SITE+route] or '/about/' not in view.links
                or 'Networks and infrastructure' not in pages[path] or 'id="family"' in pages[path]):
            raise ValueError('Unexpected Experience page at '+path)
    locations=[e.text for e in ElementTree.fromstring(pages['/sitemap.xml']).iter() if e.tag.split('}')[-1]=='loc']
    if locations.count(SITE+route)!=1 or any(SITE+a in locations for a in aliases):
        raise ValueError('Unexpected Experience sitemap entries')
    print('Verified Experience canonical, both bookmarks, parent navigation and sitemap.')


STANDARDS_PAGE='/tools/services/?domain=dawnbringer.net&report=standards'
STANDARDS_API='reports/dawnbringer.net?standards=1'
STANDARDS_GROUPS={
    'Website':('ipv6','dnssec','headers','rpki'),
    'HTTPS and TLS':('certificate','protocols','negotiation','tlsa'),
    'Email':('mx','spf','dmarc','mta_sts','tls_rpt','dkim','smtp','mail_ipv6')}
STANDARDS_FIELDS={'ipv6':'Web%20addresses','dnssec':'DNSSEC','tlsa':'TLSA',
                  'mx':'MX','spf':'SPF','dmarc':'DMARC','mta_sts':'MTA-STS','tls_rpt':'TLS-RPT'}

def verify_standards(fetch=get):
    """Fixed paths only. Validate links as data, never issue a request to one."""
    from datetime import datetime
    def require(ok):
        if not ok:raise ValueError('Incompatible Internet standards report')
    page=fetch(STANDARDS_PAGE)
    parsed=Lists(page)
    require(parsed.sources==[API+STANDARDS_API] and
            '/tools/services/?domain=dawnbringer.net&{{link}}' in parsed.links and
            all(token in page for token in ('tap:standards-report.refresh','{{^standards}}',
                '{{#standards}}','{{#sections}}','{{#checks}}','{{checked}}','{{#stale}}')))
    envelope=json.loads(fetch(STANDARDS_API,API))
    require(isinstance(envelope,dict) and set(envelope)=={'items'})
    items=envelope['items']
    require(isinstance(items,list) and len(items)==1 and isinstance(items[0],dict) and set(items[0])=={'standards'})
    profile=items[0]['standards']
    counts=dict(total=0,known=0,review=0,historical=0)
    require(isinstance(profile,dict) and set(profile)=={'version','sections',*counts}
            and type(profile['version']) is int and profile['version']==1)
    groups=profile['sections']
    require(isinstance(groups,list) and len(groups)==len(STANDARDS_GROUPS))
    for group,(label,keys) in zip(groups,STANDARDS_GROUPS.items()):
        require(isinstance(group,dict) and set(group)=={'name','checks'} and group['name']==label)
        rows=group['checks']
        require(isinstance(rows,list) and len(rows)==len(keys))
        for key,row in zip(keys,rows):
            base={'key','label','detail','tone','result'}
            require(isinstance(row,dict) and set(row) in (base,base|{'checked','link','stale'}))
            require(row['key']==key and all(isinstance(row[k],str) and row[k].strip() for k in base))
            tone=row['tone']
            require(tone in ('observed','absent','review','unknown') and row['result']!='Unavailable')
            if 'checked' in row:
                require(key in STANDARDS_FIELDS and type(row['stale']) is bool)
                saved=key in CHECKS and row['link']=='saved='+key
                require(saved or row['link']=='field='+STANDARDS_FIELDS[key])
                stamp=row['checked']
                require(isinstance(stamp,str))
                short=saved and key in ('mx','mta_sts','tls_rpt') and not row['stale'] and len(stamp)==12
                fmt='%H:%M:%S UTC' if short else '%Y-%m-%d %H:%M:%S UTC'
                try:require(datetime.strptime(stamp,fmt).strftime(fmt)==stamp)
                except ValueError:raise ValueError('Missing or invalid evidence time') from None
            else:
                require(tone=='unknown')
            if key not in STANDARDS_FIELDS:require(row['result']=='Not tested')
            counts['total']+=1
            counts['known']+=tone!='unknown'
            counts['historical']+=bool(row.get('stale'))
            counts['review']+=tone=='review'
    require(all(type(profile[k]) is int and profile[k]==n for k,n in counts.items()))
    require(counts['known']>0)
    print('Internet standards ·',counts['known'],'of',counts['total'],'with evidence ·',counts['historical'],'last known')
    return counts

def verify_tools(fetch):
    # Parse markup only. Never request a worker lookup URL from a document.
    overview=Lists(fetch('/tools/')).sources
    expected=[API+'reports/dawnbringer.net']
    for key in CHECKS:
        url=API+key+'/dawnbringer.net'
        expected.extend([url,url+'?follow=1',url+'?follow=1&round=2'])
    if sorted(overview)!=sorted(expected):
        raise ValueError('Expected five checks with two bounded reads each and one report')
    page=fetch('/tools/services/?domain=dawnbringer.net')
    if Lists(page).sources!=[API+MAP] or 'comparison-ready' not in page:
        raise ValueError('Expected one saved Service Map read')

# Only fixed HTML paths, never follow document links or load their AMP data sources.
REPORTS={
    'tlsa':'No published TLSA assessment',
    'traceroute':'No published route',
    'reputation':'No published provider results',
}

def report_paths():
    for name in REPORTS:
        path='/tools/'+name+'/?domain=dawnbringer.net'
        yield name,path,path+'&example=1'

def verify_reports(fetch=get):
    for name,path,sample in report_paths():
        page=re.sub(r'<!--.*?-->','',fetch(path),flags=re.S)
        example=re.sub(r'<!--.*?-->','',fetch(sample),flags=re.S)
        report=Lists(page)
        demo=Lists(example)
        expected=API+'reports/dawnbringer.net'
        if name=='reputation' and report.sources==[API+MAP]:
            expected=API+MAP
            for key in ('spf','dmarc'):
                if '/tools/services/?domain=dawnbringer.net&saved='+key not in report.links:
                    raise ValueError('Missing saved sender detail link')
            if not all(token in page for token in ('{{#mailPolicy}}','{{#snapshotUnavailable}}','{{#stale}}')):
                raise ValueError('Missing sender evidence states')
        if (report.sources!=[expected] or
                '<h3>'+REPORTS[name]+'</h3>' not in page or
                '<h1>dawnbringer.net</h1>' not in page or 'northlight.example' in page or
                'id="scope-report"' not in page or '{{#empty}}' not in page or '<div fallback>' not in page or
                sample not in report.links or
                '/tools/services/?domain=dawnbringer.net&report=published' not in report.links):
            raise ValueError('Missing passive evidence or unexpected request in '+name)
        if (demo.sources or '<h1>northlight.example</h1>' not in example or
                'Saved example · Fictional data' not in example or path not in demo.links):
            raise ValueError('Missing fictional label or return path in '+name)
    print('Verified three report-only tabs and their fictional examples with domain return links.')

def verify_result_states(fetch=get):
    """Check release-specific passive HTML without submitting any worker jobs."""
    root='/tools/services/?domain=dawnbringer.net'
    page=re.sub(r'<!--.*?-->','',fetch(root),flags=re.S)
    guard=re.search(r'{{\^snapshotUnavailable}}(.*?){{/snapshotUnavailable}}',page,re.S)
    if (not guard or 'class="map-key"' not in page or
            any('class="branch '+tree+'"' not in guard[1] for tree in ('route-tree','mail-tree','transport-tree'))):
        raise ValueError('Missing Service Map guard on unavailable snapshots')
    for path in ['/tools/']+['/tools/?domain=dawnbringer.net&record='+key for key in CHECKS]:
        html=re.sub(r'<!--.*?-->','',fetch(path),flags=re.S)
        guide=re.search(r'<aside class="result-guide"[^>]*>(.*?)</aside>',html,re.S)
        if (not guide or Lists(guide[1]).links!=[root] or 'class="still-pending"' not in html or
                any('class="'+name+'"' not in guide[1] for name in ('null-route','no-answer','not-ready','restricted'))):
            raise ValueError('Missing result guidance or saved navigation at '+path)
    print('Verified result guidance and the Service Map snapshot guard.')

def verify_comparison(fetch=get):
    root='/tools/services/?domain=dawnbringer.net'
    path=root+'&report=published'
    if path not in Lists(fetch(root)).links:
        raise ValueError('Missing published comparison from Service Map')
    html=fetch(path)
    page=Lists(html)
    if (page.sources!=[API+'reports/dawnbringer.net'] or root not in page.links or
        any(token not in html for token in ('id="comparison"', 'name="report" value="published"',
                '{{#empty}}', '{{^compared}}', '{{#changed}} has-change', '{{previous}}'))):
        raise ValueError('Unexpected published comparison or unscoped request')
    print('Verified scoped report comparison and return navigation.')

def verify_amp_access():
    """Exercise the saved report as a staging AMP reader, without starting a live check."""
    from urllib.request import Request
    from urllib.parse import quote
    url=API+MAP+'&__amp_source_origin='+quote(SITE,safe='')
    request=Request(url,headers={'Origin':SITE,'Accept':'application/json'})
    try:
        response=build_opener(NoRedirect).open(request,timeout=15)
    except HTTPError as exc:
        exc.close()
        raise ValueError(f'HTTP {exc.code} on saved AMP projection') from None
    with response as reply:
        headers=reply.headers
        visible={h.strip().lower() for line in headers.get_all('Access-Control-Expose-Headers',[])
                 for h in line.split(',')}
        if (reply.geturl()!=url or reply.status!=200 or headers.get_content_type()!='application/json'
            or headers.get_all('Access-Control-Allow-Origin')!=[SITE]
            or headers.get_all('AMP-Access-Control-Allow-Source-Origin')!=[SITE]
            or 'amp-access-control-allow-source-origin' not in visible):
            raise ValueError('Saved report did not grant the expected AMP origin')
        data=reply.read(2_000_001)
        if len(data)>2_000_000:raise ValueError('Oversized AMP report')
        try:report=json.loads(data)
        except (ValueError,RecursionError):raise ValueError('Malformed AMP report') from None
        rows=report.get('items') if isinstance(report,dict) else None
        if not (isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],dict)
                and not rows[0].get('snapshotUnavailable')
                and all(isinstance(rows[0].get(k),dict) for k in ('mailPolicy','transport'))):
            raise ValueError('Saved AMP report missing projections')
    print('Verified cross-origin staging AMP headers and saved report envelope.')

class Writing(HTMLParser):
    def __init__(self,body):
        super().__init__()
        self.records=[]
        self.depth=0
        self.entry=None
        self.feed(body)
        self.close()

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='div' and (self.depth or 'recent-writing' in a.get('class','').split()):
            self.depth+=1
        if not self.depth:return
        if tag=='a':
            self.entry=[a.get('href'),[],[]]
            self.records.append(self.entry)
        if self.entry is not None:
            if tag=='amp-img':self.entry[1].append(a.get('src'))
            if tag=='time':self.entry[2].append(a.get('datetime'))

    def handle_endtag(self,tag):
        if tag=='a':self.entry=None
        if tag=='div' and self.depth:self.depth-=1

def verify_writing(cards,fetch=get):
    rows=Writing(fetch('/about/')).records
    expected=[[c['url'],[c['thumb']],[c['published']]] for c in cards[:3]]
    if len(expected)!=3 or rows!=expected:
        raise ValueError('Recent writing on About differs from the archive')
    print('Verified three recent About links, thumbnail versions and publication dates.')

def verify_saved_policies(fetch=get):
    root='/tools/services/?domain=dawnbringer.net&saved='
    data=json.loads(fetch(MAP,API))['items'][0]['mailPolicy']
    for feature in ('spf','dmarc'):
        html=fetch(root+feature)
        if (Lists(html).sources!=[API+MAP] or '{{detail.meaning}}' not in html or
                ('{{#detail.rules}}' in html)!=(feature=='spf')):
            raise ValueError('Saved policy markup mismatch for '+feature)
        entry=data[feature]
        if 'id' not in entry:
            print(feature,'no saved observation to confirm interpretation')
            continue
        detail=entry.get('detail')
        if not isinstance(detail,dict) or set(detail)-{'rules','meaning','more'}:
            raise ValueError('Invalid policy interpretation for '+feature)
        rules=detail.get('rules',[])
        meaning=detail.get('meaning')
        if (not isinstance(rules,list) or len(rules)>8 or
                (feature=='dmarc' and 'rules' in detail) or
                (not meaning and 'rules' not in detail) or
                (meaning is not None and not isinstance(meaning,str)) or
                any(not isinstance(rule,dict) or set(rule)!={'term','meaning'} or
                    not all(isinstance(v,str) and v for v in rule.values()) for rule in rules)):
            raise ValueError('Invalid saved interpretation shape for '+feature)
        print(feature,'saved interpretation verified, rules',len(rules))

def verify_saved(fetch=get):
    # Fixed staging paths only. Never follow page-supplied links or call live checks.
    root='/tools/services/?domain=dawnbringer.net'
    links=Lists(fetch(root)).links
    for key,projection in zip(CHECKS,('routes','mailPolicy.spf','mailPolicy.dmarc','transport.mta_sts','transport.tls_rpt')):
        path=root+'&saved='+key
        if path not in links:raise ValueError('Missing saved link for '+key)
        html=fetch(path)
        view=Lists(html)
        required=('{{#snapshotUnavailable}}','{{^snapshotUnavailable}}','{{#'+projection+'}}',
                  '{{summary}}','{{#checked}}','{{^checked}}','{{^'+projection+'}}','{{/snapshotUnavailable}}')
        match=re.search(r'<amp-list\b[^>]*>(.*?)</amp-list>',html,re.S)
        block=re.sub(r'<!--.*?-->','',match[1],flags=re.S) if match else ''
        fallback=re.search(r'<div fallback>([^<]+)</div>',block)
        template=re.search(r'<template type="amp-mustache">(.*?)</template>',block,re.S)
        if (view.sources!=[API+MAP] or not fallback or not template
                or 'unavailable' not in fallback[1].lower()
                or not all(token in template[1] for token in required)
                or template[1].count('class="saved-empty"')!=2
                or '/tools/?domain=dawnbringer.net&record='+key not in view.links):
            raise ValueError('Unexpected saved record view or missing fallback for '+key)
    print('Verified five saved detail pages without requesting fresh checks.')

def verify_api(expected,fetch=get):
    if not re.fullmatch('[a-f0-9]{20}',expected):raise ValueError('Invalid API fingerprint')
    status=json.loads(fetch('status',API))
    if status.get('source_id')!=expected:raise ValueError('API source mismatch')
    fleet=status['items'][0]
    online,available=fleet['online'],fleet['available']
    if type(online)!=int or type(available)!=int or not 0<=available<=online:
        raise ValueError('Invalid fleet counts')
    row=json.loads(fetch(MAP,API))['items'][0]
    if not isinstance(row,dict) or row.get('snapshotUnavailable'):
        raise ValueError('Saved report unavailable')
    states=[]
    for group,keys in [('mailPolicy',('spf','dmarc')),('transport',('mta_sts','tls_rpt'))]:
        section=row.get(group)
        for key in keys:
            entry=section.get(key) if isinstance(section,dict) else None
            summary=entry.get('summary') if isinstance(entry,dict) else None
            if not isinstance(summary,str) or not summary.strip() or summary=='Temporarily unavailable':
                raise ValueError('Missing Service Map projection for '+key)
            if summary in ('No cached result','No saved result','Check disabled'):
                if any(field in entry for field in ('id','detail','checked','stale')):
                    raise ValueError('Contradictory saved evidence for '+key)
                state='disabled' if summary=='Check disabled' else 'no result'
            else:
                from datetime import datetime
                stamp=entry.get('checked')
                stale=entry.get('stale',False)
                fmt='%Y-%m-%d %H:%M:%S UTC' if group=='mailPolicy' or stale else '%H:%M:%S UTC'
                try:valid=isinstance(stamp,str) and datetime.strptime(stamp,fmt).strftime(fmt)==stamp
                except ValueError:valid=False
                if not valid or type(stale) is not bool:raise ValueError('Invalid saved timestamp for '+key)
                state='last known' if stale else 'checked'
            states.append(key+' '+state)
    print('Saved projections · '+' · '.join(states))
    print('API source',expected,'saved map verified, workers online',online,'available',available)
    if not online:raise ValueError('No worker online')


def verify_covers(cards,fetch=get):
    # Compare independently cached feeds. No arbitrary media URLs are fetched.
    seen=set()
    for card in cards:
        number=card['url'].split('/')[2]
        cover=card.get('cover','')
        if not cover or cover in seen or card.get('illustrated') is not True:
            raise ValueError('Missing or repeated cover for article '+number)
        seen.add(cover)
        if cover==f'/covers/{number}-v1.webp':thumb=cover
        elif re.fullmatch(r'/media/[a-z0-9-]{1,80}/v[1-9][0-9]{0,8}[.]webp',cover):
            thumb=cover[:-5]+'-thumb.webp'
        else:raise ValueError('Unexpected cover for article '+number)
        if card.get('thumb')!=thumb:raise ValueError('Thumbnail mismatch for article '+number)
    home=json.loads(fetch('/api/articles/latest'))['items'][0]
    if len(home['cards'])!=5 or len(home['additional'])!=4 or home.get('more') is not True:
        raise ValueError('Expected a nine-card homepage')
    for actual,expected in zip(home['cards']+home['additional'],cards[:9],strict=True):
        if any(actual.get(k)!=expected[k] for k in ('url','cover','published','title','illustrated')):
            raise ValueError('Homepage and archive disagree at '+expected['url'])
    print('Verified',len(seen),'distinct archive cover references and all nine homepage cards.')

RETRY_PATHS=(
    ('/','older','/api/articles/latest'),
    ('/blog/','archiveFeed','/api/articles/page/1?size=50'),
    ('/blog/?page=2','archiveFeed','/api/articles/page/2?size=50'),
    ('/blog/?size=all','archiveFeed','/api/articles/page/1?size=all'),
    ('/blog/?topic=cloud&q=Linux&size=all','archiveFeed','/api/articles/page/1?size=all&q=Linux&topic=cloud'),
)

def verify_retry(fetch=get):
    """Check deployment markers. Actual requests and keyboard recovery use the offline browser suite."""
    class Recovery(HTMLParser):
        def __init__(self,key,src):
            super().__init__()
            self.key=key
            self.src=src
            self.lists=self.buttons=0
            self.inside=self.fallback=False

        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='amp-list':
                self.inside=a.get('id')==self.key and a.get('src')==self.src
                self.lists+=self.inside
                self.fallback=False
            elif self.inside and tag=='div' and 'fallback' in a:
                self.fallback=True
            elif self.fallback and tag=='button' and a.get('type')=='button' and 'disabled' not in a:
                self.buttons+=a.get('on')=='tap:'+self.key+'.refresh'

        def handle_endtag(self,tag):
            if tag=='amp-list':self.inside=False
            if tag in ('div','amp-list'):self.fallback=False

    for path,key,src in RETRY_PATHS:
        check=Recovery(key,src)
        check.feed(fetch(path))
        check.close()
        if (check.lists,check.buttons)!=(1,1):
            raise ValueError('Missing or ambiguous feed recovery control at '+path)
    print('Verified AMP retry controls on the homepage and four archive views.')

def verify(fetch=get):
    if '/api/articles/page/1?size=50' not in fetch('/blog/'):
        raise ValueError('Archive release not observed')
    verify_tools(fetch)
    def feed(page,size):
        return json.loads(fetch('/api/articles/page/%d?size=%s'%(page,size)))['items'][0]
    all_posts=feed(1,'all')
    total=len(all_posts['cards'])
    if total<50 or total!=all_posts['total']:raise ValueError('Unexpected archive size')
    if total>1000:raise ValueError('Large archive, review request budget')
    if all_posts.get('toggle')!='/blog/?size=50#archive' or all_posts.get('range')!=f'1–{total} of {total}':
        raise ValueError('Incorrect archive return link or count')
    if any(all_posts.get(k) for k in ('next','previous','pages','pastEnd')):
        raise ValueError('Unexpected navigation in show-all archive')
    count=(total+49)//50
    with ThreadPoolExecutor(max_workers=3) as pool:
        pages=list(pool.map(lambda n:feed(n,50),range(1,count+1)))
    for n,page in enumerate(pages,1):
        if len(page['cards'])!=min(50,total-50*(n-1)):raise ValueError('Incorrect page size')
        if page.get('total')!=total or page.get('toggle')!='/blog/?size=all#archive' or page.get('range')!=f'{50*(n-1)+1}–{min(total,50*n)} of {total}':
            raise ValueError('Incorrect archive range or show-all link')
        if page.get('pastEnd') or (count==1 and page.get('pages')):
            raise ValueError('Unexpected archive navigation state')
        if count>1 and page.get('pages')!=[dict(label=k,current=k==n,href=f'/blog/?page={k}#archive') for k in range(1,count+1)]:
            raise ValueError('Incorrect numbered links')
        for relation,target in [('previous',n-1),('next',n+1)]:
            link='/blog/?page=%d#archive'%target if 1<=target<=count else None
            if page.get(relation)!=link:raise ValueError('Incorrect '+relation+' link')
    cards=[c for p in pages for c in p['cards']]
    if cards!=all_posts['cards']:raise ValueError('Archive order mismatch')
    ids=set()
    for c in cards:
        m=re.fullmatch(r'/blog/([1-9][0-9]*)/[^/]+/',c['url'])
        if not m or m[1] in ids or 'body' in c:raise ValueError('Invalid article card')
        if type(c.get('postId')) is not int or str(c['postId'])!=m[1]:
            raise ValueError('Archive numeric ID and URL differ')
        ids.add(m[1])
    print('Verified archive and Tools markup.',total,'articles.',[len(p['cards']) for p in pages])
    return cards

# Keep the release check finite. No URL from a search result is fetched.
SEARCH_CASES=(
    ('/blog/?topic=cloud&q=Linux&size=all','/api/articles/page/1?size=all&q=Linux&topic=cloud'),
    ('/blog/?topic=cloud&q=Linux','/api/articles/page/1?size=50&q=Linux&topic=cloud'),
    ('/blog/?q=__dawn_empty_probe_20261222__','/api/articles/page/1?size=50&q=__dawn_empty_probe_20261222__'),
    ('/blog/?page=99','/api/articles/page/99?size=50'),
    ('/blog/?q=TLS+%26+DNS','/api/articles/page/1?size=50&q=TLS+%26+DNS'),
)

def verify_search(cards,fetch=get):
    from html import unescape
    pages=[]
    for path,feed in SEARCH_CASES:
        html=re.sub(r'<!--.*?-->','',fetch(path),flags=re.S)
        if Lists(html).sources!=[feed]:raise ValueError('Search form and AMP feed disagree')
        item=json.loads(fetch(feed))['items'][0]
        if not isinstance(item.get('cards'),list):raise ValueError('Missing search cards')
        pages.append((unescape(html),item))
    results=pages[0][1]['cards']
    if not results or pages[1][1]['cards']!=results[:50]:
        raise ValueError('Filtered archive order changed')
    urls=[card['url'] for card in results]
    if len(set(urls))!=len(urls) or not set(urls).issubset({c['url'] for c in cards}):
        raise ValueError('Filtered articles missing from archive or duplicated')
    for (html,item),suffix,toggle in [(pages[0],'&size=all','50'),(pages[1],'','all')]:
        if (item.get('total')!=len(results) or item.get('pastEnd') or
                item.get('toggle')!='/blog/?size='+toggle+'&topic=cloud&q=Linux#archive' or
                'href="/blog/?topic=cloud'+suffix+'#archive">Clear search</a>' not in html or
                'href="/blog/?q=Linux'+suffix+'#archive">Remove Cloud filter</a>' not in html):
            raise ValueError('Search, filter or size reset lost archive state')
    for (html,item),past,total,text in [(pages[2],False,0,'Browse all articles'),
                                        (pages[3],True,len(cards),'Return to the first page')]:
        if (item['cards'] or item.get('total')!=total or item.get('pastEnd',False) is not past or
                item.get('range')!='' or 'href="/blog/#archive">'+text+'</a>' not in html):
            raise ValueError('Empty search and out-of-range archive must recover separately')
    if ('value="TLS & DNS"' not in pages[4][0] or
            pages[4][1].get('toggle')!='/blog/?size=all&q=TLS+%26+DNS#archive'):
        raise ValueError('Search dropped an encoded ampersand')
    print('Verified',len(results),'filtered articles, size toggles, clearing filters, escaped search and both empty states.')

def verify_years(cards,fetch=get):
    """Check only the fixed show-all page and its feed. Never follow supplied links."""
    page=fetch('/blog/?size=all')
    if ('src="/api/articles/page/1?size=all"' not in page or
            'href="{{target}}" aria-label="Jump to {{year}}"' not in page or
            page.count('id="post-{{postId}}"')!=2):
        raise ValueError('Missing year navigation in show-all archive')
    item=json.loads(fetch('/api/articles/page/1?size=all'))['items'][0]
    if item.get('cards')!=cards:raise ValueError('Show-all archive changed during verification')
    years={}
    for card in cards:
        key=card.get('postId')
        if type(key)!=int or key<1 or not card['url'].startswith(f'/blog/{key}/'):
            raise ValueError('Archive year target does not match article')
        stamp=card.get('published')
        if not isinstance(stamp,str) or not re.match(r'[0-9]{4}-',stamp):
            raise ValueError('Invalid publication year')
        year=stamp[:4]
        group=years.setdefault(year,dict(year=year,target='#post-'+str(key),count=0))
        group['count']+=1
    expected=list(years.values()) if len(cards)>12 and len(years)>1 else []
    index=item.get('yearIndex',{})
    if not isinstance(index,dict):raise ValueError('Invalid archive year index')
    actual=index.get('years',[])
    if actual!=expected or any(type(g['count'])!=int for g in actual):
        raise ValueError('Inconsistent archive year order, counts or targets')
    print('Verified',len(actual),'year links against',len(cards),'numeric article URLs.')

def verify_images(cards):
    """Opt-in file audit on staging. Do not fetch arbitrary feed-supplied paths."""
    import hashlib
    from pathlib import Path
    from subprocess import run
    from tempfile import TemporaryDirectory
    paths=[]
    covers=set()
    for c in cards:
        cover,thumb=c['cover'],c['thumb']
        for path in (cover,thumb):
            if not re.fullmatch(r'/(?:covers/[1-9][0-9]{0,8}-v1|media/[a-z0-9-]{1,80}/v[1-9][0-9]{0,8}(?:-thumb)?)[.]webp',path):
                raise ValueError('Unexpected public image path')
        if cover in covers:raise ValueError('Repeated full-size cover')
        covers.add(cover)
        paths.extend([cover,thumb])
    paths=list(dict.fromkeys(paths))
    if not paths or len(paths)>200:raise ValueError('Review image request budget')
    hashes=set()
    size=0
    for start in range(0,len(paths),32):
        chunk=paths[start:start+32]
        with TemporaryDirectory() as folder:
            cmd=['curl','-qfsS','--fail-early','--proto','=https','--globoff',
                 '--max-time','15','--max-filesize','2000000','--write-out','%{http_code} %{content_type}\\n']
            for i,path in enumerate(chunk):
                cmd+=['--output',str(Path(folder)/str(i)),SITE+path]
            result=run(cmd,text=True,capture_output=True,timeout=120)
            lines=result.stdout.splitlines()
            for i,path in enumerate(chunk):
                if i>=len(lines) or lines[i].split(';')[0].lower()!='200 image/webp':
                    raise ValueError('Unexpected image response for '+path)
                file=Path(folder)/str(i)
                if file.stat().st_size>2_000_000:raise ValueError('Oversized image')
                data=file.read_bytes()
                if (data[:4]!=b'RIFF' or data[8:12]!=b'WEBP' or data[12:16] not in (b'VP8 ',b'VP8L',b'VP8X')
                    or int.from_bytes(data[4:8],'little')+8!=len(data)):
                    raise ValueError('Unexpected WebP container for '+path)
                if path in covers:
                    digest=hashlib.sha256(data).digest()
                    if digest in hashes:raise ValueError('Repeated cover bytes at '+path)
                    hashes.add(digest)
                size+=len(data)
            if result.returncode or len(lines)!=len(chunk):raise ValueError('Incomplete image transfer')
    print('Verified',len(paths),'WebP responses,',len(hashes),'distinct covers,',size,'bytes.')


def pooled(args):
    """Reuse HTTPS connections across fixed public paths. Any failed response fails the run."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from subprocess import run
    saved='/tools/services/?domain=dawnbringer.net'
    paths=['/blog/', '/tools/', saved, '/api/articles/page/1?size=all']
    if getattr(args,"standards",False) is True:paths.append(STANDARDS_PAGE)
    if args.experience:
        paths.extend(['/','/about/','/about/angelique/experience/','/experience/','/about/experience/','/sitemap.xml'])
    if args.search:
        for path,feed in SEARCH_CASES:paths.extend([path,feed])
    if args.reports:
        for _,path,sample in report_paths():paths.extend([path,sample])
    if args.years:paths.append('/blog/?size=all')
    if args.covers:paths.append('/api/articles/latest')
    if args.details or args.saved_details:paths.extend(saved+'&saved='+k for k in CHECKS)
    if args.article_links:paths.extend(ARTICLE_PATHS)
    if args.comparison:paths.append(saved+'&report=published')
    if args.details:paths.extend('/tools/?domain=dawnbringer.net&record='+k for k in CHECKS)
    if getattr(args,'feed_retry',False) is True:
        paths.extend(path for path,_,_ in RETRY_PATHS if path not in paths)
    targets=[(SITE,p) for p in paths]
    if args.api_source:targets.extend([(API,'status'),(API,MAP)])
    if getattr(args,"standards",False) is True:targets.append((API,STANDARDS_API))
    store={}
    def collect(requests):
        with TemporaryDirectory() as folder:
            cmd=['curl','-qfsS','--fail-early','--proto','=https','--globoff',
                 '--max-time','20','--max-filesize','2000000','--write-out','%{http_code}\\n']
            for i,(base,path) in enumerate(requests):
                cmd+=['--output',str(Path(folder)/str(i)),base+path]
            result=run(cmd,text=True,capture_output=True,timeout=180)
            codes=result.stdout.splitlines()
            for i,(base,path) in enumerate(requests):
                if i>=len(codes) or codes[i]!='200':
                    code=codes[i] if i<len(codes) and re.fullmatch('[0-9]{3}',codes[i]) else 'unknown'
                    raise ValueError(f'HTTP {code} reading {base}{path}')
                file=Path(folder)/str(i)
                if file.stat().st_size>2_000_000:raise ValueError('Oversized response')
                store[base,path]=file.read_text(encoding='utf-8')
            if result.returncode or len(codes)!=len(requests):raise ValueError('Incomplete curl batch')
    collect(targets)
    def fetch(path,origin=SITE):
        return store[origin,path]
    total=len(json.loads(fetch('/api/articles/page/1?size=all'))['items'][0]['cards'])
    if not 50<=total<=1000:raise ValueError('Unexpected archive size')
    collect([(SITE,f'/api/articles/page/{n}?size=50') for n in range(1,(total+49)//50+1)])
    return fetch


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--api-source',help='expected 20-character public source fingerprint')
    parser.add_argument('--result-states',action='store_true',help='check result guidance and the map snapshot guard')
    parser.add_argument('--feed-retry',action='store_true',help='check deployed AMP refresh controls on five fixed views')
    parser.add_argument('--search',action='store_true',help='check filtered archives and recovery paths')
    parser.add_argument('--reports',action='store_true',help='check report-only tabs and example return links')
    parser.add_argument('--years',action='store_true',help='verify show-all jumps against numeric article IDs')
    parser.add_argument('--saved-details',action='store_true',help='check read-only Service Map drilldowns')
    parser.add_argument('--experience',action='store_true',help='check Experience aliases and canonical navigation')
    parser.add_argument('--details',action='store_true',help='check initial selectors and bounded reads on all mail views')
    parser.add_argument('--article-links',action='store_true',help='check two fixed article paths, images and heading links')
    parser.add_argument('--comparison',action='store_true',help='check read-only report comparison')
    parser.add_argument('--covers',action='store_true',help='compare homepage and archive cover references')
    parser.add_argument('--pooled',action='store_true',help='use curl to reuse HTTPS connections to staging')
    parser.add_argument('--images',action='store_true',help='also audit up to 200 staging WebP files with curl')
    parser.add_argument('--saved-policies',action='store_true',help='check saved policy explanations alongside --api-source')
    parser.add_argument('--amp-access',action='store_true',help='check the staging Origin on a separate saved AMP report request')
    parser.add_argument('--recent-writing',action='store_true',help='check recent About cards against the illustrated archive')
    parser.add_argument('--standards',action='store_true',help='check the fixed saved standards report with --api-source')
    args=parser.parse_args()
    if args.standards and not args.api_source:parser.error('--standards requires --api-source')
    if args.recent_writing:args.experience=args.covers=True
    if args.saved_policies:
        if not args.api_source:parser.error('--saved-policies requires --api-source')
        args.saved_details=True
    if args.result_states:args.details=True
    if args.images:args.covers=True
    # Reuse a single response per website path in this process only.
    fetch=pooled(args) if args.pooled else lru_cache(maxsize=64)(get)
    if args.details:verify_details(fetch)
    if args.result_states:verify_result_states(fetch)
    if args.reports:verify_reports(fetch)
    if args.experience:verify_experience(fetch)
    cards=verify(fetch)
    if args.feed_retry:verify_retry(fetch)
    if args.search:verify_search(cards,fetch)
    if args.years:verify_years(cards,fetch)
    if args.covers:verify_covers(cards,fetch)
    if args.saved_details:verify_saved(fetch)
    if args.comparison:verify_comparison(fetch)
    if args.api_source:verify_api(args.api_source,fetch)
    if args.standards:verify_standards(fetch)
    if args.article_links:verify_article_links(cards,fetch)
    if args.saved_policies:verify_saved_policies(fetch)
    if args.recent_writing:verify_writing(cards,fetch)
    if args.amp_access:verify_amp_access()
    if args.images:verify_images(cards)
