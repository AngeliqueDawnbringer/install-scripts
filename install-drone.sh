#!/bin/bash
# Dawnbringer dedicated Debian drone. No repository credentials required.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset PYTHONPATH PYTHONHOME DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE BASH_ENV
fail(){ echo "$*" >&2; exit 1; }
case ${1:-} in --check|'') ;; *) fail 'Usage: bash install-drone.sh [--check]' ;; esac
source /etc/os-release
[[ $ID == debian && $VERSION_ID == 13 && $(dpkg --print-architecture) == amd64 ]] || fail 'Requires Debian 13 amd64.'
[[ -d /run/systemd/system ]] || fail 'Requires a booted systemd host.'
[[ $(wc -l </proc/swaps) == 1 ]] || fail 'Active swap detected. Provision this dedicated VM without swap before installing.'
size=${DAWN_GIB:-12}
[[ $size =~ ^[1-9][0-9]{0,2}$ && $size -ge 8 ]] || fail 'DAWN_GIB must be 8–999.'
[[ $(df -Pm /var/lib | awk 'END{print $4}') -ge $((size*1024+3072)) ]] || fail "Need at least $((size+3)) GiB free under /var/lib."
[[ $(awk '/^MemTotal:/{print $2}' /proc/meminfo) -ge 750000 ]] || fail 'Insufficient RAM.'
for path in /etc/dawn-{worker,worker-enrollment,fleet} /opt/dawn-{api,broker,fleet,bootstrap} /var/lib/{docker,containerd,dawn-vault} /srv/dawn-vault /etc/docker /etc/containerd /etc/systemd/system/dawn-*.service /dev/mapper/dawn-data; do
    [[ ! -e $path && ! -L $path ]] || fail "Refusing existing state at $path."
done
if command -v docker || command -v containerd; then fail 'Requires a clean VM without a container runtime.'; fi
echo "Local checks passed. Dedicated drone, ${size} GiB LUKS2 vault, broker required at boot. Broker availability is checked after approval."
[[ ${1:-} != --check ]] || exit 0
[[ $EUID == 0 ]] || fail 'Run as root.'
exec 9>/run/dawn-drone-bootstrap.lock
flock -n 9 || fail 'Another installation is active.'
read -rp 'Install dependencies, request enrolment and install Docker after approval? Type YES > ' ok
[[ $ok == YES ]] || exit 2
export DEBIAN_FRONTEND=noninteractive
apt-get -o APT::Update::Error-Mode=any update
apt-get install -y --no-install-recommends ca-certificates openssl python3 python3-cryptography
state=/var/lib/dawn-drone-pending
[[ ! -L $state ]] || fail 'Invalid staging path.'
install -d -m700 -o root -g root "$state"
cd "$state"
/usr/bin/python3 -I - "$size" <<'PY'
import base64,hashlib,http.client,json,os,ssl,subprocess,sys,tempfile,time
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
PIN='c6bcc99c4e2f5424f13c676e196445119dcb89d2066ca4fd47ceb46bded90ae3'
def post(host,path,body,ctx=None):
    con=http.client.HTTPSConnection(host,timeout=20,context=ctx)
    try:
        con.request('POST',path,json.dumps(body),{'Content-Type':'application/json'})
        r=con.getresponse()
        return r.status,r.read(524288)
    finally:
        con.close()
def put(name,data):
    with tempfile.NamedTemporaryFile(dir='.',delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,name)
def fetch(fp):
    ctx=ssl.create_default_context()
    ctx.load_cert_chain('worker.crt','worker.key')
    status,raw=post('broker.dawnbringer.net','/exchange',dict(bundle_v=1,fp=fp),ctx)
    if status!=200:
        raise SystemExit(f'Broker returned HTTP {status}. Check drone extension and approval. Rerun this installer to resume with the same key.')
    data=base64.b64decode(json.loads(raw).get('bundle',''),validate=True)
    if hashlib.sha256(data).hexdigest()!=PIN:
        raise SystemExit('Worker bundle checksum mismatch. No worker code executed.')
    return json.loads(data)
def enrol():
    keyfile=Path('worker.key')
    if not keyfile.exists():
        key=ec.generate_private_key(ec.SECP256R1())
        put(keyfile,key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
    key=ser.load_pem_private_key(keyfile.read_bytes(),None)
    pub=key.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)
    fp=hashlib.sha256(pub).hexdigest()
    subject=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'dawn-'+fp[:16])])
    csr=x509.CertificateSigningRequestBuilder().subject_name(subject).add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]),False).sign(key,hashes.SHA256())
    put('worker.csr',csr.public_bytes(ser.Encoding.PEM))
    print('Verify the full fingerprint before approval:',fp,flush=True)
    print('https://api.dawnbringer.net/v1/worker-review/'+fp,flush=True)
    for i in range(60):
        stamp=int(time.time())
        proof=key.sign(f'dawn-enroll-v1 {fp} {stamp}'.encode(),ec.ECDSA(hashes.SHA256()))
        request=dict(timestamp=stamp,proof=base64.b64encode(proof).decode(),csr=Path('worker.csr').read_text())
        status,raw=post('api.dawnbringer.net','/v1/worker-enrollment',request)
        if status==200: break
        if status not in (202,429,502,503,504): raise SystemExit(f'Enrolment refused (HTTP {status}).')
        time.sleep(60)
    else: raise SystemExit('Still pending. Rerun with the same installer to resume.')
    data=json.loads(raw)
    root,issuer,leaf=[x509.load_pem_x509_certificate(data[k].encode()) for k in ('root','issuer','certificate')]
    if leaf.subject!=subject or leaf.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)!=pub:
        raise SystemExit('Issued identity mismatch.')
    ca=root.public_bytes(ser.Encoding.PEM)
    if Path('root.pem').exists() and Path('root.pem').read_bytes()!=ca: raise SystemExit('CA changed.')
    for name,obj in [('ca',root),('issuer',issuer),('leaf',leaf)]: put(name,obj.public_bytes(ser.Encoding.PEM))
    subprocess.run(['openssl','verify','-purpose','sslclient','-trusted','ca','-untrusted','issuer','leaf'],check=True)
    put('root.pem',ca)
    put('worker.crt',leaf.public_bytes(ser.Encoding.PEM)+issuer.public_bytes(ser.Encoding.PEM))
    return fp
def main():
    files=fetch(enrol())
    with tempfile.TemporaryDirectory(dir='/opt') as d:
        for name,value in files.items():
            dest=Path(d)/name
            if not dest.resolve().is_relative_to(d): raise SystemExit('Invalid payload path.')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(value)
        subprocess.run(['/bin/bash','install.sh','approved',sys.argv[1]],cwd=d,check=True)
if __name__=='__main__': main()
PY
