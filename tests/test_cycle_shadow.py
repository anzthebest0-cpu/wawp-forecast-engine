import json
from datetime import timedelta

import numpy as np
import pytest

from src import shadow_research as s, cycle_shadow as c
from test_shadow_research import INIT,fixture,obs_at,payload


def make(stale=False,missing=False):
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20);prev=INIT-timedelta(hours=12);sha='b'*64
    prior={(m,prev):('c'*64,payload(prev,t=28.),prev+timedelta(hours=8)) for m in s.CORE}
    if missing:prior.pop((s.CORE[0],prev))
    if stale:obs={t:v for t,v in obs.items() if t<INIT-timedelta(hours=49)}
    inventory={f'shadow-source-{s.cycle_key(prev)}.zip':sha}
    data=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},inventory)
    data['cycle_distribution']=c.build(data,current,prior,sha,hist,obs,s.forecast_at,s.obs_at)
    return data,obs,hist,current,prior,sha


def test_cycle_distribution_exact_match_and_residual_calibration():
    data,obs,hist,current,prior,sha=make();p=data['cycle_distribution'];s.validate_forecast(data)
    assert len(p['vectors'])==60 and len(p['fits'])==16
    assert all(v['lead_hours']<=84 and v['lead_hours']>=18 for v in p['vectors'])
    assert all(v['calibration_active'] for v in p['vectors'] if v['parameter'] in c.CONT)
    assert all(s.parse_time(f['last_valid_utc'])<INIT for f in p['fits'])
    v=next(v for v in p['vectors'] if v['parameter']=='temperature_2m')
    assert c.mean(v['latest_members'])==pytest.approx(29.) and c.mean(v['previous_members'])==pytest.approx(28.)
    # A future observation cannot change a frozen fitted distribution.
    for h in range(13,25):obs[INIT+timedelta(hours=h)]={**obs_at(INIT),'precipitation':.3 if h<=18 else 0.}
    assert c.build(data,current,prior,sha,hist,obs,s.forecast_at,s.obs_at)==p
    assert not s.verify_forecasts([data],obs,INIT+timedelta(hours=8),{})['cycle_distribution']['scores']
    z=s.verify_forecasts([data],obs,INIT+timedelta(hours=24),{})['cycle_distribution'];assert z['support']['temperature_2m']['verified']==2
    q=next(x for x in z['scores'] if x['parameter']=='temperature_2m' and x['lead_bucket']=='all' and x['observed_regime']=='all')
    assert q['scores']['latest']==pytest.approx(2.) and q['scores']['previous']==pytest.approx(1.)
    assert q['scores']['mixed']==pytest.approx(1.25) and q['calibrated_paired_n']==2
    assert q['calibrated_scores']['latest_residual']==pytest.approx(0.)
    assert q['intervals']['0.8']['latest_residual']['coverage']==1.
    json.dumps(z,allow_nan=False)


def test_cycle_provenance_missing_and_stale_gates():
    data,obs,hist,current,prior,sha=make(stale=True)
    assert data['cycle_distribution']['vectors'] and not data['cycle_distribution']['fits'];s.validate_forecast(data)
    data,obs,hist,current,prior,sha=make(missing=True)
    assert not data['cycle_distribution']['vectors'];assert data['cycle_distribution']['withheld']=={'previous_core_missing':1}
    assert c.build(data,current,prior,None,hist,obs,s.forecast_at,s.obs_at)['withheld']=={'previous_source_unavailable':1}
    prev=INIT-timedelta(hours=12);prior={(m,prev):('c'*64,payload(prev),INIT+timedelta(hours=1)) for m in s.CORE}
    assert c.build(data,current,prior,sha,hist,obs,s.forecast_at,s.obs_at)['withheld']=={'previous_receipt_not_before_current_init':1}


def test_cycle_missing_rain_window_and_training_withholds():
    data,obs,hist,current,prior,sha=make();prev=INIT-timedelta(hours=12)
    # Prior +30 h matches latest +18 h. A null constituent is not zero.
    prior[s.CORE[0],prev][1]['hourly']['precipitation'][25]=None
    p=c.build(data,current,prior,sha,{},obs,s.forecast_at,s.obs_at)
    assert all(v['lead_hours']!=18 for v in p['vectors'])
    assert len(p['vectors'])==55 and not p['fits'] and p['withheld']['rain_cohort_missing']==1
    data['cycle_distribution']=p;s.validate_forecast(data)


def test_cycle_validation_retime_legacy_and_exact_crps():
    data,*_=make();bad=json.loads(json.dumps(data));bad['cycle_distribution']['vectors'][0]['latest_members'][0]+=1
    with pytest.raises(ValueError,match='baseline'):s.validate_forecast(bad)
    bad=json.loads(json.dumps(data));bad['cycle_distribution']['fits'][0]['samples'][0]['valid_utc']=s.timestamp(INIT)
    with pytest.raises(ValueError):s.validate_forecast(bad)
    old=json.loads(json.dumps(data));old.pop('cycle_distribution');s.validate_forecast(old)
    final=INIT+timedelta(hours=19);data['issued_at_utc']=s.timestamp(final)
    data['rows']=[r for r in data['rows'] if s.parse_time(r['valid_utc'])>final and (r['parameter']!='precipitation' or s.parse_time(r['valid_utc'])-timedelta(hours=6)>=final)]
    for r in data['rows']:r['receipt_lead_hours']=(s.parse_time(r['valid_utc'])-final).total_seconds()/3600
    s.attach_integrated(data);s.temperature_shadow.retime(data);s.temperature_regime.retime(data);s.uncertainty_shadow.retime(data);c.retime(data);s.validate_forecast(data)
    assert min(v['lead_hours'] for v in data['cycle_distribution']['vectors'])==30
    x=np.array([-1.,4.,2.]);w=np.array([.2,.3,.5]);y=2.
    assert c.crps(x,w,y)==pytest.approx(abs(x-y)@w-.5*w@abs(x[:,None]-x[None,:])@w)
