import hashlib,tempfile,unittest
from pathlib import Path
from titan_numeric_r2 import R2Archive,R2Error,CAP,key
class Fake:
    def __init__(self):self.store={};self.puts=[];self.corrupt=False
    def __call__(self,op,args):
        if op=="list-objects-v2":return {"IsTruncated":False,"Contents":[{"Key":k,"Size":len(v)} for k,v in self.store.items()]}
        k=args[args.index("--key")+1]
        if op=="put-object":
            assert args[args.index("--if-none-match")+1]=="*"
            self.puts.append(k)
            if k in self.store:raise R2Error("PreconditionFailed")
            self.store[k]=Path(args[args.index("--body")+1]).read_bytes();return {}
        if op=="head-object":return {"ContentLength":len(self.store[k])}
        if op=="get-object":
            data=self.store[k]
            Path(args[-1]).write_bytes(b"x"*len(data) if self.corrupt else data)
            return {"ContentLength":len(data)}
        raise AssertionError(op)
class R2Tests(unittest.TestCase):
    def test_create_reuse_and_no_overwrite(self):
        f=Fake();r=R2Archive(f)
        with tempfile.TemporaryDirectory() as t:
            w=Path(t);p=w/"generation-123.json";p.write_bytes(b"valid")
            self.assertFalse(r.put_verified(p,w/"back1")["reused"])
            self.assertTrue(r.put_verified(p,w/"back2")["reused"])
            p.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError,"SHA256"):r.put_verified(p,w/"back3")
            self.assertEqual(f.store[key(p.name)],b"valid")
    def test_same_length_corrupt_download_rejected(self):
        f=Fake();r=R2Archive(f);f.corrupt=True
        with tempfile.TemporaryDirectory() as t:
            w=Path(t);p=w/"generation-123.json";p.write_bytes(b"valid")
            with self.assertRaisesRegex(ValueError,"SHA256"):r.put_verified(p,w/"back")
    def test_cap_before_write(self):
        f=Fake();r=R2Archive(f)
        def call(op,args):
            if op=="list-objects-v2":return {"Contents":[{"Key":"other","Size":CAP}],"IsTruncated":False}
            return f(op,args)
        r=R2Archive(call)
        with tempfile.TemporaryDirectory() as t:
            w=Path(t);p=w/"generation-123.json";p.write_bytes(b"valid")
            with self.assertRaisesRegex(ValueError,"cap exceeded"):r.put_verified(p,w/"back")
            self.assertEqual(f.puts,[])
    def test_invalid_key_and_incomplete_inventory(self):
        with self.assertRaises(ValueError):key("../generation-123.json")
        with self.assertRaises(ValueError):R2Archive(lambda op,args:{"IsTruncated":True}).inventory()
if __name__=="__main__":unittest.main()
