"""Offline Dawn editorial assistant. Read article snapshots, emit proposals only."""
from html.parser import HTMLParser
import hashlib
import json
import re
import sys

class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines=[]
        self.parts=None
        self.skip=0

    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','pre','code','svg','template'):
            self.skip+=1
            if self.parts is not None: self.parts=None
        if tag=='p' and not self.skip: self.parts=[]
        if tag=='br' and self.parts is not None:self.parts.append(' ')

    def handle_data(self,data):
        if not self.skip and self.parts is not None:self.parts.append(data)

    def handle_endtag(self,tag):
        if tag in ('script','style','pre','code','svg','template'):self.skip=max(0,self.skip-1)
        if tag=='p' and self.parts is not None:
            text=' '.join(''.join(self.parts).split())
            if text:self.lines.append(text)
            self.parts=None

def propose(row):
    article_id=row['id']
    version=row['version']
    if type(article_id)!=int or not 10<article_id<=999999999 or type(version)!=int or version<1:
        raise ValueError('Expected an existing article revision')
    data=row['data']
    if not row.get('live') or not isinstance(data,dict):raise ValueError('Expected a published edition')
    canonical=json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
    if len(canonical)>1048576:raise ValueError('Oversized edition')
    changes={}
    notes=[]
    if not data.get('summary','').strip():
        paragraphs=Paragraphs()
        paragraphs.feed(data['body'])
        paragraphs.close()
        for text in paragraphs.lines:
            candidate=re.split(r'(?<=[.!?])\s+',text,maxsplit=1)[0]
            if 40<=len(candidate)<=220 and not re.search(r'[<>@]|https?://|password|secret|token',candidate,re.I):
                changes['summary']=candidate
                break
        if 'summary' not in changes:notes.append('Write a short summary manually')
    if data.get('layout')=='legacy':notes.append('Preview legacy formatting before switching layouts')
    if '(image unavailable)' in data['body']:notes.append('Recover or replace missing illustration')
    return {'id':article_id,'expected':version,'source_sha256':hashlib.sha256(canonical).hexdigest(),
            'state':'needs-review','proposal':changes,'notes':notes}

if __name__=='__main__':
    source=sys.stdin.buffer.read(1048577)
    if len(source)>1048576:raise SystemExit('Article exceeds the input limit')
    print(json.dumps(propose(json.loads(source)),ensure_ascii=False,indent=2))
