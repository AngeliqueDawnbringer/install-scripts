import contextlib,hashlib,io,pathlib,tempfile,types,unittest,tarfile,gzip,runpy,stat,os
M=types.SimpleNamespace(**runpy.run_path(str(pathlib.Path(__file__).with_name("install-edge.py"))))
class EdgeLauncher(unittest.TestCase):
    def files(self):
        return {name:("fixture "+name).encode() for name in M.FILES}
    def archive(self,files=None,extra=None,wrong_manifest=False):
        files=self.files() if files is None else files
        raw=io.BytesIO()
        with tarfile.open(fileobj=raw,mode="w",format=tarfile.USTAR_FORMAT) as t:
            def add(name,data):
                i=tarfile.TarInfo(name);i.size=len(data);t.addfile(i,io.BytesIO(data))
            for n,b in files.items():add(n,b)
            order=[n for n in M.ORDER if n in files]+sorted(set(files)-set(M.ORDER))
            manifest=b"".join((M.sha(files[n])+"  "+n+"\n").encode() for n in order)
            add(M.MANIFEST,b"wrong" if wrong_manifest else manifest)
            if extra:extra(t)
        return gzip.compress(raw.getvalue(),mtime=0)
    def test_exact(self):
        raw=self.archive();self.assertEqual(M.verified_bundle(raw,M.sha(raw)),self.files())
    def test_wrong_external_pin(self):
        raw=self.archive()
        for pin in ("0"*64,"f"*64,"bad"):
            with self.assertRaises(M.Hold):M.verified_bundle(raw,pin)
    def test_missing_extra_traversal(self):
        for f in (lambda x:x.pop("edge/release.py"),lambda x:x.update({"../outside":b"x"}),lambda x:x.update({"extra":b"x"})):
            files=self.files();f(files);raw=self.archive(files)
            with self.assertRaises(M.Hold):M.verified_bundle(raw,M.sha(raw))
    def test_combined_updater_bundle_exact_members_and_missing_rejections(self):
        additional={'install_integration.py','update.py','update_contract.py','dawn-edge-production.service','dawn-edge-production.timer'}
        self.assertTrue(additional<=M.FILES);self.assertEqual(len(M.FILES),14)
        for name in sorted(additional):
            files=self.files();files.pop(name);raw=self.archive(files)
            with self.subTest(name=name),self.assertRaises(M.Hold):M.verified_bundle(raw,M.sha(raw))
    def test_symlink_duplicate(self):
        def link(t):
            i=tarfile.TarInfo("edge/release.py");i.type=tarfile.SYMTYPE;i.linkname="outside";t.addfile(i)
        raw=self.archive(extra=link)
        with self.assertRaises(M.Hold):M.verified_bundle(raw,M.sha(raw))
        raw=io.BytesIO();files=self.files()
        with tarfile.open(fileobj=raw,mode="w",format=tarfile.USTAR_FORMAT) as t:
            for name,b in files.items():
                i=tarfile.TarInfo(name)
                if name=="edge/release.py":i.type=tarfile.SYMTYPE;i.linkname="outside";t.addfile(i)
                else:i.size=len(b);t.addfile(i,io.BytesIO(b))
            data=b"".join((M.sha(files[n])+"  "+n+"\n").encode() for n in M.ORDER)
            i=tarfile.TarInfo(M.MANIFEST);i.size=len(data);t.addfile(i,io.BytesIO(data))
        compressed=gzip.compress(raw.getvalue(),mtime=0)
        with self.assertRaises(M.Hold):M.verified_bundle(compressed,M.sha(compressed))
    def test_hidden_trailer(self):
        data=gzip.decompress(self.archive());bad=gzip.compress(data+b"x"*512,mtime=0)
        with self.assertRaises(M.Hold):M.verified_bundle(bad,M.sha(bad))
    def test_bad_manifest(self):
        raw=self.archive(wrong_manifest=True)
        with self.assertRaises(M.Hold):M.verified_bundle(raw,M.sha(raw))
    def test_oversize(self):
        files=self.files();files["install-edge.py"]=b"x"*(M.MAX_MEMBER+1);raw=self.archive(files)
        with self.assertRaises(M.Hold):M.verified_bundle(raw,M.sha(raw))
    def test_entrypoint_only_immutable_install(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);b=p/"private.tar.gz";raw=self.archive();b.write_bytes(raw);calls=[]
            def run(args,**kw):
                calls.append(args);self.assertEqual(args[:3],["/usr/bin/python3","-I","-B"])
                self.assertEqual(kw["env"],M.ENV);self.assertEqual(pathlib.Path(args[3]).read_bytes(),self.files()["install-edge.py"])
                self.assertEqual(pathlib.Path(kw["cwd"])/"install-edge.py",pathlib.Path(args[3]))
                self.assertEqual({q.relative_to(kw["cwd"]).as_posix() for q in pathlib.Path(kw["cwd"]).rglob("*") if q.is_file()},set(M.FILES))
                return types.SimpleNamespace(returncode=0)
            carrier="ghcr.io/angeliquedawnbringer/dawn-edge-release@sha256:"+"1"*64
            self.assertEqual(M.main([str(b),M.sha(raw),carrier],uid=lambda:0,runner=run,temp_root=td),0)
            self.assertEqual(calls[-1][-1],carrier);self.assertFalse(pathlib.Path(calls[-1][3]).exists())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(M.main([str(b),"f"*64,carrier],uid=lambda:0,runner=run,temp_root=td),1)
                self.assertEqual(M.main([str(b),M.sha(raw),"ghcr.io/angeliquedawnbringer/dawn-edge-release:production"],uid=lambda:0,runner=run,temp_root=td),1)
            self.assertEqual(len(calls),1)
    def test_read_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);b=p/"bundle";b.write_bytes(b"fixture");a=p/"alias";a.symlink_to(b)
            with self.assertRaises(M.Hold):M.read_bundle(a)
    def test_runner_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);b=p/"private.tar.gz";raw=self.archive();b.write_bytes(raw)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(M.main([str(b),M.sha(raw),"ghcr.io/angeliquedawnbringer/dawn-edge-release@sha256:"+"1"*64],uid=lambda:0,runner=lambda *_a,**_k:types.SimpleNamespace(returncode=9),temp_root=td),1)
if __name__=="__main__":unittest.main()


class RouteArchiveMembership(unittest.TestCase):
    def test_exact_route_member_pin_is_not_generic(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('compat',pathlib.Path(__file__).with_name('install-edge.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        self.assertEqual(m.ROUTE_FILES-m.FILES,{'route_authority.py','route_handoff.py','route_runtime.py','route_store.py','route-nginx.conf','route_local.py'})
        self.assertEqual(m.ROUTE_ARCHIVE_PIN,'997ac5ff2b6e3d00f10c7b92e735a4c58330dd305298bdd2ad301749b3f9ecf0')
        with tempfile.TemporaryDirectory() as td:
            self.assertRaises(m.Hold,m.extract,pathlib.Path(td),{'foreign.py':b'x'})
