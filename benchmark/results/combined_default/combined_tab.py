import pandas as pd, numpy as np
pd.set_option('display.width',250)
M={'lane profile alone':'profile','strips alone':'strips','combined R1':'R1','combined R2':'R2','combined R3':'R3'}
_read=pd.read_csv
def read3(path,*a,**k):
    d=_read(path,*a,**k)
    if 's_level' not in d.columns: return d
    d['q']=(d.s_level-d.p_level)/d.noise
    trip=(d.q>1)|d.strips.isna()
    if 'blank' in path: rowtrip=trip
    else:
        share=trip.groupby([d.image,d.row]).transform('mean'); nostrip=d.strips.isna().groupby([d.image,d.row]).transform('any')
        rowtrip=(share>=0.25)|nostrip
    d['R3_method']=np.where(rowtrip|d.strips.isna(),'profile','strips'); d['R3']=np.where(d.R3_method=='strips',d.strips,d.profile)
    return d
pd.read_csv=read3
out=open('comb/combined_tables.csv','w')
def emit(title,t):
    print('\n'+title); print(t.to_string()); out.write(title+'\n'); t.to_csv(out); out.write('\n')
r=pd.read_csv('comb/real.csv')
t=pd.DataFrame({'R1':r.R1_method.value_counts(),'R2':r.R2_method.value_counts(),'R3':r.R3_method.value_counts()}).fillna(0).astype(int); emit('234 real boxes: boxes per method',t)
rr=r.groupby(['image','row']).R3_method.first().value_counts(); emit('60 real band rows: rows per method under R3',rr.to_frame('rows'))
emit('234 real boxes: R1 by what the two methods found (rows: lane profile ends; columns: strips)', pd.crosstab(r.p_from.str.replace('lane profile: ','')+np.where(r.joined,' (two bands)',''), r.s_from.fillna('no strip')))
d=r[(r.strips>0)&(r.profile>0)]; emit('234 real boxes: R1 value against lane profile alone and strips alone, % difference, median / 90th percentile of |difference|',
  pd.DataFrame({'vs lane profile':[(d.R1/d.profile-1).abs().median()*100,(d.R1/d.profile-1).abs().quantile(.9)*100],'vs strips':[(d.R1/d.strips-1).abs().median()*100,(d.R1/d.strips-1).abs().quantile(.9)*100]},index=['median','p90']).round(1))
e=pd.read_csv('comb/setE.csv')
S=pd.DataFrame({k:(e[c]/e.true-1)*100 for k,c in M.items()}); g=S.groupby(e.step)
a=g.median().round(1); a.insert(0,'peak / noise',e.groupby('step').peak_sigma.median()); a['R1 share strips %']=(e.R1_method=='strips').groupby(e.step).mean().mul(100).round(0); a['R3 share strips %']=(e.R3_method=='strips').groupby(e.step).mean().mul(100).round(0)
emit('Set E (1,152 bands on 10 real blots): signed error %, median per step',a)
emit('Set E: absolute error %, median per step',g.agg(lambda s:s.abs().median()).round(1))
emit('Set E: signed error %, mean per step',g.mean().round(1))
u=pd.read_csv('comb/under.csv'); u['set']=np.where(u.image.str.contains('_b'),'under_between','under_open')
for name,x in u.groupby('set'):
    w=x[x.row=='Target']; L=x[x.row=='Loading']
    S=pd.DataFrame({k:(w[c]/w.true-1)*100 for k,c in M.items()}); g=S.groupby(w.distance)
    a=g.median().round(0); a['R1 share strips %']=(w.R1_method=='strips').groupby(w.distance).mean().mul(100).round(0); a['R3 share strips %']=(w.R3_method=='strips').groupby(w.distance).mean().mul(100).round(0); a['boxes with no strips value']=w.strips.isna().groupby(w.distance).sum()
    emit(f'{name}: signed error % of the weak band, median by distance',a)
    emit(f'{name}: absolute error % of the weak band, median by distance',g.agg(lambda s:s.abs().median()).round(0))
    res={}
    for k,c in M.items():
        m=w[['image','lane','distance','true',c]].merge(L[['image','lane','true',c]],on=['image','lane'],suffixes=('','_L')); m['x']=m[c]/m[c+'_L']; m['t']=m.true/m.true_L
        one=m[m.lane==1][['image','x','t']].rename(columns={'x':'x1','t':'t1'}); m=m[m.lane>1].merge(one,on='image'); m['e']=((m.x/m.x1)/(m.t/m.t1)-1).abs()*100
        res[k]=m.groupby('distance').e.median()
    emit(f'{name}: error of weak/loading against lane 1 %, median by distance',pd.DataFrame(res).round(1))
m=pd.read_csv('comb/me2.csv'); ij=pd.read_csv('/mnt/project-files/faint-band-imagej-vs-app/faint_band_values.csv'); ij=ij[ij.blot.str.startswith('MAP3K2me2')]; m['ImageJ area']=ij.imagej_area.values
t=m[['lane','R1_method','R1','R2_method','R2','R3_method','R3','q','profile','strips','ImageJ area']].round(0).set_index('lane')
for c in ('R1','R2','R3'): t[c+' % of max']=(t[c]/t[c].max()*100).round(0)
t['ImageJ % of max']=(t['ImageJ area']/t['ImageJ area'].max()*100).round(0); emit('MAP3K2me2 9 s: method and value per lane',t)
emit('MAP3K2me2 9 s: correlation with ImageJ (r)',pd.DataFrame({k:[m[c].corr(m['ImageJ area'])] for k,c in M.items()},index=['r']).round(2))
b=pd.read_csv('comb/blank.csv')
t=pd.DataFrame({k:[(b[c]>0).mean()*100, (b[c]>0).groupby(b.image).mean().min()*100, (b[c]>0).groupby(b.image).mean().max()*100, b[c].median()/b.profile.quantile(.5)] for k,c in M.items()},index=['share above zero %','lowest image %','highest image %','median, in units of the lane-profile blank median']).round(1)
emit(f'Blank boxes on the 24 samples ({len(b)} boxes, up to 150 per band row): share above zero',t)
emit('Blank boxes: boxes per method',pd.DataFrame({'R1':b.R1_method.value_counts(),'R2':b.R2_method.value_counts(),'R3':b.R3_method.value_counts()}).fillna(0).astype(int))
out.close()
