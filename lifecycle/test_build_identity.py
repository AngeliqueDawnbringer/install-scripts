"""Offline exact generic controller build/slot proof tests."""
import json,sys,types,unittest
from unittest.mock import Mock,patch
from pathlib import Path
import stat
def module(role):
    # actual repo entrypoint, no __main__ or subprocess
    import runpy
    old=sys.argv;sys.argv=["roll.py",role]
    try:return runpy.run_path(str(Path(__file__).with_name("roll.py")))["tick"].__globals__
    finally:sys.argv=old
class T(unittest.TestCase):
 def setUp(self):
    self.g=module("jeanie")
    self.ids=["sha256:"+"a"*64]
    self.v={"version":"2026.12.28-001.1","sha":"b"*64,"images":["sha256:"+"c"*64]}
    self.labels={"net.dawn.release":"signed","net.dawn.signature":"sig"}
    self.state={"active":"green","previous":"blue","versions":{"blue":"old","green":self.v["version"]},"ids":{"blue":["sha256:"+"d"*64],"green":self.ids},"signed_identity":{"green":self.labels}}
    self.image={"Id":self.ids[0],"RepoDigests":["ghcr.io/angeliquedawnbringer/dawn-jeanie@"+self.v["images"][0]],"Config":{"Labels":{"org.opencontainers.image.revision":self.v["sha"],"net.dawn.build-identity":"1"}}}
    self.g.update(state=self.state,verify=Mock(return_value=self.v),docker=Mock(side_effect=lambda *a,**k:json.dumps([self.image])))
 def test_signed_slot_both_sha_formats_and_unknown_old(self):
    g=self.g;self.assertEqual(g["slot_identity"]("green"),("b"*64,"green"))
    self.assertIsNone(g["slot_identity"]("blue"));self.assertIsNone(g["slot_identity"]("original"))
    self.v["sha"]="e"*40;self.image["Config"]["Labels"]["org.opencontainers.image.revision"]="e"*40
    self.assertEqual(g["slot_identity"]("green"),("e"*40,"green"))
    self.image["Config"]["Labels"].pop("net.dawn.build-identity")
    self.assertIsNone(g["slot_identity"]("green"))
 def test_signature_version_image_and_capability_drift(self):
    g=self.g;g["verify"].side_effect=RuntimeError("signature")
    with self.assertRaises(RuntimeError):g["slot_identity"]("green")
    g["verify"].side_effect=None
    for target,key,value in ((self.v,"version","wrong"),(self.image,"Id","sha256:"+"f"*64),(self.image,"RepoDigests",[]),(self.image["Config"]["Labels"],"net.dawn.build-identity","2")):
       original=target[key];target[key]=value
       with self.assertRaises(RuntimeError):g["slot_identity"]("green")
       target[key]=original
 def test_header_exact_or_absent_and_duplicates(self):
    f=self.g["identity_headers"];v=("b"*64,"green")
    valid="HTTP/2 200\r\nx-dawn-build: "+v[0]+"\r\nX-Dawn-Slot: green\r\n\r\n"
    f(valid,v);f("HTTP/1.1 200 OK\r\nCache-Control: no-store\r\n",None)
    for x in (valid+"x-dawn-build: "+v[0],valid.replace("green","blue"),valid.replace(v[0],"untrusted-request"),
       valid.replace("x-dawn-build:", "x-dawn-build :"),valid+"HTTP/2 200\r\n",valid.replace("green","green, green"),valid.replace("green","gr\reen")):
       with self.assertRaises(RuntimeError):f(x,v)
    with self.assertRaises(RuntimeError):f(valid,None)
 def test_trailer_or_blank_separated_headers_never_certify(self):
    f=self.g["identity_headers"];v=("b"*64,"blue")
    after="X-Dawn-Build: "+v[0]+"\r\nX-Dawn-Slot: blue\r\n"
    trailers="HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"+after
    with self.assertRaises(RuntimeError):f(trailers,v)
    with self.assertRaises(RuntimeError):f(trailers,None)
    with self.assertRaises(RuntimeError):f("HTTP/2 200\r\n"+after+"\r\nOther: trailer\r\n",v)
    with self.assertRaises(RuntimeError):f("HTTP/2 200\r\n\r\nOther: trailer\r\n",None)
    f("HTTP/2 200\r\n"+after.rstrip(),v)
    f("HTTP/2 200\r\n"+after+"\r\n",v)
    f("HTTP/2 200\r\n\r\n",None)
 def test_all_zero_revision_refused_in_slot_and_conf(self):
    for n in (40,64):
       with self.subTest(n=n):
          self.v["sha"]="0"*n;self.image["Config"]["Labels"]["org.opencontainers.image.revision"]="0"*n
          with self.assertRaises(RuntimeError):self.g["slot_identity"]("green")
          with self.assertRaises(RuntimeError):self.g["identity_conf"](("0"*n,"green"))
 def test_normal_missing_or_wrong_even_if_spoof_correct(self):
    g=self.g;expected=("b"*64,"green");good="HTTP/2 200\r\nx-dawn-build: "+expected[0]+"\r\nx-dawn-slot: green\r\n"
    for normal in ("HTTP/2 200\r\n",good.replace("green","blue")):
       calls=[]
       def curl(*a):
          calls.append(a);return good if "-H" in a else normal
       g["curl"]=curl
       with self.assertRaises(RuntimeError):g["proof_headers"](["https://example.invalid"],expected)
       self.assertEqual(len(calls),1);self.assertNotIn("-H",calls[0])
    calls=[]
    def curl(*a):
       calls.append(a);return "HTTP/2 200\r\n" if "-H" in a else good
    g["curl"]=curl
    with self.assertRaises(RuntimeError):g["proof_headers"](["https://example.invalid"],expected)
    self.assertEqual(len(calls),2)
 def test_family_conf_and_exact_readonly_mount(self):
    g=self.g;expected=("b"*64,"green");raw=g["identity_conf"](expected)
    self.assertEqual(raw,b'add_header X-Dawn-Build "'+b'b'*64+b'" always;\nadd_header X-Dawn-Slot "green" always;\n')
    p=Mock();p.__str__=lambda self:"/fixed/build-green.conf";p.lstat.return_value=types.SimpleNamespace(st_mode=stat.S_IFREG|0o444,st_nlink=1)
    g["identity_file"]=lambda slot:p;g["trusted"]=lambda x:raw;g["identity_parent_chain"]=Mock()
    m={"Type":"bind","Source":str(p),"Destination":g["FAMILY_IDENTITY_TARGET"],"RW":False}
    g["identity_container"]({"Config":{"Labels":{"net.dawn.slot":"jeanie-green"}},"Mounts":[m]},"green",expected)
    m["RW"]=True
    with self.assertRaises(RuntimeError):g["identity_container"]({"Config":{"Labels":{"net.dawn.slot":"jeanie-green"}},"Mounts":[m]},"green",expected)
    with self.assertRaises(RuntimeError):g["identity_container"]({"Config":{"Labels":{"net.dawn.slot":"jeanie-green"}},"Mounts":[m]},"green",None)
 def test_family_overlap_and_managed_slot(self):
    g=self.g;expected=("b"*64,"green")
    p=Mock();p.__str__=lambda self:"/fixed/build-green.conf";p.lstat.return_value=types.SimpleNamespace(st_mode=stat.S_IFREG|0o444,st_nlink=1)
    g["identity_file"]=lambda slot:p;g["trusted"]=lambda x:g["identity_conf"](expected);g["identity_parent_chain"]=Mock()
    m={"Type":"bind","Source":str(p),"Destination":g["FAMILY_IDENTITY_TARGET"],"RW":False}
    c={"Config":{"Labels":{"net.dawn.slot":"jeanie-green"}},"Mounts":[m,{"Type":"tmpfs","Destination":"/tmp","RW":True}]}
    g["identity_container"](c,"green",expected)
    for dest in ("/etc/nginx","/etc/nginx/dawn-build","/etc/nginx/dawn-build/identity.conf/child","/","//etc/nginx","/etc/nginx//dawn-build"):
       with self.subTest(dest=dest):
          c["Mounts"].append({"Type":"bind","Destination":dest,"RW":True})
          with self.assertRaises(RuntimeError):g["identity_container"](c,"green",expected)
          c["Mounts"].pop()
    c["Config"]["Labels"]["net.dawn.slot"]="jeanie-blue"
    with self.assertRaises(RuntimeError):g["identity_container"](c,"green",expected)
 def test_identity_root_safe_parent_chain(self):
    g=self.g
    class Parent:
       def __init__(self,mode=stat.S_IFDIR|0o755,uid=0):self.mode=mode;self.uid=uid
       def lstat(self):return types.SimpleNamespace(st_mode=self.mode,st_uid=self.uid)
    root=Parent();middle=Parent();d=Parent();d.parents=(middle,root)
    class Identity:
       parent=d
       def resolve(self):return self
    p=Identity();g["D"]=d;g["identity_parent_chain"](p)
    for obj,attr,value in ((middle,"mode",stat.S_IFDIR|0o777),(root,"uid",1000),(d,"mode",stat.S_IFLNK|0o755)):
       initial=getattr(obj,attr);setattr(obj,attr,value)
       with self.assertRaises(RuntimeError):g["identity_parent_chain"](p)
       setattr(obj,attr,initial)
 def test_api_only_public_env_and_duplicate_refusal(self):
    g=module("api");expected=("a"*40,"blue")
    opts=g["identity_options"]("public","blue",expected)
    self.assertEqual(opts,["-e","DAWN_BUILD_REVISION="+"a"*40,"-e","DAWN_BUILD_SLOT=blue"])
    self.assertEqual(g["identity_options"]("broker","blue",expected),[])
    self.assertEqual(g["identity_options"]("public","blue",None),[])
    env=[opts[1],opts[3]];g["identity_container"]({"Config":{"Env":env,"Labels":{"net.dawn.slot":"api-blue"}}},"blue",expected)
    with self.assertRaises(RuntimeError):g["identity_container"]({"Config":{"Env":env+[env[1]],"Labels":{"net.dawn.slot":"api-blue"}}},"blue",expected)
    with self.assertRaises(RuntimeError):g["identity_container"]({"Config":{"Env":env,"Labels":{"net.dawn.slot":"api-green"}}},"blue",expected)
 def test_family_actual_check_both_direct_and_ingress(self):
    g=self.g;expected=("b"*64,"green")
    g["identity_container"]=Mock();g["inspect"]=lambda n:{"Image":self.ids[0],"State":{"Running":True,"Restarting":False,"Health":{"Status":"healthy"}}}
    def docker(*a,**k):
       if a[0]=="image":return json.dumps([self.image])
       if a[0]=="exec":return "body"
       raise AssertionError(a)
    g["docker"]=docker;calls=[]
    def curl(*a):
       calls.append(a)
       if "-D" in a:return "HTTP/2 200\r\nx-dawn-build: "+expected[0]+"\r\nx-dawn-slot: green\r\n"
       return "body"
    g["curl"]=curl;g["check"]("green",True)
    proof=[a for a in calls if "-D" in a];self.assertEqual(len(proof),4)
    self.assertIn("http://127.0.0.1:18481/",proof[0]);self.assertIn("https://jeanie.dawnbringer.net",proof[2]);self.assertNotIn("-H",proof[0]);self.assertIn("X-Dawn-Build: untrusted-request",proof[1])
    def bad(*a):
       if "-D" in a and "https://jeanie.dawnbringer.net" in a:return "HTTP/2 200\r\nx-dawn-build: "+expected[0]+"\r\nx-dawn-slot: blue\r\n"
       return curl(*a)
    g["curl"]=bad
    with self.assertRaises(RuntimeError):g["check"]("green",True)
 def test_api_actual_check_preserves_mtls_and_direct_ingress_headers(self):
    g=module("api");expected=("a"*40,"blue");ids=["sha256:"+"a"*64,"sha256:"+"b"*64]
    g.update(state={"ids":{"blue":ids}},slot_identity=lambda slot:expected,
         inspect=lambda name:{"Image":ids[int("broker" in name)],"State":{"Running":True,"Restarting":False},"RestartCount":0},identity_container=Mock())
    calls=[]
    def curl(*a):
       calls.append(a)
       if "-D" in a:return "HTTP/2 200\r\nx-dawn-build: "+expected[0]+"\r\nx-dawn-slot: blue\r\n"
       return '{"status":"ok"}' if a[-1].endswith("/health") else '{"items":[]}'
    g["curl"]=curl;g["run"]=Mock(return_value="403");g["check"]("blue",True)
    proof=[a for a in calls if "-D" in a];self.assertEqual(len(proof),8)
    self.assertTrue(any("--unix-socket" in a for a in proof));self.assertTrue(any("https://api.dawnbringer.net/health" in a for a in proof))
    self.assertEqual(g["run"].call_count,3)
    self.assertTrue(any("https://broker.dawnbringer.net/exchange" in c.args for c in g["run"].call_args_list))
 def test_tick_stores_signed_receipt_before_stage(self):
    g=self.g;s={"active":"blue","previous":"original","ids":{"blue":["sha256:"+"d"*64]},"versions":{"blue":"old"},"order":[1,1]}
    v={**self.v,"run":2,"attempt":1};seen=[]
    def stage(slot,release):
       self.assertEqual(g["state"]["signed_identity"][slot],self.labels);self.assertEqual(slot,"green");seen.append(slot)
    g.update(trusted=lambda p:json.dumps(s).encode(),STATE=types.SimpleNamespace(exists=lambda:True),save=Mock(),wait=Mock(),plan=Mock(return_value=[]),
             enabled=lambda n:False,active=lambda n:False,fetch=lambda:(v,self.labels),pull=lambda v:self.ids,stage=stage,promote=Mock())
    g["tick"]("update");self.assertEqual(seen,["green"]);self.assertEqual(g["state"]["signed_identity"],{"green":self.labels})
 def test_promote_failed_identity_rolls_back(self):
    g=self.g;self.state["active"]="blue";self.state["previous"]="original";g["save"]=Mock();g["time"]=types.SimpleNamespace(sleep=lambda _:None)
    changes=[]
    g["change"]=lambda src,dst,c,reverse=False:changes.append((src,dst,reverse))
    g["check"]=Mock(side_effect=RuntimeError("wrong identity"))
    with self.assertRaises(RuntimeError):g["promote"]("green",[])
    self.assertEqual(changes,[("blue","green",False),("green","blue",True)]);self.assertEqual(self.state["active"],"blue")
    self.assertNotIn("pending",self.state)
if __name__=="__main__":unittest.main()
