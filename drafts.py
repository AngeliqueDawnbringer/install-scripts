"""Offline Dawn editorial assistant. Read article snapshots, emit proposals only."""
from html.parser import HTMLParser
from urllib.parse import unquote
import hashlib
import json
import re
import sys

class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines=[]
        self.parts=None
        self.excluded=[]

    def handle_starttag(self,tag,attrs):
        # Drop the entire paragraph if it mixes prose with excluded content.
        # Avoid joining fragments into a claim the author never wrote.
        void=tag in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr')
        if self.excluded:
            if not void:self.excluded.append(tag)
            return
        if tag in ('script','style','pre','code','svg','template','noscript','blockquote',
                   'kbd','samp','s','del','strike','textarea','iframe','nav','aside','q') or any(
                name in ('hidden','inert','style') or
                (name=='aria-hidden' and (value or '').strip().lower()=='true')
                for name,value in attrs):
            self.parts=None
            if not void:self.excluded.append(tag)
            return
        if tag in ('img','amp-img'):self.parts=None
        if tag=='p': self.parts=[]
        if tag=='br' and self.parts is not None:self.parts.append(' ')

    def handle_data(self,data):
        if not self.excluded and self.parts is not None:self.parts.append(data)

    def handle_endtag(self,tag):
        if self.excluded:
            if tag==self.excluded[-1]:self.excluded.pop()
            return
        if tag=='p' and self.parts is not None:
            text=' '.join(''.join(self.parts).split())
            if text:self.lines.append(text)
            self.parts=None

class Illustrations(HTMLParser):
    """Report source positions only. Never fetch, decode or echo image payloads."""
    def __init__(self):
        super().__init__()
        self.count=0
        self.findings={}
        self.examples={}

    def flag(self,reason):
        self.findings[reason]=self.findings.get(reason,0)+1
        sample=self.examples.setdefault(reason,[])
        if len(sample)<4:sample.append(str(self.count))

    def handle_starttag(self,tag,attrs):
        if tag not in ('img','amp-img'):return
        self.count+=1
        fields=dict(attrs)
        src=fields.get('src') or ''
        # Versioned media gets dimensions and fallback alt text from the media store.
        if re.fullmatch(r'/media/[a-z0-9-]{1,80}/v[1-9][0-9]{0,8}[.]webp',src):return
        local=re.fullmatch(r'/(?:images|static)/[a-zA-Z0-9_+./% -]+[.](?:png|webp|jpe?g|gif)',src,re.I)
        inline=re.fullmatch(r'data:image/(?:webp|png|jpeg);base64,[A-Za-z0-9+/]+=*',src)
        if not (local or inline) or re.search(r'[.][.]|%2e|%5c|%[01][0-9a-f]|%7f',src,re.I):
            self.flag('Check the image source or replace it with versioned media')
        elif not all(re.fullmatch('[0-9]{1,5}',fields.get(k) or '') and 1<=int(fields[k])<=16000
                     for k in ('width','height')):
            self.flag('Check the image dimensions')
        if 'alt' not in fields:self.flag('Review missing alternative text')

    def notes(self):
        for reason,count in self.findings.items():
            first=', '.join(self.examples[reason])
            more=' and '+str(count-4)+' more' if count>4 else ''
            yield reason+' (image '+first+more+')'

# Keep historical wording in the body. Prefer a self-contained sentence
# for a new introduction, which can also appear without a publication date.
RELATIVE=re.compile(r"\b(?:today|yesterday|tomorrow|currently|at the moment|right now|"
                    r"(?:last|next|this) (?:night|morning|week|month|year)|"
                    r"(?:days?|weeks?|months?|years?) ago)\b",re.I)

class Fragments(HTMLParser):
    """Check local references after parsing so forward links work. Never follow URLs."""
    def __init__(self):
        super().__init__()
        self.targets={}
        self.links=[]
        self.number=0

    def handle_starttag(self,tag,attrs):
        fields=dict(attrs)
        names={fields.get('id')}
        if tag=='a':names.add(fields.get('name'))
        for target in names:
            if target:self.targets[target]=self.targets.get(target,0)+1
        if tag not in ('a','area') or 'href' not in fields:return
        self.number+=1
        href=(fields['href'] or '').strip()
        if href.startswith('#') and not href.startswith('#:~:'):
            self.links.append((self.number,unquote(href[1:].split(':~:',1)[0])))

    def notes(self):
        missing=[]
        ambiguous=[]
        for number,target in self.links:
            count=self.targets.get(target,0)
            if count>1:ambiguous.append(str(number))
            elif not count and target.lower()!='top':missing.append(str(number))
        for reason,numbers in [('missing',missing),('ambiguous',ambiguous)]:
            if numbers:
                first=', '.join(numbers[:4])
                more=' and '+str(len(numbers)-4)+' more' if len(numbers)>4 else ''
                yield 'Check '+reason+' in-page link targets (link '+first+more+')'

def propose(row):
    article_id=row['id']
    version=row['version']
    if type(article_id)!=int or not 10<article_id<=999999999 or type(version)!=int or version<1:
        raise ValueError('Expected an existing article revision')
    data=row['data']
    if row.get('live') is not True or not isinstance(data,dict):raise ValueError('Expected a published edition')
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
            if RELATIVE.search(candidate):
                warning='Check time-sensitive wording against the original publication date'
                if warning not in notes:notes.append(warning)
                continue
            if 40<=len(candidate)<=220 and not re.search(r'[<>@]|https?://|password|secret|token',candidate,re.I):
                changes['summary']=candidate
                break
        if 'summary' not in changes:notes.append('Write a short summary manually')
    if data.get('layout')=='legacy':notes.append('Preview legacy formatting before switching layouts')
    if '(image unavailable)' in data['body']:notes.append('Recover or replace missing illustration')
    pictures=Illustrations()
    pictures.feed(data['body'])
    pictures.close()
    notes.extend(pictures.notes())
    fragments=Fragments()
    fragments.feed(data['body'])
    fragments.close()
    notes.extend(fragments.notes())
    return {'id':article_id,'expected':version,'source_sha256':hashlib.sha256(canonical).hexdigest(),
            'state':'needs-review','proposal':changes,'notes':notes}

if __name__=='__main__':
    source=sys.stdin.buffer.read(1048577)
    if len(source)>1048576:raise SystemExit('Article exceeds the input limit')
    print(json.dumps(propose(json.loads(source)),ensure_ascii=False,indent=2))
