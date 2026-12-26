#!/usr/bin/env python3
"""Owner-local, one approved new article through the existing private publisher."""
import json, os, re, subprocess, sys, unicodedata, urllib.parse
import xml.etree.ElementTree as ET

HOST='new.dawnbringer.net'
TITLE='Merry Christmas, everyone!'
PARAS=[
    "As 2026 draws to a close, I find myself especially grateful for the people who have shared this year with me. My colleagues, customers, friends and family, and those I have come to know through a shared passion for technology and security around the world: thank you.",
    "In a year dominated by conversations about artificial intelligence, I appreciate the wonderfully human things in life even more. Friendship, kindness, laughter and the precious moments we share.",
    "My thoughts are also with those spending Christmas in hospital, caring for loved ones or facing an empty chair at the Christmas table. I wish you strength, comfort and brighter days ahead.",
    "Having spent much of the year working on <em>resilience</em>, I think it's time to devote some attention to another discipline: <strong>recovery</strong>. Preferably involving a considerable amount of sleep. Although my recovery plan may require some additional governance. 😉",
    "From my family to yours, Merry Christmas and a Happy New Year!",
    "With love from Sweden,<br><strong>Angelique Dawnbringer</strong>"
]
BODY=''.join('<p>'+p+'</p>' for p in PARAS)
PAYLOAD={'expected':0,'data':{'title':TITLE,'short_title':TITLE,'body':BODY,
    'summary':PARAS[0], 'category':'Notes','author':'Angelique Dawnbringer',
    'topics':'christmas','layout':'modern','cover':'laptop.webp'}}
LOW,HIGH=1114,1139
SHELL=r'''
set -eu
umask 077
d=$(mktemp -d /tmp/dawn-article.XXXXXX)
trap 'rm -rf -- "$d"' EXIT HUP INT TERM
token=$(cat /run/secrets/publish_token)
test "${#token}" = 64
printf 'Authorization: Bearer %s\n' "$token" >"$d/auth"
unset token
method=$1
id=$2
case "$method" in GET) set -- ;; PUT) set -- --data-binary @- ;; *) exit 2 ;; esac
curl -q -sS --max-time 20 --max-filesize 1048576 -H @"$d/auth" -H 'Content-Type: application/json' -X "$method" "$@" -w '\n%{http_code}' "http://127.0.0.1:8080/v1/articles/$id"
'''
def stop(message):
    raise RuntimeError(message)
def require(ok,message):
    if not ok: stop(message)
def run(*args,body=None,timeout=30):
    r=subprocess.run(args,input=body,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    require(r.returncode==0,'Private operation unavailable; no retry requested.')
    return r.stdout
def container():
    ids=run('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-web',
            '--filter','label=com.docker.compose.service=publisher').decode().splitlines()
    require(len(ids)==1 and re.fullmatch('[0-9a-f]{64}',ids[0]),'Expected one running private publisher')
    cid=ids[0]
    def inspect(field):
        return json.loads(run('docker','inspect','--format','{{json '+field+'}}',cid))
    require(inspect('.State.Running') is True,'Publisher stopped')
    require(not inspect('.HostConfig.PortBindings'),'Publisher must have no published ports')
    mounts=inspect('.Mounts')
    require(sum(m.get('Destination')=='/run/secrets/publish_token' and m.get('RW') is False
                and m.get('Source')=='/var/lib/dawn-web/publish_token' for m in mounts)==1,
            'Expected read-only private publisher token mount')
    return cid
def call(cid,method,id,payload=None):
    require(type(id) is int and 1<=id<=999999999,'Invalid article ID')
    require(method in ('GET','PUT'),'Unexpected method')
    raw=run('docker','exec','-i',cid,'sh','-ec',SHELL,'sh',method,str(id),
            body=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode() if payload is not None else None)
    data,sep,status=raw.rpartition(b'\n')
    require(sep and re.fullmatch(rb'[0-9]{3}',status),'Publisher response uncertain; do not retry')
    return int(status),json.loads(data)
def public(path):
    require(path.startswith('/') and not path.startswith('//'),'Invalid public path')
    return run('curl','-qfsS','--noproxy','*','--proto','=https','--max-time','20',
               '--max-filesize','2097152','--resolve',HOST+':443:127.0.0.1','https://'+HOST+path)
def public_ids():
    xml=ET.fromstring(public('/sitemap.xml'))
    ns='{http://www.sitemaps.org/schemas/sitemap/0.9}'
    require(xml.tag==ns+'urlset','Unexpected sitemap')
    ids=[]
    for node in xml:
        require(node.tag==ns+'url','Unexpected sitemap entry')
        loc=node.findtext(ns+'loc') or ''
        url=urllib.parse.urlsplit(loc)
        require(url.scheme=='https' and url.netloc in (HOST,'dawnbringer.net') and not url.query and not url.fragment,
                'Unexpected sitemap origin')
        if url.path in ('/','/about/','/about/angelique/experience/','/blog/'): continue
        m=re.fullmatch(r'/blog/([1-9][0-9]{0,8})/[^/]+/',url.path)
        require(m is not None,'Unexpected sitemap article route')
        ids.append(int(m[1]))
    require(1<=len(ids)<=512 and len(set(ids))==len(ids),'Incomplete or duplicate public list')
    require(max(ids)<=HIGH,'2027 ID range already in use; no allocation')
    return set(ids)
def norm(title):
    return unicodedata.normalize('NFC',title).strip().casefold()
def inspect(get,ids):
    used=set()
    for id in sorted(ids|set(range(LOW,HIGH+1))):
        code,row=get(id)
        if code==404:
            require(row==[] and id not in ids,'Public list/publisher mismatch')
            continue
        require(code==200 and type(row) is dict and type(row.get('id')) is int
                and row['id']==id and type(row.get('version')) is int and row['version']>0
                and type(row.get('live')) is bool and type(row.get('data')) is dict
                and type(row['data'].get('title')) is str,'Unexpected private article state')
        require((id in ids)==row['live'],'Public list/publisher mismatch')
        require(norm(row['data']['title'])!=norm(TITLE),'Approved title already exists; no duplicate')
        used.add(id)
    require(used&set(range(LOW,HIGH+1)),'No authoritative current 2026 ID bound')
    candidate=max(used)+1
    require(LOW<=candidate<=HIGH,'No remaining 2026 ID; preserve 1140')
    return candidate
def main():
    require(os.geteuid()==0,'Run locally with sudo')
    cid=container()
    ids=public_ids()
    get=lambda id:call(cid,'GET',id)
    candidate=inspect(get,ids)
    print(f'Next unused 2026 article ID: {candidate} (1140 reserved for 2027).',flush=True)
    with open('/dev/tty','r') as tty:
        print(f'Type PUBLISH {candidate} to publish exactly the approved Christmas article:',flush=True)
        require(tty.readline().strip()==f'PUBLISH {candidate}','Cancelled; nothing published')
    require(container()==cid and public_ids()==ids and inspect(get,ids)==candidate,'Publisher or inventory changed')
    require(get(candidate)==(404,[]),'ID collision; no publication')
    # Exactly one PUT. On interruption/unknown outcome never retry automatically.
    print('Submitting one expected=0 publication. Do not retry if outcome is uncertain.',flush=True)
    code,row=call(cid,'PUT',candidate,PAYLOAD)
    require(code==200 and row=={'id':candidate,'version':1,'live':True},'Publication unconfirmed; check history, do not retry')
    code,row=get(candidate)
    require(code==200 and row.get('id')==candidate and row.get('version')==1 and row.get('live') is True
            and all(row.get('data',{}).get(k)==v for k,v in PAYLOAD['data'].items()),
            'Publication readback mismatch; do not retry')
    path=f'/blog/{candidate}/merry-christmas-everyone/'
    try:
        page=public(path).decode('utf-8')
        require(TITLE in page and PARAS[4] in page,'Public verification not yet confirmed')
    except Exception:
        print(f'Private publisher confirmed article {candidate}, version 1. Public verification pending; do not retry.')
        return
    print('Published and verified: https://'+HOST+path)
if __name__=='__main__':
    try: main()
    except Exception as exc:
        # Never output payloads, response bodies, docker inspect, tokens or exception internals.
        print(str(exc) if type(exc) is RuntimeError else 'Operation not confirmed; check history before retrying.',file=sys.stderr)
        sys.exit(1)
