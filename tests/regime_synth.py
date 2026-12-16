import numpy as np, pandas as pd
def make(seed=0, n=1500, drifts=None):
    rng=np.random.default_rng(seed)
    drifts = drifts or [(300,0.0),(250,0.003),(200,0.0),(250,-0.003),(250,0.001),(250,-0.0005)]
    mu=np.concatenate([np.full(k,m) for k,m in drifts])[:n]
    n=len(mu); ret=mu+rng.normal(0,0.018,n)
    close=10000*np.exp(np.cumsum(ret))
    op=close*np.exp(rng.normal(0,0.005,n)); hi=np.maximum(op,close)*np.exp(np.abs(rng.normal(0,0.008,n)))
    lo=np.minimum(op,close)*np.exp(-np.abs(rng.normal(0,0.008,n)))
    vol=rng.lognormal(12,0.4,n)
    idx=pd.bdate_range('2016-01-04',periods=n)
    df=pd.DataFrame(dict(open=op,high=hi,low=lo,close=close,volume=vol),index=idx); df['value']=df.close*df.volume
    df.iloc[700:705,df.columns.get_loc('volume')]=0
    return df
