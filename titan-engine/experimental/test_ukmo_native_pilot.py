import unittest
from datetime import datetime,timezone
import numpy as np
import xarray as xr
from ukmo_native_pilot import parse_file,choose,crop,DOMAIN

CYCLE=datetime(2026,12,1,0,tzinfo=timezone.utc)
VALID="2026-12-01T12:00:00+00:00"
KEY="global-deterministic-10km/20261201T0000Z/20261201T1200Z-PT0012H00M-air_temperature_at_2m.nc"
def fixture():
    lat=np.arange(-8,0.01,.1);lon=np.arange(119,128.01,.1)
    return xr.Dataset({"t":(("latitude","longitude"),np.full((len(lat),len(lon)),300.),{"standard_name":"air_temperature","units":"K"})},
      coords={"latitude":("latitude",lat,{"standard_name":"latitude","units":"degrees_north"}),
              "longitude":("longitude",lon,{"standard_name":"longitude","units":"degrees_east"}),
              "time":np.datetime64("2026-12-01T12:00"),
              "forecast_reference_time":np.datetime64("2026-12-01T00:00"),
              "height":xr.DataArray(2.,attrs={"standard_name":"height","units":"m"})})
class NativeContract(unittest.TestCase):
    def test_file(self):
        self.assertEqual(parse_file(KEY,CYCLE)["lead_hours"],12)
        self.assertIsNone(parse_file(KEY.replace("0012H","0006H"),CYCLE))
        self.assertEqual(list(choose([{"key":KEY,"bytes":123}],CYCLE)[0]),["temperature_2m"])
    def test_native_crop(self):
        x,y,a,d=crop(fixture(),"temperature_2m",{"valid_utc":VALID},CYCLE)
        self.assertGreaterEqual(len(x),29);self.assertGreaterEqual(len(y),29)
        self.assertTrue(np.allclose(a,26.85));self.assertEqual(d["display_units"],"degC")
        self.assertTrue(d["cf_cycle_verified"])
        self.assertTrue(DOMAIN[0]<=x.min()<=x.max()<=DOMAIN[1])
    def test_provider_screen_level(self):
        key=KEY.replace("air_temperature_at_2m","temperature_at_screen_level")
        self.assertEqual(list(choose([{"key":key,"bytes":123}],CYCLE)[0]),["temperature_1p5m"])
        ds=fixture().assign_coords(height=xr.DataArray(1.5,attrs={"standard_name":"height","units":"m"}))
        _,_,a,d=crop(ds,"temperature_1p5m",{"valid_utc":VALID},CYCLE)
        self.assertTrue(np.allclose(a,26.85));self.assertEqual(d["vertical_level"],1.5)
        with self.assertRaisesRegex(ValueError,"scalar level"):
            crop(ds,"temperature_2m",{"valid_utc":VALID},CYCLE)
        with self.assertRaisesRegex(ValueError,"scalar level"):
            crop(fixture(),"temperature_1p5m",{"valid_utc":VALID},CYCLE)
    def test_provider_mslp(self):
        ds=fixture().drop_vars("height");ds["t"]=ds["t"]*0+101300.
        ds["t"].attrs={"standard_name":"air_pressure_at_sea_level","units":"Pa"}
        _,_,a,d=crop(ds,"mslp",{"valid_utc":VALID},CYCLE)
        self.assertTrue(np.allclose(a,1013.));self.assertEqual(d["display_units"],"hPa")
    def test_wrong_time(self):
        with self.assertRaisesRegex(ValueError,"CF valid time"):
            crop(fixture().assign_coords(time=np.datetime64("2026-12-01T09:00")),"temperature_2m",{"valid_utc":VALID},CYCLE)
    def test_wrong_level(self):
        with self.assertRaisesRegex(ValueError,"scalar level"):
            crop(fixture().drop_vars("height"),"temperature_2m",{"valid_utc":VALID},CYCLE)
    def test_unknown_rain_bounds(self):
        ds=fixture();ds["t"].attrs={"standard_name":"precipitation_amount","units":"kg m-2"}
        with self.assertRaisesRegex(ValueError,"accumulation bounds"):
            crop(ds,"rain",{"valid_utc":VALID},CYCLE)
if __name__=="__main__":unittest.main()
