import base64,hashlib,json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import normal_target as T
import normal_receive as R
class Tests(unittest.TestCase):
 def test_actual_exact_signature_and_receipt(self):
    raw=Path(__file__).with_name('normal-target-receipt.json').read_bytes()
    self.assertEqual(len(raw),4273);self.assertEqual(T.sha(raw),T.RECEIPT_SHA)
    doc=json.loads(raw);self.assertIsNone(doc['production_pointer'])
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);key=root/'public.der';key.write_bytes(base64.b64decode(doc['signer_public_der'],validate=True))
      self.assertEqual(hashlib.sha256(key.read_bytes()).hexdigest(),T.KEY_DER_SHA)
      def verify(b,s):
        (root/'payload').write_bytes(b);(root/'sig').write_bytes(s)
        p=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(key),'-in',str(root/'payload'),'-sigfile',str(root/'sig')],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
        return p.returncode==0
      with self.assertRaises(ValueError):T.evidence(raw,verify,doc['observed_at'])
      with patch.object(T,'READY',True):
        r,d,v=T.evidence(raw,verify,doc['observed_at'])
        self.assertEqual(v['revision'],T.REVISION);self.assertEqual(v['carrier_config'],T.CARRIER_CONFIG);self.assertEqual(v['order'],list(T.CONTROL_ORDER))
        self.assertEqual(v['api_config'],'sha256:34be28a4f56aa6fa75df945ad6d9af48e77903bc1fa06a7a76c85b11783e2dfa')
        self.assertEqual(v['broker_config'],v['api_config'])
        with self.assertRaises(ValueError):T.evidence(raw+b'\n',verify,doc['observed_at'])
        with self.assertRaises(ValueError):T.evidence(raw,verify,d['time']+7*86400+1)
    self.assertEqual(R.NORMAL_RECEIPT_SHA,T.RECEIPT_SHA);self.assertEqual(R.NORMAL_COMPOSE_BLOB,T.COMPOSE_BLOB)
    self.assertFalse(T.READY);self.assertFalse(R.READY)
