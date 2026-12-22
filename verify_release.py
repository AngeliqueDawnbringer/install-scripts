"""Public read-only deployment check, independent of GitHub release state."""
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
import json
import re

SITE='https://new.dawnbringer.net'

def get(path):
    with urlopen(SITE+path,timeout=15) as reply:
        if reply.geturl()!=SITE+path or reply.status!=200:raise ValueError('unexpected redirect or status')
        return reply.read(2_000_000).decode()

def verify(fetch=get):
    if '/api/articles/page/1?size=50' not in fetch('/blog/'):
        raise ValueError('Archive release not observed')
    if '?follow=1' not in fetch('/tools/'):raise ValueError('Pending result follow-up not observed')
    def feed(page,size):
        return json.loads(fetch('/api/articles/page/%d?size=%s'%(page,size)))['items'][0]
    all_posts=feed(1,'all')
    total=len(all_posts['cards'])
    if total<50 or total!=all_posts['total']:raise ValueError('Unexpected archive size')
    if total>1000:raise ValueError('Large archive, review request budget')
    count=(total+49)//50
    with ThreadPoolExecutor(max_workers=3) as pool:
        pages=list(pool.map(lambda n:feed(n,50),range(1,count+1)))
    for n,page in enumerate(pages,1):
        if len(page['cards'])!=min(50,total-50*(n-1)):raise ValueError('Incorrect page size')
        for relation,target in [('previous',n-1),('next',n+1)]:
            link='/blog/?page=%d#archive'%target if 1<=target<=count else None
            if page.get(relation)!=link:raise ValueError('Incorrect '+relation+' link')
    cards=[c for p in pages for c in p['cards']]
    if cards!=all_posts['cards']:raise ValueError('Archive order mismatch')
    ids=set()
    for c in cards:
        m=re.fullmatch(r'/blog/([1-9][0-9]*)/[^/]+/',c['url'])
        if not m or m[1] in ids or 'body' in c:raise ValueError('Invalid article card')
        ids.add(m[1])
    print('Verified archive and Tools markup.',total,'articles.',[len(p['cards']) for p in pages])

if __name__=='__main__':verify()
