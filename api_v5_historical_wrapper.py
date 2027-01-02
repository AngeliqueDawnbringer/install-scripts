"""Exact historical V4 projection from the single reviewed V5 public wrapper."""
import hashlib
from api_v6_historical_wrapper import prior_v6_wrapper
V5="811fc8eaffb4e8e293bab27ce7fe16f4e1ef994c5224b333f036f59315514eb7"
V5_SIZE=2690154
V4="6ce24ca957455b678700c117e274c7b98a0afbe9ad721ae0e35520c35184e57a"
V4_SIZE=2275621
BRANCH=b'    if [[ ${1-} = api && ${2-} = --commission-normal-dynamic-successor ]]; then\n        shift 2\n        api_normal_dynamic_successor "$@"\n        return\n    fi\n'
BEGIN=b'\nunpack_api_normal_dynamic_successor() {\n'
END=b'\nmain() {\n'
def need(x):
 if not x:raise RuntimeError("V5_HISTORICAL_WRAPPER_HOLD")
def digest(b):return hashlib.sha256(b).hexdigest()
def prior_v5_wrapper(b):
 need(type(b) is bytes)
 if len(b)==V4_SIZE and digest(b)==V4:return b
 b=prior_v6_wrapper(b)
 need(len(b)==V5_SIZE and digest(b)==V5 and b.count(BEGIN)==b.count(BRANCH)==b.count(END)==1)
 a=b.index(BEGIN);z=b.index(END,a);old=(b[:a]+b[z:]).replace(BRANCH,b'',1)
 need(len(old)==V4_SIZE and digest(old)==V4);return old
