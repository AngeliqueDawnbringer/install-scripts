"""Regression tests for the extensionless production TechShift vhost."""
import runpy
import tempfile
import unittest
from pathlib import Path

route=runpy.run_path(str(Path(__file__).with_name('ts-route.py')))
generate=route['candidate']
class ProductionLayout(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name)
        self.conf=base/'conf.d'
        self.conf.mkdir()
        (base/'snippets').mkdir()
        (base/'snippets/security.txt.conf').write_text('location = /.well-known/security.txt { return 200 "security"; }')
        self.assertEqual(str(route['LINK']),'/etc/nginx/sites-enabled/techshift')
        generate.__globals__['CONF']=self.conf
        (self.conf/'default_headers.conf').write_text('add_header X-Content-Type-Options nosniff;')
        (self.conf/'default_listen.conf').write_text('listen   80;\nlisten [::]:80;')
        (self.conf/'default_ssl.conf').write_text('ssl_protocols TLSv1.2 TLSv1.3;\nadd_header Strict-Transport-Security "max-age=31536000" always;')
        (self.conf/'default_site.conf').write_text("""listen 443 ssl http2;
listen [::]:443 ssl http2;
location / { try_files $uri /index.php; }
include /etc/nginx/conf.d/default_headers.conf;
include /etc/nginx/snippets/security.txt.conf;
""")
        (self.conf/'letsencrypt.conf').write_text("""location ^~ /.well-known/acme-challenge/ {
    default_type "text/plain";
    root /var/www/letsencrypt/html;
}
location = /.well-known/acme-challenge/ {
    return 404;
}""")
        src='server {\n include /etc/nginx/conf.d/default_listen.conf;\n server_name techshift.* www.techshift.*;\n return 301 https://$host$request_uri;\n}\n'
        for domains in ['techshift.* www.techshift.*','techshift.eu www.techshift.eu']:
            src+='server {\n server_name  '+domains+';\n root /var/www/techshift/html;\n'
            for cert in ['techshift.eu','techshift-ecdsa']:
                src+=f' ssl_certificate /etc/letsencrypt/live/{cert}/fullchain.pem;\n ssl_certificate_key /etc/letsencrypt/live/{cert}/privkey.pem;\n'
            for name in ['letsencrypt','default_site','default_ssl','default_php8']:
                src+=' include /etc/nginx/conf.d/'+name+'.conf;\n'
            if '*' in domains:
                src+=' return 301 https://techshift.eu$request_uri;\n'
            src+='}\n'
        self.src=src.encode()

    def test_production(self):
        output=generate(self.src).decode()
        for term,count in [('listen 80;',1),('listen [::]:80;',1),('listen 443 ssl http2;',2),
                           ('listen [::]:443 ssl http2;',2),('ssl_certificate_key ',4),('security.txt',2),
                           ('Strict-Transport-Security',2),('nosniff',2),('root /var/www/letsencrypt/html;',3),
                           ('return 404;',3),('include /etc/techshift-web-production/route.conf;',1),
                           ('include ',1),('php',0),('/var/www/techshift',0)]:
            self.assertEqual(output.count(term),count,term)
    def test_wrong_site_and_missing_listener(self):
        with self.assertRaises(RuntimeError):
            generate(self.src.replace(b'www.techshift.eu',b'other.example'))
        (self.conf/'default_site.conf').write_text('# listen 443 ssl;')
        with self.assertRaises(RuntimeError):
            generate(self.src)
if __name__=='__main__':
    unittest.main()
