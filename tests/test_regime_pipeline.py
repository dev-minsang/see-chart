import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent))  # regime_synth
import pandas as pd
from regime_synth import make
from kospi_regime import pipeline, indicators
from kospi_regime.config import NA

def test_runs_and_regimes():
    df=make()
    r=pipeline.run_one(df)
    assert len(r)==len(df)
    assert (r['regime'].iloc[:119]==NA).all()
    vc=r['regime'].value_counts(normalize=True)
    assert set(vc.index)-{NA} <= {'UP_STRONG','UP_TURN','RANGE','DOWN_TURN','DOWN_STRONG'}
    # 상승 구간 후반엔 상승 계열, 하락 구간 후반엔 하락 계열이 다수
    up=r['regime'].iloc[480:550]; dn=r['regime'].iloc[900:1000]
    assert up.isin(['UP_STRONG','UP_TURN']).mean()>0.6, up.value_counts()
    assert dn.isin(['DOWN_STRONG','DOWN_TURN']).mean()>0.6, dn.value_counts()

def test_halt_holds_regime():
    r=pipeline.run_one(make())
    assert r['halted'].iloc[700:705].all()
    assert (r['regime'].iloc[700:705]==r['regime'].iloc[699]).all()
    assert not r[['SURGE','PLUNGE']].iloc[700:705].any().any()

def test_no_lookahead():
    df=make(); full=pipeline.run_one(df); part=pipeline.run_one(df.iloc[:1000])
    cols=['regime','ma60','adx14','slope60']
    pd.testing.assert_frame_equal(full[cols].iloc[:1000], part[cols], check_dtype=False)

def test_atr_wilder_constant():
    df=make(n=200); df['high']=df['close']+10; df['low']=df['close']-10; df['open']=df['close']
    df['close']=1000.0; df['high']=1010; df['low']=990
    ind=indicators.compute(df)
    assert abs(ind['atr14'].iloc[-1]-20)<1e-9
