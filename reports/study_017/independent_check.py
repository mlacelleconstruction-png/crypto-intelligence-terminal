"""Independent recomputation of study 017's committed numbers from the raw parquet files (no cit imports)."""
import pandas as pd, numpy as np
C=["BTC","ETH","SOL","XRP","BNB","DOGE","ADA","LINK"]
fund={c:pd.read_parquet(f'data/raw/binance_futures/funding/history_2y/{c}USDT.parquet') for c in C}
def opens(ds,times):
    out={}
    for c in C:
        d=pd.read_parquet(f'data/raw/binance_spot/5m/{ds}/{c}USDT.parquet',columns=['ts','open']).set_index('ts')['open']
        out[c]=d.loc[times].to_numpy()
    return pd.DataFrame(out)
ms=lambda s:int(pd.Timestamp(s,tz='UTC').timestamp()*1000)
WK=7*86400000
def f7(m): return pd.Series({c:f.loc[(f.funding_time>=m-WK)&(f.funding_time<m),'funding_rate'].sum() for c,f in fund.items()})
rows=[];cost=0.0013
for ds,first,n in (("history_2y","2024-09-23",83),("forward_2026q4","2026-09-21",11)):
    mons=[ms(first)+i*WK for i in range(n+1)]
    o=opens(ds,[m+300000 for m in mons]); lr=np.log(o/o.shift()).iloc[1:].reset_index(drop=True)
    held={h:{} for h in ("H1","H2","H3")}; prev3=[]
    for i in range(n):
        f=f7(mons[i]); hist=pd.DataFrame([f7(mons[i]-k*WK) for k in range(1,53)]); r7=f-hist.median()
        rank=f.rank(method='first'); keep=[c for c in prev3 if rank[c]<=5]
        p3=keep+[c for c in f.sort_values(kind='stable').index if c not in keep][:4-len(keep)]; prev3=p3
        picks={"H1":list(f.sort_values(kind='stable').index[:2]),"H2":list(r7.sort_values(kind='stable').index[:2]),"H3":p3}
        y=lr.loc[i]; ret=np.exp(y)-1; row={'basket':np.log1p(ret.mean())}
        for h,p in picks.items():
            w=1/len(p); tgt=pd.Series({c:(w if c in p else 0.0) for c in C}); old=pd.Series(held[h]).reindex(C).fillna(0.0)
            v=tgt*(1+ret); tot=v.sum(); net=(1-cost*(tgt-old).abs().sum())*tot
            if i==n-1: net*=1-cost
            held[h]=dict(v/tot); row[h+'_coins']='+'.join(sorted(p)); row[h+'_x']=y[p].mean()-y.mean(); row[h+'_d']=np.log(net)-row['basket']
        rows.append(row)
R=pd.DataFrame(rows); W=pd.read_csv('reports/study_017/weekly.csv')
for h in ("H1","H2","H3"):
    same=(W[h+'_coins'].apply(lambda s:'+'.join(sorted(s.split('+'))))==R[h+'_coins']).mean()
    print(h,'picks equal',same,'xbar',round(R[h+'_x'].mean()*100,4),'net',round(R[h+'_d'].mean()*100,4),'max diff',np.abs(R[h+'_x']-W[h+'_x']).max(),np.abs(R[h+'_d']-W[h+'_d']).max())
x=R.H1_x.to_numpy(); E=x-x.mean(); n=len(x); s=E@E+2*sum((1-l/5)*(E[l:]@E[:-l]) for l in range(1,5)); print('NW se %',np.sqrt(s*n/(n-1))/n*100,'plain se %',x.std(ddof=1)/n**.5*100)
