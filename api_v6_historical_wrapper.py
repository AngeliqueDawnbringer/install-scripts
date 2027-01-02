"""Exact prior V5 wrapper projection from a distinct held V6 package."""
import hashlib
V6="c456b9a329d0d78b9dfd785b9acfd12aacd04ea6bbe28b04120bcaa52a069243"
V6_SIZE=3110488
V5="811fc8eaffb4e8e293bab27ce7fe16f4e1ef994c5224b333f036f59315514eb7"
V5_SIZE=2690154
BRANCH=b'    if [[ ${1-} = api && ${2-} = --commission-normal-v6-successor ]]; then\n        shift 2\n        api_normal_v6_successor "$@"\n        return\n    fi\n'
BEGIN=b'\nunpack_api_normal_v6_successor() {\n'
END=b'\nmain() {\n'
def need(x):
 if not x:raise RuntimeError("V6_HISTORICAL_WRAPPER_HOLD")
def digest(b):return hashlib.sha256(b).hexdigest()
def prior_v6_wrapper(b):
 need(type(b) is bytes)
 if len(b)==V5_SIZE and digest(b)==V5:return b
 need(len(b)==V6_SIZE and digest(b)==V6 and b.count(BEGIN)==b.count(BRANCH)==b.count(END)==1)
 a=b.index(BEGIN);z=b.index(END,a);old=(b[:a]+b[z:]).replace(BRANCH,b'',1)
 need(len(old)==V5_SIZE and digest(old)==V5);return old
