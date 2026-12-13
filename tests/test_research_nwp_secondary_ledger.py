import unittest,sqlite3
from datetime import datetime,timedelta,timezone
from scripts import research_nwp_secondary_ledger as s
from scripts import research_nwp_validation_ledger as c
class Contract(unittest.TestCase):
    def test_invalid_values(self):
        bad=[("moisture",{"raw":[28,29],"cap30":[28,27],"log30":[28,27]}),("wind",{"raw":[1,2],"scalar_bias":[1,2],"probability":{"raw_vote":.2,"climatology":.3,"logistic":True}}),("uncertainty",{"raw":[30,28],"global80":[27,30]})]
        for track,f in bad:
            with self.assertRaises(ValueError):s.validate_forecast(track,f)
    def test_schedule_deletion_detected(self):
        i=datetime(2030,1,1,tzinfo=timezone.utc)
        db=s.db(":memory:","wind",[i],[12,13],"a"*64);digest=s.schedule_digest(db)
        db.execute("DROP TRIGGER slots_DELETE");db.execute("DELETE FROM slots WHERE valid=(SELECT min(valid) FROM slots)")
        with self.assertRaises(ValueError):s.report(db,"wind",i+timedelta(days=1),b"f",b"l",digest)
    def test_label_units(self):
        with self.assertRaises(ValueError):s.validate_label("wind",{"unit":"m/s","value":[1,2]})
    def test_no_real_inputs(self):
        i=datetime(2030,1,1,tzinfo=timezone.utc)
        db=s.db(":memory:","wind",[i],[12],"a"*64)
        with self.assertRaises(ValueError):s.issue(db,"wind",{"synthetic":False},{},b"f")
