"""SR-012 part 2, prototype only: where a row of boxes holds two bands (a dip, or a bulge without a dip) and where to end the box."""
import pickle, glob, numpy as np, os, sys
sys.path.insert(0,"/home/claude/WB-Analyzer-Pro")
from core import band_surface, band_clarity
BULGE=-0.012; SHARE=0.2
def row_profile(raw, boxes):
    ps=[]
    for x,y,w,h in boxes:
        x,y,w,h=int(x),int(y),int(w),int(h); a=max(0,y-h); b=min(raw.shape[0],y+2*h)
        p=raw[a:b,x:x+w].mean(1); p=p-p.min(); top=p[y-a:y-a+h].max()
        if top>0: ps.append(p/top)
    L=min(map(len,ps)); m=np.mean([p[:L] for p in ps],0)
    return np.convolve(np.pad(m,1,mode="edge"),[.25,.5,.25],mode="valid"), int(boxes[0][1])-max(0,int(boxes[0][1])-int(boxes[0][3]))
def bands(m):
    d2=np.zeros_like(m); d2[1:-1]=m[2:]-2*m[1:-1]+m[:-2]
    bul=[i for i in range(2,len(m)-2) if d2[i]<BULGE and d2[i]<=d2[i-1] and d2[i]<d2[i+1]]
    main=max(m[bul]) if bul else 0
    return [i for i in bul if m[i]>=SHARE*main], d2
def cut_between(m,d2,a,b):
    seg=m[a:b+1]; k=a+int(np.argmin(seg))
    if a<k<b and m[k]<min(m[a],m[b])-1e-9: return k,"dip"
    return a+1+int(np.argmax(d2[a+1:b])),"bulge"
def study(raw, rois, name):
    out=[]
    for band in sorted({int(r["band"]) for r in rois}):
        bx=[(r["x"],r["y"],r["width"],r["height"]) for r in rois if int(r["band"])==band]
        if len({int(b[3]) for b in bx})!=1 or len({int(b[1]) for b in bx})>3: 
            hs=sorted({int(b[1]) for b in bx})
        m,off=row_profile(raw,bx); h=int(bx[0][3]); bs,d2=bands(m)
        inside=[i for i in bs if off-1<=i<=off+h]     # in the box or on its edge rows
        main=max(inside,key=lambda i:m[i]) if inside else None
        cuts=[]
        for i in inside:
            if i==main: continue
            a,b=sorted((i,main)); k,kind=cut_between(m,d2,a,b); cuts.append((k-off,kind,round(float(m[i]),2)))
        gray=band_clarity.to_gray(raw)
        try: div=band_surface.bands_in_row(gray,bx)["divides"]
        except Exception as e: div=str(e)[:20]
        out.append((name,band,len(bx),h,[i-off for i in bs],cuts,div))
    return out
if __name__=="__main__":
    rows=[]
    d=pickle.load(open("me2_r4/me2_rois.pkl","rb")); P=np.load("me2_r4/me2_pres.npy")
    for r in study(P,d["rois"],"me2 faint row"): print(r)
    d=pickle.load(open("me2_r6/main_rois.pkl","rb")); P=np.load("me2_r6/main_pres.npy")
    for r in study(P,d["rois"],"me2 main row"): print(r)
    n=0; ncut=0; ndip=0; nold=0
    for f in sorted(glob.glob("base_profile/pixels/*.rois.pkl")):
        d=pickle.load(open(f,"rb")); raw=np.asarray(d["raw"]).astype(float)
        if d.get("lod",True) is False: raw=raw.max()-raw
        for r in study(raw,d["rois"],os.path.basename(f)[:22]):
            n+=1; ncut+=bool(r[5]); ndip+=any(c[1]=="dip" for c in r[5]); nold+=bool(r[6])
            if r[5] or r[6]: print(r)
    print("rows",n,"with a cut",ncut,"of them by a dip",ndip,"app's own divide today",nold)
