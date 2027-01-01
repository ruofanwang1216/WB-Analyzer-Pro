import pandas as pd, numpy as np, sys
a = pd.read_csv("r5_profile/batch_bands.csv"); b = pd.read_csv(sys.argv[1] if len(sys.argv)>1 else "r6B_profile/batch_bands.csv")
N="Net volume (Net IntDen)"; R="Net volume range (±%)"
k=["Image","Row","Lane"]
m=a.merge(b,on=k,suffixes=("_a","_b"))
print(len(a),len(b),len(m), "same boxes:", (m["Box y_a"]==m["Box y_b"]).all() and (m["Box height_a"]==m["Box height_b"]).all())
m["ch"]=(m[N+"_b"]/m[N+"_a"]-1)*100
ok=m[m[N+"_a"]>0]
print("boxes changed:", (ok.ch.abs()>0.05).sum(), "of", len(ok)); print(ok.ch.describe(percentiles=[.1,.25,.5,.75,.9]).round(1).to_string())
print("by image median change:"); print(ok.groupby("Image").ch.agg(["median","min","max"]).round(1).to_string())
# ratios lane / first lane within row
r=[]
for (img,row),g in ok.groupby(["Image","Row"]):
    g=g.sort_values("Lane"); 
    if len(g)<2: continue
    ra=g[N+"_a"]/g[N+"_a"].iloc[0]; rb=g[N+"_b"]/g[N+"_b"].iloc[0]
    for x,y in zip(ra.iloc[1:],rb.iloc[1:]): r.append(abs(y/x-1)*100)
r=np.array(r); print("ratios lane/first lane: n",len(r),"median change %.1f  p90 %.1f max %.1f"%(np.median(r),np.percentile(r,90),r.max()))
print("range: median a %.1f b %.1f ; 20 or more: a %d b %d"%(m[R+"_a"].median(),m[R+"_b"].median(),(m[R+"_a"]>=20).sum(),(m[R+"_b"]>=20).sum()))
for c in ["Blank","Two bands in box","Second band","Box cuts band"]:
    print(c, "a:",a[c].value_counts(dropna=False).to_dict()," b:",b[c].value_counts(dropna=False).to_dict())
ok.sort_values("ch")[k+["Box height_a",N+"_a",N+"_b","ch"]].to_csv("r6_real_changes.csv",index=False)
print(ok.sort_values("ch")[k+["Box height_a","ch"]].head(8).to_string()); print(ok.sort_values("ch")[k+["Box height_a","ch"]].tail(5).to_string())
