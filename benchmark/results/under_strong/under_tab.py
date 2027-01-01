import pandas as pd, numpy as np, sys
pd.set_option('display.width',250)
d=pd.read_csv(sys.argv[1])
d['D']=d.uncorrected-d.blank_median*np.minimum(1,d.blank_limit/d.uncorrected.clip(lower=1e-9))
M={'profile uncorrected':'uncorrected','profile now (B)':'corrected','profile shrinking (D)':'D','strips (version 1.0)':'strips','ImageJ straight baseline':'gel_area','ImageJ rolling ball':'rb_intden'}
w=d[d.row=='Target'].copy(); w['weak/strong %']=(w.true/1.1e7/w.strong*100).round(1)
print(w.source.value_counts().to_string()); print(w.strips_from.value_counts().to_string()); print('below blank (no value):', w.corrected.isna().sum(), 'of', len(w), '| joined:', w.joined.sum())
for k,c in M.items(): w[k]=(w[c]/w.true-1)*100
a=w.groupby(['distance','strong'])[list(M)].median().round(0); print('\nsigned error % of the weak band, median by distance and strong amount'); print(a.to_string())
w['bin']=pd.cut(w['weak/strong %'],[0,2.5,5,10,20,41],labels=['1-2.5','3-5','6-10','14-20','30-40'])
b=w.groupby('bin',observed=True)[list(M)].median().round(0); print('\nby weak band as % of the strong one (all distances)'); print(b.to_string())
c=w.groupby('bin',observed=True)[list(M)].agg(lambda s: s.abs().median()).round(0); print('\nabsolute error %, median'); print(c.to_string())
L=d[d.row=='Loading']; out=[]
for k,c2 in M.items():
    m=w[['image','lane','distance','strong','true',c2]].merge(L[['image','lane','true',c2]],on=['image','lane'],suffixes=('','_L'))
    m['x']=m[c2]/m[c2+'_L']; m['t']=m.true/m.true_L
    one=m[m.lane==1][['image','x','t']].rename(columns={'x':'x1','t':'t1'}); m=m[m.lane>1].merge(one,on='image')
    m['e']=((m.x/m.x1)/(m.t/m.t1)-1).abs()*100
    out.append(m.groupby(['distance','strong']).e.agg(['median','mean']).round(1).rename(columns=lambda s_:f'{k} {s_}'))
n=pd.concat([o for o in out if o is not None],axis=1).T; print('\nnorm err % (weak/loading vs lane 1), median and mean'); print(n.to_string())
if len(sys.argv)>2:
    with open(sys.argv[2],'w') as fh:
        for title,t in (('signed error % of the weak band, median, by distance (px) and strong band amount',a),('signed error %, median, by weak band as % of the strong one',b),('absolute error %, median',c),('norm err % (weak/loading vs lane 1)',n)):
            fh.write(title+'\n'); t.to_csv(fh); fh.write('\n')
