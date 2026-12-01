import numpy as np
import pandas as pd
import pytest

from scripts import research_revision_crps as r


def test_crps_empirical_distribution_and_degenerate_point():
    assert r.crps([[0.,2.]],[1.],[.5,.5])[0]==pytest.approx(.5)
    assert r.crps([[3.,3.]],[5.],[.2,.8])[0]==pytest.approx(2.)
    assert r.crps([[0.,1.]],[1.],[.75,.25])[0]==pytest.approx(.75**2)
    with pytest.raises(ValueError):r.crps([[0.,2.]],[1.],[.5,.6])
    with pytest.raises(ValueError):r.crps([[0.,np.nan]],[1.],[.5,.5])


def test_crps_fit_shrinks_and_counts_distinct_observations():
    times=pd.date_range('2026-06-01',periods=60,freq='12h',tz='UTC').to_list()
    x=np.tile(np.arange(7,dtype=float),(60,1));y=np.zeros(60)
    w=r.fit_weights(x,y,times)
    assert np.isclose(w.sum(),1) and np.all(w>=.5*r.PRIOR-1e-12)
    assert r.crps(x,y,w).mean()<r.crps(x,y,r.PRIOR).mean()
    assert r.fit_weights(x,y,[times[0]]*60) is None


def test_revision_requires_exact_prior_cycle_and_same_valid_time():
    init=pd.Timestamp('2026-06-03T00:00Z');valid=init+pd.Timedelta(hours=24)
    rows=[]
    for lag in (0,12,36):
        rows.append({'parameter':'temperature_2m','init':init-pd.Timedelta(hours=lag),'valid':valid,'split':'test','actual':25.,**dict.fromkeys(r.CORE,26.)})
    rows.append({**rows[1],'valid':valid+pd.Timedelta(hours=6)})
    p=r.pairs(pd.DataFrame(rows));assert len(p)==1 and p.iloc[0]['init']==init
    rows[1]['actual']=24.
    with pytest.raises(ValueError,match='mismatched observation'):r.pairs(pd.DataFrame(rows))
