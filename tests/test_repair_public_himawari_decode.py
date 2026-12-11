import bz2,struct,unittest
from scripts.repair_public_himawari_decode import decompress,header
class RepairTests(unittest.TestCase):
    def test_single(self):
        self.assertEqual(decompress(bz2.compress(b"abc")),(b"abc",1))
    def test_multi(self):
        self.assertEqual(decompress(bz2.compress(b"abc")+bz2.compress(b"def")),(b"abcdef",2))
    def test_cap(self):
        with self.assertRaisesRegex(ValueError,"exceeds"):decompress(bz2.compress(b"a"*100),10)
    def test_trailing(self):
        with self.assertRaisesRegex(ValueError,"trailing"):decompress(bz2.compress(b"abc")+b"bad")
    def test_truncation(self):
        with self.assertRaisesRegex(ValueError,"truncated"):decompress(bz2.compress(b"abc")[:-5])
    def test_header_reject(self):
        with self.assertRaisesRegex(ValueError,"not HSD"):header(b"abc")
    def test_header(self):
        raw=bytearray(120+50+16+12+8);raw[0]=1
        struct.pack_into("<HH",raw,1,120,4)
        raw[6:22]=b"Himawari-8      "
        struct.pack_into("<II",raw,70,198,8)
        struct.pack_into("<BHHHHB",raw,120,2,50,16,2,2,0)
        struct.pack_into("<BHH",raw,170,5,16,13)
        struct.pack_into("<BHBBH",raw,186,7,12,10,1,1)
        self.assertEqual(header(raw)["columns"],2)
