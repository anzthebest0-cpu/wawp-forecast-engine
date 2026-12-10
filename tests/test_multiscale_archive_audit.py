import unittest
import tempfile
import json
import zipfile
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
from scripts.audit_multiscale_archive import audit_point

class TestPointInventory(unittest.TestCase):
    def test_conflict_and_future_cycle(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            init="2026-04-02T00:00:00+00:00"
            def bundle(name,digest):
                r={"model":"GFS_GLOBAL","initialization_utc":init,"status":"accepted",
                   "sha256":digest,"member":"payload.json","unit_issues":[],
                   "nonnull_counts":{"cape":24,"precipitation":24}}
                h={"hourly":{"cape":[100]*24,"precipitation":[0]*24},
                   "hourly_units":{"cape":"J/kg","precipitation":"mm"}}
                with zipfile.ZipFile(folder/name,"w") as z:
                    z.writestr("payload.json",json.dumps(h))
                    z.writestr("manifest.json",json.dumps({"records":[r]}))
            bundle("single-runs-a.zip","a")
            def mock(p):
                with zipfile.ZipFile(p) as z:return json.loads(z.read("manifest.json"))
            start=datetime(2026,4,2,tzinfo=timezone.utc)
            end=start.replace(hour=12)
            with patch("scripts.audit_multiscale_archive.verify_bundle",side_effect=mock),patch("scripts.audit_multiscale_archive.START",start),patch("scripts.audit_multiscale_archive.END",end):
                r=audit_point(folder)
                m=r["models"]["GFS_GLOBAL"]
                self.assertEqual(m["issue_coverage"]["6"]["total"]["cape"],7)
                self.assertEqual(m["issue_coverage"]["12"]["total"]["cape"],1)
                bundle("single-runs-b.zip","b")
                r=audit_point(folder)
                self.assertEqual(r["unique_accepted"],0)
                self.assertEqual(r["conflicting_keys"],1)

if __name__=="__main__":unittest.main()
