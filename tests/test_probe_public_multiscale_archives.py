import unittest
from scripts.probe_public_multiscale_archives import parse_index,inventory,parse_listing
class ArchiveProbeTests(unittest.TestCase):
    def test_inventory_offsets(self):
        raw=b"1:0:d=2025011500:UGRD:850 mb:6 hour fcst:\n2:500:d=2025011500:VGRD:850 mb:6 hour fcst:\n3:900:d=2025011500:CAPE:surface:6 hour fcst:\n"
        rows,fields=inventory(raw)
        self.assertEqual(len(rows),3)
        self.assertEqual(fields["UGRD|850 mb"]["known_message_bytes"],500)
        self.assertEqual(fields["VGRD|850 mb"]["known_message_bytes"],400)
        self.assertTrue(fields["CAPE|surface"]["last_message_size_unknown"])
        with self.assertRaises(ValueError):parse_index(raw+b"4:100:d=2025011500:TMP:850 mb:6 hour fcst:\n")
    def test_listing(self):
        raw=b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated><Contents><Key>HS_H09_20250115_0600_B13_FLDK_R20_S0110.DAT.bz2</Key><Size>1234</Size></Contents><Contents><Key>HS_H09_20250115_0600_B14_FLDK_R20_S0110.DAT.bz2</Key><Size>5678</Size></Contents></ListBucketResult>'
        rows,truncated=parse_listing(raw)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][1],1234);self.assertFalse(truncated)
if __name__=="__main__":unittest.main()
