"""One-shot Debian staging archive diagnosis. Read-only and bounded."""
from collections import Counter
import http.client
import json
import math
import os
import re
import subprocess
import time

PROJECT = 'dawn-web'
ROUTES = (
    ('archive HTML', '/blog/?size=all'),
    ('latest feed', '/api/articles/latest'),
    ('50-post feed', '/api/articles/page/1?size=50'),
    ('show-all feed', '/api/articles/page/1?size=all'),
)
CACHE_STATES = {'HIT', 'MISS', 'BYPASS', 'EXPIRED', 'STALE', 'UPDATING', 'REVALIDATED'}
# Only predefined event labels are printed. Never emit a matching log line.
SIGNALS = {
    'application database errors': r'Dawnbringer (?:archive feed|homepage feed|rendering) failed: PDOException\b',
    'application JSON errors': r'Dawnbringer (?:archive feed|homepage feed|rendering) failed: JsonException\b',
    'application other errors': r'Dawnbringer (?:archive feed|homepage feed|rendering) failed: (?!PDOException\b|JsonException\b)[A-Za-z_][A-Za-z_0-9\\]* at ',
    'upstream unavailable': r'(?:no live upstreams|connect\(\) failed .* while connecting to upstream)',
    'upstream timeout': r'upstream timed out',
    'upstream closed': r'upstream prematurely closed connection',
    'cache storage errors': r'(?:No space left on device|could not allocate node in cache keys zone)',
}
def classify_logs(raw):
    result = Counter()
    for line in raw.splitlines()[-500:]:
        for label, pattern in SIGNALS.items():
            if re.search(pattern, line):
                result[label] += 1
    return dict(result)

def run(*args, stderr=False):
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT if stderr else subprocess.DEVNULL,
                           timeout=10, check=True)
        return p.stdout.decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError):
        return None

def container(role):
    if role not in ('website', 'cache'):
        raise ValueError('unknown service')
    output = run('docker', 'ps', '--no-trunc', '-q', '--filter',
                 'label=com.docker.compose.project='+PROJECT, '--filter',
                 'label=com.docker.compose.service='+role)
    value = (output or '').strip()
    return value if re.fullmatch('[a-f0-9]{64}', value) else None

def container_evidence(role):
    cid = container(role)
    if not cid:
        return {'state': 'UNKNOWN expected one running service'}
    state = run('docker', 'inspect', '--format',
                '{{json .State.OOMKilled}} {{.RestartCount}}', cid)
    match = re.fullmatch(r'(true|false) ([0-9]{1,9})', (state or '').strip())
    logs = run('docker', 'logs', '--since', '1h', '--tail', '500', cid, stderr=True)
    if container(role) != cid:
        return {'state': 'UNKNOWN service changed during collection'}
    return {'state': 'sampled', 'restarts': int(match[2]) if match else None,
            'oom_killed': match[1]=='true' if match else None,
            'signals': classify_logs(logs) if logs is not None else None}

def _unique_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key')
        obj[key] = value
    return obj

def _invalid_constant(_):
    raise ValueError('nonfinite constant')

def _finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('nonfinite value')
    return result

def response_failure(path, body):
    """Report a fixed reason only, even when a proxy returned an error with HTTP 200."""
    if path == '/blog/?size=all':
        if (b'Article archive' not in body or b'/api/articles/page/1?size=all' not in body
                or not body.rstrip().endswith(b'</html>')):
            return 'incomplete archive HTML'
        return None
    if path not in dict(ROUTES).values():
        raise ValueError('unknown route')
    try:
        feed = json.loads(body.decode('utf-8'), object_pairs_hook=_unique_json,
                          parse_constant=_invalid_constant, parse_float=_finite_float)
    except (ValueError, RecursionError, OverflowError):
        return 'invalid feed JSON'
    items = feed.get('items') if isinstance(feed,dict) else None
    if not isinstance(items,list) or len(items)!=1 or not isinstance(items[0],dict):
        return 'invalid feed envelope'
    item = items[0]
    cards = item.get('cards')
    if not isinstance(cards,list) or not cards:
        return 'missing feed cards'
    if path == '/api/articles/latest':
        # Latest reads at most nine rows: five primary and up to four additional.
        # Exact homeFeed contract has no total; do not invent one or compare a
        # separate request that may have crossed a publication generation.
        later = item.get('additional')
        more = item.get('more')
        if (len(cards)>5 or not isinstance(later,list) or len(later)>4
                or (later and len(cards)!=5) or type(more) is not bool
                or more != (len(cards)+len(later)>3)):
            return 'latest feed count mismatch'
        cards = cards + later
    ids = set()
    for card in cards:
        url = card.get('url') if isinstance(card,dict) else None
        match = isinstance(url,str) and re.fullmatch(r'/blog/([1-9][0-9]*)/[^/?#]+/',url)
        if not match or match[1] in ids:
            return 'invalid or repeated article link'
        ids.add(match[1])
    if path != '/api/articles/latest':
        total = item.get('total')
        if type(total) is not int or len(cards)!=(total if path.endswith('=all') else min(total,50)):
            return 'archive count mismatch'
    return None

def probe(path):
    if path not in dict(ROUTES).values():
        raise ValueError('unknown route')
    conn = http.client.HTTPConnection('127.0.0.1', 18081, timeout=5)
    begin = time.monotonic()
    try:
        conn.request('GET', path, headers={'Host':'new.dawnbringer.net',
                                           'User-Agent':'Dawnbringer-archive-health/1'})
        answer = conn.getresponse()
        cache = answer.getheader('X-Dawn-Cache', '').upper()
        result = {'status': answer.status, 'cache': cache if cache in CACHE_STATES else 'UNKNOWN'}
        # Consume only bounded public responses to avoid aborting a normal upstream send.
        body = answer.read(2_000_001)
        if len(body)>2_000_000:
            result['failure'] = 'oversized response'
        elif answer.status == 200:
            reason = response_failure(path, body)
            if reason:
                result['failure'] = reason
        elif answer.status == 503:
            # PHP publishes this exact generic body. Other bodies remain private.
            result['failure'] = ('application format' if body ==
                                 b'Site temporarily unavailable.' else 'other response')
    except (OSError, http.client.HTTPException):
        result = {'status': None, 'cache': 'UNKNOWN', 'failure':'connection or timeout'}
    finally:
        conn.close()
    result['ms'] = round((time.monotonic()-begin)*1000)
    return result

def deployment_events():
    """Only return the installed site poller's exact messages, revision IDs and UTC times."""
    names = {'Building staging website':'build started', 'Restoring prior website':'rollback requested',
             'Staging checks passed':'checks passed'}
    pattern = '^('+'|'.join(names)+') ([a-f0-9]{40})$'
    raw = run('journalctl', '--no-pager', '--since=-1h', '--lines=32', '--output=json',
              '--output-fields=MESSAGE', '--grep='+pattern, '_SYSTEMD_UNIT=dawn-dev@site.service')
    if raw is None:
        return None
    events = []
    for line in raw.splitlines()[-32:]:
        if len(line)>8192:
            continue
        try:
            row = json.loads(line)
            match = re.fullmatch(pattern, row['MESSAGE'])
            stamp = row['__REALTIME_TIMESTAMP']
            if not match or not re.fullmatch('[1-9][0-9]{14,16}', stamp):
                continue
            utc = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(int(stamp)//1000000))
            events.append(dict(utc=utc, event=names[match[1]], revision=match[2]))
        except (ValueError, KeyError, TypeError, RecursionError, OSError, OverflowError):
            continue
    return sorted(events, key=lambda item:item['utc'])

def report():
    evidence = {role: container_evidence(role) for role in ('website','cache')}
    probes = {label:probe(path) for label,path in ROUTES}
    print(json.dumps({'containers':evidence,'loopback_probes':probes,
                      'site_deployments':deployment_events()},indent=2))
    print('Deployment markers cover up to 32 entries in the last hour. Null means the query was unavailable.')
    print('Build start and checks passed are not exact switch times. A rollback request does not confirm recovery.')
    print('Signals are bounded samples of the last hour (at most 500 lines per container).')
    print('Empty signals do not prove an incident did not occur. A cache miss or bypass does not prove causation.')
    print('This bypasses the host public proxy and does not change any container, timer or database.')
    return 0 if all(p['status']==200 and 'failure' not in p for p in probes.values()) else 2

if __name__ == '__main__':
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root' if os.geteuid()==0 else '/nonexistent',
                      LANG='C.UTF-8',DOCKER_HOST='unix:///var/run/docker.sock')
    raise SystemExit(report())
