from datetime import datetime,timedelta,timezone
import json
import numpy as np
import pytest

from src import shadow_research as s

UTC=timezone.utc
INIT=datetime(2026,11,24,0,tzinfo=UTC)


def payload(init,t=29.):
    h={'time':[(init+timedelta(hours=i)).strftime('%Y-%m-%dT%H:%M') for i in range(97)]}
    for var,value in [('temperature_2m',t),('dew_point_2m',23.),('pressure_msl',1014.),('wind_speed_10m',5.),('wind_direction_10m',350.),('precipitation',0.)]:h[var]=[value]*97
    return {'latitude':-4.338158,'longitude':121.524047,'elevation':10,'utc_offset_seconds':0,'hourly':h,'hourly_units':{k:v[0] for k,v in s.PARAMS.items()}}


def obs_at(t):return dict(zip(s.PARAMS,(27.,22.,1013.,3.,10.,0.)))


def fixture():
    obs={INIT-timedelta(hours=i):obs_at(INIT-timedelta(hours=i)) for i in range(1,24*35)}
    hist={}
    for day in range(1,35):
        for hour in (0,12):
            t=INIT.replace(hour=hour)-timedelta(days=day)
            for m in s.PREVIEW_MODEL_REGISTRY:hist[(m,t)]=('a'*64,payload(t),t+timedelta(hours=8))
    current={(m,INIT):('a'*64,payload(INIT),INIT+timedelta(hours=8)) for m in s.PREVIEW_MODEL_REGISTRY}
    return obs,hist,current


def test_cycle_selection_actual_receipt_cutoff():
    assert s.choose_init(INIT+timedelta(hours=8,minutes=20))==INIT
    assert s.choose_init(INIT+timedelta(hours=7,minutes=59))==INIT-timedelta(hours=12)
    assert s.choose_init(INIT+timedelta(hours=20,minutes=20))==INIT+timedelta(hours=12)


def test_prospective_candidates_no_leakage_and_no_backdated_rain():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    # A future observation must not be used in a training fit.
    obs[INIT+timedelta(hours=12)]={**obs_at(INIT),'temperature_2m':50.}
    r=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});assert r['awos_freshness_gate_passed']
    temp=[x for x in r['rows'] if x['parameter']=='temperature_2m' and x['method']=='quantile_map'];assert temp and all(abs(x['prediction']-27)<1e-8 for x in temp)
    assert all(s.parse_time(x['training_last_valid_utc'])<INIT for x in temp)
    assert all(s.parse_time(x['valid_utc'])>issued for x in r['rows'])
    rain=[x for x in r['rows'] if x['parameter']=='precipitation'];assert rain and all(x['candidate']=='raw_core' and x['lead_hours']>=18 for x in rain)
    assert not any('taf' in x for x in r['rows'])
    bad=json.loads(json.dumps(r));bad['rows'][0]['valid_utc']=s.timestamp(issued)
    with pytest.raises(ValueError):s.validate_forecast(bad)


def test_missing_core_or_stale_awos_never_invents_calibration():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    stale={t:y for t,y in obs.items() if t<INIT-timedelta(hours=49)}
    r=s.build_forecast(INIT,issued,'a'*64,current,hist,stale,{},{});assert not r['awos_freshness_gate_passed']
    assert r['rows'] and all(x['candidate']=='raw_core' for x in r['rows'])
    current.pop((s.CORE[0],INIT));r=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});assert r['rows']==[] and r['withheld']


def test_verify_only_issued_rows_and_matched_baselines():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    r=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});check=INIT+timedelta(hours=12)
    assert not s.verify_forecasts([r],obs,issued,{})['scores']
    obs[check]=obs_at(check)
    v=s.verify_forecasts([r],obs,check,{})
    t=next(x for x in v['scores'] if x['parameter']=='temperature_2m' and x['candidate']=='quantile_map_7_core_14d')
    assert t['n']==1 and t['candidate_loss']==pytest.approx(0) and t['paired_core_raw_loss']==pytest.approx(2)
    with pytest.raises(ValueError):s.verify_forecasts([r,r],obs,check,{})


def test_source_capture_preserves_exact_bytes(tmp_path):
    def fake(model,init,pacer):
        info={'model':model,'initialization_utc':s.timestamp(init),'status':'accepted','retrieved_at_utc':s.timestamp(init+timedelta(hours=8))}
        if model=='GEM_GLOBAL':return {**info,'status':'provider_unavailable_or_rejected'},None
        body=json.dumps(payload(init)).encode();info.update(s.inspect_response(body,model,init),sha256=s.digest(body),payload_bytes=len(body));return info,body
    m,rows=s.capture_source(INIT,tmp_path/'test.zip',fetcher=fake)
    assert len(m['records'])==9 and len(rows)==8
    assert ('GEM_GLOBAL',INIT) not in rows


def _source_result(model,init,**failure):
    info={'model':model,'initialization_utc':s.timestamp(init),'status':'accepted','retrieved_at_utc':s.timestamp(init+timedelta(hours=8))}
    if failure:return {**info,**failure},None
    body=json.dumps(payload(init)).encode()
    info.update(s.inspect_response(body,model,init),sha256=s.digest(body),payload_bytes=len(body))
    return info,body


def test_source_recovers_only_missing_core_before_freeze(tmp_path):
    calls=[];waits=[];first_bytes={}
    failures={'GFS_GLOBAL':{'status':'validation_rejected','reason':'insufficient primary data'},
              'CMA_GRAPES_GLOBAL':{'status':'provider_unavailable_or_rejected','http':404},
              'GEM_GLOBAL':{'status':'transport_error'},
              'JMA_GSM':{'status':'provider_unavailable_or_rejected','http':400,'reason':'invalid model'}}
    def fake(model,init,pacer):
        assert init==INIT
        first=model not in calls;calls.append(model)
        result=_source_result(model,init,**(failures.get(model,{}) if first else {}))
        if first and result[1] is not None:first_bytes[model]=s.digest(result[1])
        return result
    path=tmp_path/'source.zip';manifest,rows=s.capture_source(INIT,path,fetcher=fake,wait=waits.append)
    status=s.source_status(manifest)
    assert waits==[60] and len(calls)==11 and calls.count('GFS_GLOBAL')==calls.count('CMA_GRAPES_GLOBAL')==2
    assert status['core_accepted']==status['core_expected']==7 and status['missing_core']==[]
    assert set(status['recovered_models'])=={'GFS_GLOBAL','CMA_GRAPES_GLOBAL'}
    assert set(status['retried_models'])==set(status['recovered_models'])
    assert all(rows[m,INIT][0]==sha and calls.count(m)==1 for m,sha in first_bytes.items())
    assert len(rows)==7
    before=path.read_bytes()
    with pytest.raises(FileExistsError):s.capture_source(INIT,path,fetcher=fake,wait=waits.append)
    assert path.read_bytes()==before and len(calls)==11


@pytest.mark.parametrize('rate_limit_on_retry',[False,True])
def test_source_rate_limit_stops_acquisition_and_retry(tmp_path,rate_limit_on_retry):
    calls=[];waits=[]
    def fake(model,init,pacer):
        first=model not in calls;calls.append(model)
        if not rate_limit_on_retry and model=='ICON_SEAMLESS':return _source_result(model,init,status='rate_limited',http=429)
        if model in ('GFS_GLOBAL','CMA_GRAPES_GLOBAL'):
            return _source_result(model,init,**({'status':'transport_error'} if first else {'status':'rate_limited','http':429}))
        return _source_result(model,init)
    manifest,rows=s.capture_source(INIT,tmp_path/'source.zip',fetcher=fake,wait=waits.append)
    status=s.source_status(manifest)
    if rate_limit_on_retry:
        assert waits==[60] and len(calls)==10 and len(status['retried_models'])==1
    else:
        assert waits==[] and len(calls)==3 and status['retried_models']==[]
        assert status['final_status_by_model']['UKMO_GLOBAL_10KM']=='not_attempted_rate_limit'
    assert status['core_accepted']<7 and not status['recovered_models']


def test_source_retry_is_bounded_and_permanent_failures_are_not_retried(tmp_path):
    calls=[];waits=[]
    def fake(model,init,pacer):
        calls.append(model)
        if model=='GFS_GLOBAL':return _source_result(model,init,status='validation_rejected',reason='primary parameter unit mismatch')
        if model=='ICON_SEAMLESS':return _source_result(model,init,status='provider_unavailable_or_rejected',http=400,reason='invalid model')
        return _source_result(model,init,status='transport_error')
    manifest,rows=s.capture_source(INIT,tmp_path/'source.zip',fetcher=fake,wait=waits.append)
    assert not rows and waits==[60] and len(calls)==12
    assert calls.count('GFS_GLOBAL')==calls.count('ICON_SEAMLESS')==1
    assert len(s.source_status(manifest)['retried_models'])==3
    assert not s.source_status(manifest)['recovered_models']
    assert s._retryable_source_failure({'status':'provider_unavailable_or_rejected','http':400,'reason':'No data available for requested run'})


def test_diurnal_bias_additive_with_time_of_day_shrinkage():
    rows=[]
    for d in range(1,15):
        rows.extend([(INIT-timedelta(days=d),1010.,[1012.]*7),(INIT-timedelta(days=d)+timedelta(hours=6),1010.,[1010.]*7)])
    assert s.fit_predict(rows,[1014.]*7,s.CORE,'pressure_msl','diurnal_bias',INIT)==pytest.approx(1012.5)
    assert s.fit_predict(rows,[1014.]*7,s.CORE,'pressure_msl','diurnal_bias',INIT+timedelta(hours=6))==pytest.approx(1013.5)
    assert s.fit_predict(rows,[1014.]*7,s.CORE,'pressure_msl','diurnal_bias',INIT+timedelta(hours=3))==pytest.approx(1013.)
    obs,hist,current=fixture();r=s.build_forecast(INIT,INIT+timedelta(hours=8,minutes=20),'a'*64,current,hist,obs,{},{});diurnal=[x for x in r['rows'] if x['method']=='diurnal_bias' and x['parameter'] in s.DIURNAL_WINDOWS]
    assert diurnal and {x['parameter'] for x in diurnal}==set(s.DIURNAL_WINDOWS)
    assert all(x['window_days']==s.DIURNAL_WINDOWS[x['parameter']][x['lead_bucket']] for x in diurnal)
    assert any(x['method']=='median_bias' for x in r['rows']) and any(x['method']=='mae_weighted' for x in r['rows'])
    bad=json.loads(json.dumps(r));next(x for x in bad['rows'] if x['method']=='diurnal_bias')['window_days']=45
    with pytest.raises(ValueError):s.validate_forecast(bad)


def test_hourly_diurnal_wind_matches_replay_and_keeps_paired_raw():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    r=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});w=[x for x in r['rows'] if x['candidate']==s.WIND_HOURLY_CANDIDATE]
    assert len(w)==88 and {x['lead_hours'] for x in w}==set(range(9,97))
    assert all(x['prediction']==pytest.approx(3.) and x['raw_core']==pytest.approx(5.) and x['window_days']==14 for x in w)
    assert all(s.parse_time(x['training_last_valid_utc'])<INIT for x in w)
    assert all(x['lead_hours'] in s.WIND_HOURLY_GROUPS[x['lead_bucket']] for x in w)
    bad=json.loads(json.dumps(r));next(x for x in bad['rows'] if x['candidate']==s.WIND_HOURLY_CANDIDATE)['window_days']=7
    with pytest.raises(ValueError):s.validate_forecast(bad)


def test_nighttime_spread_is_derived_and_never_visibility():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    r=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});x=[a for a in r['rows'] if a['candidate']==s.SPREAD_CANDIDATE]
    assert x and all(a['parameter']==s.SPREAD and 0<=a['prediction']<=85 for a in x)
    assert all(a['prediction']==pytest.approx(5.) and a['raw_core']==pytest.approx(6.) for a in x)
    assert all((s.parse_time(a['valid_utc']).hour+8)%24 in (*range(19,24),*range(0,8)) for a in x)
    assert all(s.parse_time(a['training_last_valid_utc'])<INIT for a in x)
    assert all('visibility' not in a['parameter'] for a in r['rows'])
    bad=json.loads(json.dumps(r));next(a for a in bad['rows'] if a['candidate']==s.SPREAD_CANDIDATE)['parameter']='wind_speed_10m'
    with pytest.raises(ValueError):s.validate_forecast(bad)


def test_west_sector_adaptive_frequency_and_blend():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    assert s.west_sector(0,None)==0 and s.west_sector(3,None) is None and s.west_sector(None,270) is None
    assert s.west_sector(2,225)==1 and s.west_sector(2,315)==1 and s.west_sector(2,316)==0
    for o in obs.values():o['wind_direction_10m']=270
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});rows=[r for r in f['rows'] if r['parameter']==s.WEST_SECTOR]
    assert rows and len(rows)==176 and all(r['training_n']==30 and r['raw_core']==pytest.approx(0.) for r in rows)
    assert all(r['prediction']==pytest.approx(1. if r['method']=='local_frequency' else .75) for r in rows)
    assert all(s.parse_time(r['training_last_valid_utc'])<INIT for r in rows)
    bad=json.loads(json.dumps(f));next(r for r in bad['rows'] if r['candidate']=='blend25_model75_recent30_sector')['prediction']=.6
    with pytest.raises(ValueError):s.validate_forecast(bad)
    target=INIT+timedelta(hours=9);obs[target]={**obs_at(target),'wind_direction_10m':270}
    v=s.verify_forecasts([f],obs,target,{})
    z=next(r for r in v['scores'] if r['parameter']==s.WEST_SECTOR and r['candidate']=='blend25_model75_recent30_sector');assert z['metric']=='Brier' and z['candidate_loss']==pytest.approx(.0625) and z['paired_core_raw_loss']==pytest.approx(1.)
    bad=json.loads(json.dumps(f));next(x for x in bad['rows'] if x['candidate']==s.WIND_HOURLY_CANDIDATE)['method']='mean_bias'
    with pytest.raises(ValueError):s.validate_forecast(bad)


def test_integrated_vector_uses_exact_same_core_and_forecast_only_guard():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    # Simulate a 6h majority wet forecast ending at +18h and dry at +24h.
    for m in s.PREVIEW_MODEL_REGISTRY:
        current[(m,INIT)][1]['hourly']['precipitation'][13:19]=[.2]*6
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    vec=f['integrated']['vectors'];assert len(vec)==14
    wet=next(v for v in vec if v['lead_hours']==18)
    dry=next(v for v in vec if v['lead_hours']==24)
    assert wet['forecast_wet_guard'] and wet['raw']['precipitation']==pytest.approx(1)
    assert wet['guarded']==wet['raw'] and dry['guarded']==dry['corrected']
    assert all(v['fits']['wind_speed_10m']['candidate']==s.WIND_HOURLY_CANDIDATE for v in vec)
    assert wet['fits']['pressure_msl']['window_days']==21 and wet['corrected']['pressure_msl']==pytest.approx(1013)
    assert wet['fits']['dew_point_2m']['window_days']==14 and wet['corrected']['dew_point_2m']==pytest.approx(22)
    assert wet['corrected']['wind_speed_10m']==pytest.approx(3)
    assert set(wet['raw'])==set(s.PARAMS) and wet['raw']['temperature_2m']==wet['corrected']['temperature_2m']
    assert all(s.parse_time(v['valid_utc'])-timedelta(hours=6)>=issued for v in vec)
    # An observed future wet label cannot change a prospective guard.
    obs[INIT+timedelta(hours=24)]={**obs_at(INIT),'precipitation':20.}
    f2=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});assert f2['integrated']==f['integrated']
    bad=json.loads(json.dumps(f));bad['integrated']['vectors'][0]['guarded']['pressure_msl']+=1
    with pytest.raises(ValueError,match='integrated vector'):s.validate_forecast(bad)


def test_integrated_fallback_coherence_legacy_and_final_issue_filter():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    # Raw dewpoint can be <= T while a fitted positive correction exceeds T.
    for y in obs.values():y['dew_point_2m']=28.;y['temperature_2m']=30.
    for m in s.PREVIEW_MODEL_REGISTRY:
        current[(m,INIT)][1]['hourly']['temperature_2m']=[25.]*97
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    assert f['integrated']['vectors'] and all(v['dewpoint_capped'] and v['corrected']['dew_point_2m']==pytest.approx(25.) for v in f['integrated']['vectors'])
    legacy=json.loads(json.dumps(f));legacy.pop('integrated')
    assert s.validate_forecast(legacy)==legacy
    stale={t:y for t,y in obs.items() if t<INIT-timedelta(hours=49)}
    z=s.build_forecast(INIT,issued,'a'*64,current,hist,stale,{},{});assert z['integrated']['vectors']
    assert all(v['raw']==v['corrected']==v['guarded'] and not any(x['active'] for x in v['fits'].values()) for v in z['integrated']['vectors'])
    # Rebuild only from surviving final-issuance rows after a slow fit.
    final=INIT+timedelta(hours=19)
    f['issued_at_utc']=s.timestamp(final)
    f['rows']=[r for r in f['rows'] if s.parse_time(r['valid_utc'])>final and (r['parameter']!='precipitation' or s.parse_time(r['valid_utc'])-timedelta(hours=6)>=final)]
    for r in f['rows']:r['receipt_lead_hours']=(s.parse_time(r['valid_utc'])-final).total_seconds()/3600
    s.attach_integrated(f)
    s.temperature_shadow.retime(f)
    s.temperature_regime.retime(f)
    s.uncertainty_shadow.retime(f)
    assert all(v['lead_hours']>=30 for v in f['integrated']['vectors'])
    s.validate_forecast(f)


def test_integrated_verification_common_wet_dry_no_future_observation():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    for m in s.PREVIEW_MODEL_REGISTRY:current[(m,INIT)][1]['hourly']['precipitation'][13:19]=[.2]*6
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{});v=f['integrated']['vectors']
    for h in range(13,25):obs[INIT+timedelta(hours=h)]={**obs_at(INIT),'precipitation':.3 if h<=18 else 0.}
    before=s.verify_forecasts([f],obs,issued,{})['integrated']
    assert before['verified_vectors']==0 and before['pending_or_unobserved_vectors']==len(v)
    result=s.verify_forecasts([f],obs,INIT+timedelta(hours=24),{})['integrated']
    assert result['verified_vectors']==2 and result['distinct_wet_valid_times']==1
    assert result['all_three_fits_active_vectors']==2 and not result['review_minimum_sample_met']
    q=next(x for x in result['scores'] if x['parameter']=='pressure_msl' and x['lead_bucket']=='all' and x['observed_regime']=='wet')
    assert q['loss']['raw']==pytest.approx(1) and q['loss']['corrected']==pytest.approx(0) and q['loss']['guarded']==pytest.approx(1)
    j=next(x for x in result['joint_scores'] if x['lead_bucket']=='all' and x['observed_regime']=='all')
    assert j['guard_hits']==1 and j['guard_misses']==0 and j['guard_false_alarms']==0
    # Removing one observation constituent excludes the entire joint vector.
    obs[INIT+timedelta(hours=24)]['dew_point_2m']=None
    assert s.verify_forecasts([f],obs,INIT+timedelta(hours=24),{})['integrated']['verified_vectors']==1


def test_frozen_temperature_portfolio_exact_candidates_and_verification():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    # Deliberately different IFS feeds and other model values.
    for i,m in enumerate(s.CORE):
        current[m,INIT][1]['hourly']['temperature_2m']=[24.+i]*97
    p=s.temperature_shadow
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    vec=f['temperature_portfolio']['vectors'];assert len(vec)==14
    assert f['temperature_portfolio']['weights_sha256']==p.CONFIG_SHA256
    for v in vec:
        assert set(v['predictions'])==set(p.METHODS)
        assert v['predictions']['high_raw']==pytest.approx(np.mean([v['member_values'][m] for m in p.HIGH]))
        assert v['predictions']['dual_daynight']==pytest.approx(sum(v['member_values'][m]*w for m,w in p.FITS[v['lead_bucket'],v['local_period'],'dual']['weights'].items()))
        assert v['predictions']['high_daynight']==pytest.approx(sum(v['member_values'][m]*w for m,w in p.FITS[v['lead_bucket'],v['local_period'],'high']['weights'].items()))
        assert s.parse_time(v['valid_utc'])-timedelta(hours=6)>=issued
    assert {v['local_period'] for v in vec}=={'day','night'}
    # Actual future observations cannot affect fixed predictions.
    for h in range(13,25):obs[INIT+timedelta(hours=h)]={**obs_at(INIT),'temperature_2m':25.,'precipitation':.3 if h<=18 else 0.}
    assert s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['temperature_portfolio']==f['temperature_portfolio']
    z=s.verify_forecasts([f],obs,INIT+timedelta(hours=24),{})['temperature_portfolio']
    assert z['verified_vectors']==2 and z['distinct_wet_valid_times']==1
    assert not z['review_minimum_sample_met']
    q=next(m for m in z['scores'] if m['lead_bucket']=='all' and m['regime']=='all')
    assert q['MAE']['high_daynight']==pytest.approx(np.mean([abs(v['predictions']['high_daynight']-25.) for v in vec[:2]]))
    bad=json.loads(json.dumps(f));bad['temperature_portfolio']['vectors'][0]['predictions']['high_daynight']+=.1
    with pytest.raises(ValueError,match='temperature portfolio'):s.validate_forecast(bad)
    old=json.loads(json.dumps(f));old.pop('temperature_portfolio');old.pop('temperature_regime_attribution');s.validate_forecast(old)
    assert s.verify_forecasts([old],obs,INIT+timedelta(hours=24),{})['temperature_portfolio']['issued_vectors']==0


def test_temperature_portfolio_withholds_stale_missing_or_partial_rain():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    stale={t:v for t,v in obs.items() if t<INIT-timedelta(hours=49)}
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,stale,{}, {})['temperature_portfolio']['vectors']
    current[s.CORE[0],INIT][1]['hourly']['precipitation'][13]=None
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})
    assert 18 not in [v['lead_hours'] for v in f['temperature_portfolio']['vectors']]
    assert 24 in [v['lead_hours'] for v in f['temperature_portfolio']['vectors']]
    current.pop((s.CORE[0],INIT))
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['temperature_portfolio']['vectors']


def test_uncertainty_replay_quantile_rules_and_support():
    u=s.uncertainty_shadow;rr=np.arange(-10,11,dtype=float)
    q=u.quantile_levels(rr)
    for label,level in u.LEVELS.items():
        assert q[label]=={'signed_lower':float(np.quantile(rr,(1-level)/2,method='lower')),
                          'signed_upper':float(np.quantile(rr,(1+level)/2,method='higher')),
                          'symmetric_radius':float(np.quantile(abs(rr),level,method='higher'))}
    assert u.bounds('wind_speed_10m',1,-3,-2)==[0,0]
    assert u.interval_loss(5,[1,3],.8)==pytest.approx((False,2,22,False,True))
    cases=[(INIT-timedelta(days=d,hours=h),3.,[5.]*7) for d in range(1,16) for h in (0,6,12)]
    assert u.fit('wind_speed_10m','12-24h',cases,INIT,INIT-timedelta(hours=1))['distinct_valid_times']==45
    # Overlapping model runs cannot qualify with only 14 distinct times.
    assert u.fit('wind_speed_10m','12-24h',cases[:14]*4,INIT,INIT-timedelta(hours=1)) is None
    with pytest.raises(ValueError,match='future uncertainty training'):
        u.fit('wind_speed_10m','12-24h',cases+[(INIT,3.,[5.]*7)],INIT,INIT-timedelta(hours=1))


def test_uncertainty_portfolio_paired_raw_and_no_future_observations():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20);u=s.uncertainty_shadow
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    p=f['uncertainty_portfolio'];assert len(p['vectors'])==30 and len(p['fits'])==8
    assert p['fixed_evidence_sha256']==u.EVIDENCE_SHA256
    for v in p['vectors']:
        target=1013. if v['parameter']=='pressure_msl' else 3.
        raw=1014. if v['parameter']=='pressure_msl' else 5.
        assert v['raw_core']==pytest.approx(raw) and v['member_range']==pytest.approx([raw,raw])
        assert v['intervals']['80']['rolling30_signed']==pytest.approx([target,target])
        assert v['intervals']['90']['rolling30_signed']==pytest.approx([target,target])
        assert v['intervals']['80']['fixed_empirical']==pytest.approx(u.bounds(v['parameter'],raw,-u.FIXED[v['parameter']][v['lead_bucket']][0],u.FIXED[v['parameter']][v['lead_bucket']][0]))
    for h in range(13,25):obs[INIT+timedelta(hours=h)]={**obs_at(INIT),'precipitation':.3 if h<=18 else 0.}
    obs[INIT+timedelta(hours=12)]=obs_at(INIT)  # preceding six-hour rain incomplete
    assert s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['uncertainty_portfolio']==p
    before=s.verify_forecasts([f],obs,issued,{})['uncertainty_portfolio'];assert not before['scores']
    z=s.verify_forecasts([f],obs,INIT+timedelta(hours=24),{})['uncertainty_portfolio']
    assert all(x['verified_vectors']==3 and x['distinct_wet_valid_times']==1 and not x['review_minimum_sample_met'] for x in z['support'].values())
    for param in u.PARAMS:
        q=next(x for x in z['scores'] if x['parameter']==param and x['lead_axis']=='all' and x['observed_regime']=='all' and x['nominal_level']==.8)
        assert q['metrics']['rolling30_signed']['coverage']==1 and q['metrics']['member_range']['coverage']==0
        assert q['metrics']['rolling30_signed']['interval_score']==pytest.approx(0)
        assert q['metrics']['rolling30_signed']['ci95_vs_fixed'] is None
    assert {x['observed_regime'] for x in z['scores']}=={'all','unknown','wet','dry'}
    bad=json.loads(json.dumps(f));bad['uncertainty_portfolio']['vectors'][0]['intervals']['80']['rolling30_signed'][0]+=1
    with pytest.raises(ValueError,match='uncertainty vector'):s.validate_forecast(bad)
    bad=json.loads(json.dumps(f));bad['uncertainty_portfolio']['fits'][0]['last_valid_utc']=s.timestamp(INIT)
    with pytest.raises(ValueError,match='uncertainty fit'):s.validate_forecast(bad)
    old=json.loads(json.dumps(f));old.pop('uncertainty_portfolio');s.validate_forecast(old)
    assert not s.verify_forecasts([old],obs,INIT+timedelta(hours=24),{})['uncertainty_portfolio']['scores']


def test_uncertainty_withholds_missing_core_stale_target_and_small_history():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    stale={t:v for t,v in obs.items() if t<INIT-timedelta(hours=49)}
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,stale,{}, {})['uncertainty_portfolio']['vectors']
    for t,y in obs.items():
        if t>=INIT-timedelta(hours=49):y['wind_speed_10m']=None
    p=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['uncertainty_portfolio']
    assert {v['parameter'] for v in p['vectors']}=={'pressure_msl'}
    assert not s.build_forecast(INIT,issued,'a'*64,current,{},obs,{}, {})['uncertainty_portfolio']['vectors']
    current.pop((s.CORE[0],INIT))
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['uncertainty_portfolio']['vectors']


def test_uncertainty_week_block_and_retime():
    u=s.uncertainty_shadow;cases=[(INIT+timedelta(days=d),None,None,None) for d in (0,1,8,15)]
    assert u.weekly_delta_ci(cases,[2,2,2,2])==[2,2]
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    final=INIT+timedelta(hours=19);f['issued_at_utc']=s.timestamp(final)
    f['rows']=[r for r in f['rows'] if s.parse_time(r['valid_utc'])>final and (r['parameter']!='precipitation' or s.parse_time(r['valid_utc'])-timedelta(hours=6)>=final)]
    for r in f['rows']:r['receipt_lead_hours']=(s.parse_time(r['valid_utc'])-final).total_seconds()/3600
    s.attach_integrated(f);s.temperature_shadow.retime(f);s.temperature_regime.retime(f);u.retime(f);s.validate_forecast(f)
    assert min(v['lead_hours'] for v in f['uncertainty_portfolio']['vectors'])==24
    assert all(v['receipt_lead_hours']==v['lead_hours']-19 for v in f['uncertainty_portfolio']['vectors'])
    assert all(v['forecast_rain_vote'] is None for v in f['uncertainty_portfolio']['vectors'] if v['lead_hours']==24)


def test_temperature_regime_matches_frozen_lead_and_daynight_cohort():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20);r=s.temperature_regime;t=s.temperature_shadow
    for i,m in enumerate(s.CORE):
        current[m,INIT][1]['hourly']['temperature_2m']=[24.+i]*97
    # Mixed forecast rain at +18, wet at +24, otherwise dry.
    current[s.CORE[0],INIT][1]['hourly']['precipitation'][13:19]=[.2]*6
    for m in s.CORE:current[m,INIT][1]['hourly']['precipitation'][19:25]=[.2]*6
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    v=f['temperature_portfolio']['vectors'];a=f['temperature_regime_attribution']
    assert len(v)==len(a['vectors'])==14 and len(r.FITS)==8
    assert a['daynight_weights_sha256']==t.CONFIG_SHA256 and a['lead_weights_sha256']==r.CONFIG_SHA256
    for base,extra in zip(v,a['vectors']):
        assert extra['valid_utc']==base['valid_utc']
        for c in ('dual','high'):
            assert extra['lead_predictions'][c+'_lead']==pytest.approx(sum(base['member_values'][m]*w for m,w in r.FITS[base['lead_bucket'],c]['weights'].items()))
    assert [x['forecast_regime'] for x in a['vectors'][:3]]==['mixed_signal','wet_signal','dry_signal']
    assert r.forecast_regime(.5-1e-12)=='wet_signal'
    # Changing future observed rain cannot alter the forecast-known diagnostic or weights.
    for h in range(13,25):obs[INIT+timedelta(hours=h)]={**obs_at(INIT),'precipitation':.3 if h<=18 else 0.}
    assert s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['temperature_regime_attribution']==a
    before=s.verify_forecasts([f],obs,issued,{})['temperature_regime_attribution'];assert not before['scores']
    z=s.verify_forecasts([f],obs,INIT+timedelta(hours=24),{})['temperature_regime_attribution']
    assert z['verified_vectors']==2 and z['distinct_wet_valid_times']==1 and not z['review_minimum_sample_met']
    q=next(x for x in z['scores'] if x['lead_axis']=='all' and x['regime']=='all')
    assert set(q['MAE'])==set(r.METHODS)
    assert q['contrasts']['dual_daynight_vs_lead']['mae_reduction_c']==pytest.approx(q['MAE']['dual_lead']-q['MAE']['dual_daynight'])
    assert {'forecast_mixed_signal','forecast_wet_signal','observed_wet','observed_dry'}<=set(x['regime'] for x in z['scores'])
    bad=json.loads(json.dumps(f));bad['temperature_regime_attribution']['vectors'][0]['lead_predictions']['dual_lead']+=1
    with pytest.raises(ValueError,match='regime attribution'):s.validate_forecast(bad)
    bad=json.loads(json.dumps(f));bad['temperature_regime_attribution']['vectors'].pop();
    with pytest.raises(ValueError,match='regime attribution'):s.validate_forecast(bad)
    old=json.loads(json.dumps(f));old.pop('temperature_regime_attribution');s.validate_forecast(old)
    assert s.verify_forecasts([old],obs,INIT+timedelta(hours=24),{})['temperature_regime_attribution']['issued_vectors']==0


def test_temperature_regime_preserves_missing_core_and_final_issue_gates():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20);r=s.temperature_regime
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    final=INIT+timedelta(hours=19);f['issued_at_utc']=s.timestamp(final)
    f['rows']=[x for x in f['rows'] if s.parse_time(x['valid_utc'])>final and (x['parameter']!='precipitation' or s.parse_time(x['valid_utc'])-timedelta(hours=6)>=final)]
    for x in f['rows']:x['receipt_lead_hours']=(s.parse_time(x['valid_utc'])-final).total_seconds()/3600
    s.attach_integrated(f);s.temperature_shadow.retime(f);r.retime(f);s.uncertainty_shadow.retime(f);s.validate_forecast(f)
    assert len(f['temperature_portfolio']['vectors'])==len(f['temperature_regime_attribution']['vectors'])==12
    assert all(s.parse_time(x['valid_utc'])>=INIT+timedelta(hours=30) for x in f['temperature_regime_attribution']['vectors'])
    stale={k:v for k,v in obs.items() if k<INIT-timedelta(hours=49)}
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,stale,{}, {})['temperature_regime_attribution']['vectors']
    current.pop((s.CORE[0],INIT))
    assert not s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{}, {})['temperature_regime_attribution']['vectors']


def test_matching_classifies_elapsed_future_and_archive_gaps():
    now=INIT+timedelta(hours=12)
    obs={INIT+timedelta(hours=h):obs_at(INIT) for h in (0,1,3,4,5,6,7,8)}
    # A future record must never extend the usable archive window.
    obs[now+timedelta(hours=1)]=obs_at(INIT)
    bounds=s.observation_window(obs,now)
    def reason(h, usable=True, rain=False):
        return s.match_reason(obs,now,bounds,INIT+timedelta(hours=h),rain_window=rain,usable=usable)
    assert reason(13)=='future_valid'
    assert reason(9)=='awaiting_awos'
    assert reason(-1)=='before_awos_archive'
    assert reason(2)=='missing_awos_hour'
    assert reason(6,rain=True)=='missing_awos_hour'
    assert reason(8,rain=True)=='matched'
    assert reason(3,usable=False)=='invalid_or_unavailable_observation'
    assert reason(3,rain=True)=='before_awos_archive'
    assert s.match_reason({},now,(None,None),INIT)=='no_awos_archive'


def test_matching_counts_reconcile_without_changing_scores():
    obs,hist,current=fixture();issued=INIT+timedelta(hours=8,minutes=20)
    f=s.build_forecast(INIT,issued,'a'*64,current,hist,obs,{},{})
    now=INIT+timedelta(hours=48)
    for h in range(9,25):obs[INIT+timedelta(hours=h)]=obs_at(INIT)
    # A missing interior hour and an invalid parameter are not archive latency.
    del obs[INIT+timedelta(hours=17)]
    obs[INIT+timedelta(hours=24)]={**obs_at(INIT),'temperature_2m':None}
    report=s.verify_forecasts([f],obs,now,{})
    for result,pending_key in ((report,'pending_or_unobserved_rows'),(report['integrated'],'pending_or_unobserved_vectors')):
        m=result['matching']
        assert m['total']==sum(m[k] for k in s.MATCHING_REASONS)
        assert m['elapsed']==m['total']-m['future_valid']
        assert result[pending_key]==m['total']-m['matched']
        assert m['awaiting_awos']>0 and m['missing_awos_hour']>0
        assert m['invalid_or_unavailable_observation']>0 and m['future_valid']>0
    assert report['matching']['total']==len(f['rows'])
    assert report['matching']['matched']==sum(x['n'] for x in report['scores'])
    assert report['integrated']['matching']['matched']==report['integrated']['verified_vectors']

