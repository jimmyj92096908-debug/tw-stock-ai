import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile
from scripts import v114b_portable_bundle as b

class Bundle(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/"src";self.src.mkdir()
        self.names=["a.json","sub/b.v51seed"]
        self.data=[b"alpha",b"beta"]
        rows=[{"relative_path":n,"bytes":len(data),"sha256":b.sha(data)}
            for n,data in zip(self.names,self.data,strict=True)]
        self.obj={"kind":b.a.KIND,"files":rows,"file_count":2,"total_bytes":9,
            "files_sha256":b.a.v.a.digest(rows),"credentials_included":False,
            "master_archive_included":False,"trade_authorized":False,
            "scheduler_activation_authorized":False,"model_release":"BLOCKED"}
        self.raw=json.dumps(self.obj,sort_keys=True).encode()
        for name,value in (("MANIFEST_SHA",b.sha(self.raw)),("FILES_SHA",self.obj["files_sha256"]),("TOTAL",9)):
            q=patch.object(b,name,value);q.start();self.addCleanup(q.stop)
        for name,value in (("names",self.names),("source_gate",None),("verify",self.obj)):
            q=patch.object(b.a,name,return_value=value);q.start();self.addCleanup(q.stop)
        for name,data in zip(self.names,self.data,strict=True):
            p=self.src/name;p.parent.mkdir(exist_ok=True);p.write_bytes(data)
        (self.src/b.MANIFEST_NAME).write_bytes(self.raw)
        (self.src/"private.twsekey").write_bytes(b"excluded")
        self.archive=self.src/"bundle.zip"

    def write_archive(self,entries):
        with zipfile.ZipFile(self.archive,"w") as z:
            for name,raw in entries:z.writestr(b.info(name),raw)
        return b.f.file_sha(self.archive)

    def test_pack_inspect_unpack_and_exclude_secrets(self):
        p,pin=b.pack(self.src,self.archive)
        self.assertEqual(p,self.obj)
        self.assertEqual(b.inspect(self.archive,pin),(self.raw,self.obj,pin))
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(z.namelist(),[b.MANIFEST_NAME,*self.names])
        dest=self.root/"received"
        self.assertEqual(b.unpack(self.archive,pin,dest),(self.obj,pin))
        self.assertEqual((dest/"sub/b.v51seed").read_bytes(),b"beta")
        self.assertEqual((dest/b.MANIFEST_NAME).read_bytes(),self.raw)
        self.assertFalse((dest/"private.twsekey").exists())
        b.a.verify.assert_called_with(dest,self.obj)

    def test_no_overwrite(self):
        _,pin=b.pack(self.src,self.archive)
        with self.assertRaisesRegex(ValueError,"OUTPUT_SCOPE"):b.pack(self.src,self.archive)
        self.assertEqual(b.f.file_sha(self.archive),pin)
        dest=self.root/"received";dest.mkdir()
        (dest/"keep").write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError,"DESTINATION_EXISTS"):b.unpack(self.archive,pin,dest)
        self.assertEqual((dest/"keep").read_bytes(),b"keep")

    def test_extra_or_traversal_member_refused_before_extraction(self):
        pin=self.write_archive([(b.MANIFEST_NAME,self.raw),*zip(self.names,self.data),("../outside",b"x")])
        dest=self.root/"received"
        with self.assertRaisesRegex(ValueError,"ARCHIVE_MEMBERS"):b.unpack(self.archive,pin,dest)
        self.assertFalse(dest.exists())
        self.assertFalse((self.root/"outside").exists())

    def test_member_hash_mismatch_refused(self):
        pin=self.write_archive([(b.MANIFEST_NAME,self.raw),(self.names[0],b"ALPHA"),(self.names[1],b"beta")])
        dest=self.root/"received"
        with self.assertRaisesRegex(ValueError,"MEMBER_PIN"):b.unpack(self.archive,pin,dest)
        self.assertFalse(dest.exists())

    def test_external_pin_and_manifest_tamper(self):
        _,pin=b.pack(self.src,self.archive)
        with self.assertRaisesRegex(ValueError,"ARCHIVE_PIN"):b.inspect(self.archive,"0"*64)
        self.archive.unlink()
        pin=self.write_archive([(b.MANIFEST_NAME,self.raw+b" "),*zip(self.names,self.data)])
        with self.assertRaisesRegex(ValueError,"MANIFEST_PIN"):b.inspect(self.archive,pin)

    def test_destination_replay_failure_not_accepted(self):
        _,pin=b.pack(self.src,self.archive)
        b.a.verify.side_effect=ValueError("ARM replay drift")
        dest=self.root/"received"
        with self.assertRaisesRegex(ValueError,"ARM replay drift"):b.unpack(self.archive,pin,dest)
        self.assertTrue(dest.is_dir())

if __name__=="__main__":unittest.main()
