import datetime as dt
import tempfile
import unittest
from pathlib import Path
from scripts.audit_full_minute_archive import read_day, number, days, original_hourly

HEAD="One Minute Report for WAWP\nSTN YYYYMMDD GG MM WS WD WGS WGD TEMP DEWP RH QNH DA RA SOL\nxxx 36 36 36 36 36 36 36 36 36 36 36\nkt deg kt deg degC degC % hPa ft mm W/m2\n"
ROW="000 20260101 00 00 5 350 /// /// 280 250 80 10100 2000 15 0\n"

class TestArchive(unittest.TestCase):
    def test_count_and_quarantine(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"000OneMinute.20260101.dat"
            p.write_text(HEAD+ROW+ROW+ROW.replace("00 00","00 01")+ROW.replace("00 00","00 01").replace("280","285")+ROW.replace("20260101","20260102"))
            rows,q,era,ok=read_day(p,dt.date(2026,1,1))
            self.assertTrue(ok)
            self.assertEqual(set(rows),{0})
            self.assertEqual(q["extra_duplicate_rows"],2)
            self.assertEqual(q["conflicting_timestamps"],1)
            self.assertEqual(q["wrong_station_date_or_time"],1)
            self.assertEqual(q["missing_timestamp_count"],1438)
            self.assertEqual(rows[0]["RA"],1.5)
            self.assertEqual(rows[0]["T"],28)
            self.assertIsNone(rows[0]["WGS"])
            self.assertIn("WAWP",era)
    def test_unknown_station_and_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"000OneMinute.20260101.dat"
            p.write_text(HEAD.replace("WAWP","WXXX")+ROW)
            rows,q,_,ok=read_day(p,dt.date(2026,1,1))
            self.assertFalse(ok)
            self.assertEqual(rows,{})
            self.assertEqual(q["non_WAWP_header"],1)
            p.write_text(HEAD.replace(" QNH"," QFF")+ROW)
            self.assertFalse(read_day(p,dt.date(2026,1,1))[3])
    def test_ranges_and_dates(self):
        self.assertEqual(number("////",10,0,500),(None,"missing"))
        self.assertEqual(number("NaN",1,0,100),(None,"invalid"))
        self.assertEqual(number("101",1,0,100),(None,"invalid"))
        self.assertEqual(len(days()),1996)
    def test_hourly_final_rain_column(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"000HLY.202601.dat"
            p.write_text("Hourly Report for WAWP\nSTN YYYYMMDD GG QFE36 QFF36 TEMP36 DEWP36 RH36 WD36 WS36 WD36 WS36 RA36\nxxx 10 10 60 60\nhPa hPa degC degC % deg kt deg kt mm\n000 20260101 00 10000 10100 280 250 80 270 5 180 3 15\n")
            self.assertEqual(original_hourly(p),{dt.datetime(2026,1,1):1.5})

if __name__=="__main__":unittest.main()
