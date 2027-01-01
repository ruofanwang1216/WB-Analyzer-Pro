d=getArgument();
setBatchMode(true);
function rep(tag){ s=tag+": bits="+bitDepth(); xs=newArray(0,10,20,39); for(i=0;i<4;i++){ makeRectangle(xs[i],0,1,1); s=s+" px"+xs[i]+"="+getValue("Mean"); } run("Select None"); getMinAndMax(lo,hi); print(s+" display="+lo+".."+hi); }
print("ImageJ "+getVersion()+"  ramp true values: px0=1000 px10=11000 px20=21000 px39=40000");
open(d+"/ramp.tif"); rep("opened");
setMinAndMax(5000,20000); rep("B&C window 5000-20000, no Apply");
run("Apply LUT"); rep("B&C window then Apply (16-bit)");
close(); open(d+"/ramp.tif"); setMinAndMax(5000,20000); run("8-bit"); rep("B&C window then Image>Type>8-bit");
close(); open(d+"/ramp.tif"); run("Enhance Contrast...", "saturated=0.35"); rep("Enhance Contrast 0.35%, Normalize off");
close(); open(d+"/ramp.tif"); run("Enhance Contrast...", "saturated=0.35 normalize"); rep("Enhance Contrast 0.35%, Normalize on");
close(); open(d+"/ramp.tif"); setMinAndMax(5000,20000); saveAs("Tiff", d+"/x.tif"); close(); open(d+"/x.tif"); rep("saved as TIFF with window set, reopened");
close(); open(d+"/ramp.tif"); setMinAndMax(5000,20000); run("RGB Color"); rep("B&C window then RGB Color");
close(); open(d+"/ramp.tif"); setMinAndMax(5000,20000); saveAs("Jpeg", d+"/x.jpg"); close(); open(d+"/x.jpg"); rep("saved as JPEG with window set, reopened");
close(); open(d+"/ramp.tif"); setMinAndMax(5000,20000); saveAs("PNG", d+"/x.png"); close(); open(d+"/x.png"); rep("saved as PNG with window set, reopened");
close(); open(d+"/ramp.tif"); run("Gamma...", "value=0.5"); rep("Process>Math>Gamma 0.5");
