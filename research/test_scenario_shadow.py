import copy
import csv
import json
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path

from scenario_shadow import Ledger, build_scenario, validate_scenario, awos_snapshot, satellite_snapshot, stamp, digest, utc

UTC=timezone.utc
ISSUE=datetime(2026,1,1,5,10,tzinfo=UTC)
ANCHOR=datetime(2026,1,1,6,tzinfo=UTC)


def scenario():
    init=datetime(2026,1,1,0,tzinfo=UTC);windows=[]
    for k in range(4):
        a=ANCHOR+timedelta(hours=k*3);w={'start_utc':stamp(a),'end_utc':stamp(a+timedelta(hours=3)),'available_proxy_utc':stamp(init+timedelta(hours=4)),'qpf_center_mm':1 if k%2==0 else 0,'qpf_local_max_mm':2,'expected_rain_occurrence':'wet' if k%2==0 else 'dry','temperature_c':28,'dewpoint_c':24,'wind_speed_kt':5,'wind_direction_deg':350,'pwat_mm':52,'rh700_pct':80,'cape_jkg':1000,'q850_gkg':13,'mfc850_micro':.2};windows.append(w)
    return build_scenario(ISSUE,init,ISSUE,windows,{'test_fixture':True})


def raw_awos(t):
    return {'schema':'titan-local-awos-v1','source':'AWOSnet','station':'WAWP','units_confirmed':True,'wind_reference':'true','timestamp_basis':'confirmed_display_clock_utc','observed_at_utc':stamp(t),'retrieved_at_utc':stamp(t+timedelta(seconds=20)),'temperature_c':29,'dewpoint_c':25,'wind_speed_kt':6,'wind_direction_deg':10,'rain_current_hour_mm':20}


class Tests(unittest.TestCase):
    def setUp(self):self.db=Ledger(':memory:');self.s=scenario();self.id=self.s['scenario_id'];self.db.issue(self.s);self.tmp=tempfile.TemporaryDirectory()
    def tearDown(self):self.db.db.close();self.tmp.cleanup()
    def csv(self,rows):
        p=Path(self.tmp.name)/'obs.csv'
        with p.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(['end_utc','rain_mm']);w.writerows(rows)
        return p
    def test_issued_immutable(self):
        changed=copy.deepcopy(self.s);changed['windows'][0]['qpf_center_mm']=3
        with self.assertRaises(ValueError):self.db.issue(changed)
        self.db.issue(self.s);self.assertEqual(self.db.db.execute('select count(*) from scenario').fetchone()[0],1)
    def test_future_vintage_rejected(self):
        x=copy.deepcopy(self.s);x['windows'][0]['available_proxy_utc']=stamp(ISSUE+timedelta(minutes=1));x.pop('scenario_id');x['scenario_id']=digest(x)
        with self.assertRaises(ValueError):validate_scenario(x)
    def test_pending_and_awos_not_label(self):
        t=ANCHOR+timedelta(hours=1);a=awos_snapshot(raw_awos(t),t+timedelta(minutes=1));self.db.observe('awos',a)
        r=self.db.assess(self.id,t+timedelta(minutes=1));self.assertEqual(r['windows'][0]['status'],'pending_window');self.assertIsNone(r['observed_any_hour_ge10mm']);self.assertEqual(r['complete_hourly_count'],0)
        self.assertEqual(r['live_context']['awos']['status'],'fresh_context')
    def test_missing_is_not_zero(self):
        t=ANCHOR+timedelta(hours=4);p=self.csv([(stamp(ANCHOR+timedelta(hours=1)),0),(stamp(ANCHOR+timedelta(hours=2)),9999)])
        self.db.hourly_import(p,'official HLY test',t);r=self.db.assess(self.id,t);self.assertEqual(r['windows'][0]['status'],'insufficient_completed_hourly_data');self.assertIsNone(r['windows'][0]['observed_rain_mm'])
    def test_completed_windows_and_heavy(self):
        p=self.csv([(stamp(ANCHOR+timedelta(hours=i)),10 if i==2 else 0) for i in range(1,13)]);t=ANCHOR+timedelta(hours=13);self.assertEqual(self.db.hourly_import(p,'official HLY test',t),12)
        r=self.db.assess(self.id,t);self.assertEqual(r['status'],'complete');self.assertTrue(r['observed_any_hour_ge10mm']);self.assertEqual([x['status'] for x in r['windows']],['rain_occurrence_supported','rain_occurrence_supported','rain_occurrence_contradicted','rain_occurrence_supported']);self.assertEqual(r['windows'][0]['observed_rain_mm'],10)
    def test_received_after_asof_not_visible(self):
        t=ANCHOR+timedelta(hours=5);p=self.csv([(stamp(ANCHOR+timedelta(hours=h)),0) for h in (1,2,3)]);self.db.hourly_import(p,'test',t)
        self.assertEqual(self.db.assess(self.id,t-timedelta(hours=1))['windows'][0]['status'],'insufficient_completed_hourly_data');self.assertEqual(self.db.assess(self.id,t)['windows'][0]['status'],'rain_occurrence_contradicted')
    def test_future_hour_rejected(self):
        p=self.csv([(stamp(ANCHOR+timedelta(hours=2)),0)])
        with self.assertRaises(ValueError):self.db.hourly_import(p,'test',ANCHOR+timedelta(hours=1))
    def test_conflicting_labels_atomic(self):
        t=ANCHOR+timedelta(hours=5);a=stamp(ANCHOR+timedelta(hours=1));b=stamp(ANCHOR+timedelta(hours=2));self.db.hourly_import(self.csv([(a,0)]),'test',t)
        with self.assertRaises(ValueError):self.db.hourly_import(self.csv([(b,1),(a,10)]),'test',t)
        self.assertEqual(self.db.db.execute('select count(*) from hourly').fetchone()[0],1)
    def test_surface_residual_circular(self):
        t=ANCHOR+timedelta(hours=3);r=awos_snapshot(raw_awos(t),t+timedelta(minutes=1));self.db.observe('awos',r)
        a=self.db.assess(self.id,t+timedelta(minutes=1))['windows'][0]['surface_residuals'];self.assertEqual(a['observed_minus_model']['wind_direction_deg'],20);self.assertEqual(a['observed_minus_model']['temperature_c'],1)
    def test_stale_and_future(self):
        t=ANCHOR+timedelta(hours=1);a=awos_snapshot(raw_awos(t),t+timedelta(minutes=1));self.db.observe('awos',a)
        self.assertEqual(self.db.assess(self.id,t+timedelta(minutes=6))['live_context']['awos']['status'],'unavailable_or_stale')
        with self.assertRaises(ValueError):awos_snapshot(raw_awos(t),t-timedelta(seconds=1))
    def test_unsupported_bearing(self):
        r=raw_awos(ANCHOR);r['wind_reference']='unverified_source_bearing';self.assertIsNone(awos_snapshot(r,ANCHOR+timedelta(minutes=1))['values']['wind_direction_deg'])
    def test_satellite_is_context(self):
        t=ANCHOR;raw={'source':'Himawari AHI B13','station':'WAWP','scan_utc':stamp(t-timedelta(minutes=20)),'available_proxy_utc':stamp(t-timedelta(minutes=10)),'received_at_utc':stamp(t),'cold_fraction50':.8,'cold_distance100_km':5,'min_bt25_K':200,'bt_cooling30_p10_K':-20};s=satellite_snapshot(raw,t);self.db.observe('satellite',s)
        r=self.db.assess(self.id,t);self.assertEqual(r['live_context']['satellite']['status'],'fresh_context');self.assertIsNone(r['observed_any_hour_ge10mm']);self.assertFalse(r['warning_or_probability_generated'])
    def test_duplicate_snapshots_idempotent(self):
        t=ANCHOR;self.db.observe('awos',awos_snapshot(raw_awos(t),t+timedelta(minutes=1)));self.db.observe('awos',awos_snapshot(raw_awos(t),t+timedelta(minutes=2)))
        self.assertEqual(self.db.db.execute('select count(*) from obs').fetchone()[0],1)
    def test_prospective_paired_judgements(self):
        t=ISSUE+timedelta(minutes=1);self.db.judge(self.id,'nwp_only','no','Model-only test',t)
        q=t+timedelta(minutes=2);self.db.observe('awos',awos_snapshot(raw_awos(q),q+timedelta(minutes=1)))
        self.db.judge(self.id,'obs_updated','yes','Observed trend test',q+timedelta(minutes=2),'supported')
        end=ANCHOR+timedelta(hours=4);self.db.hourly_import(self.csv([(stamp(ANCHOR+timedelta(hours=h)),10 if h==1 else 0) for h in (1,2,3)]),'test',end)
        r=self.db.paired_summary(end);self.assertEqual(r['counts']['pairs_scored'],1);self.assertEqual(r['counts']['paired_independent_heavy_episodes'],1);self.assertEqual(r['scores']['nwp_only']['miss'],1);self.assertEqual(r['scores']['obs_updated']['hit'],1)
    def test_late_and_unfounded_judgement_rejected(self):
        with self.assertRaises(ValueError):self.db.judge(self.id,'nwp_only','yes','late',ANCHOR)
        t=ISSUE+timedelta(minutes=1);self.db.judge(self.id,'nwp_only','no','baseline',t)
        with self.assertRaises(ValueError):self.db.judge(self.id,'obs_updated','yes','no evidence',t+timedelta(minutes=1),'supported')
        self.db.judge(self.id,'obs_updated','abstain','missing evidence',t+timedelta(minutes=2),'unconfirmed')


if __name__=='__main__':unittest.main()
