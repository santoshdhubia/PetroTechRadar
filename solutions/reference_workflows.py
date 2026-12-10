"""Small synthetic scientific reference workflows. No external project data or execution of user code."""
from __future__ import annotations
from pathlib import Path
import numpy as np

def las_triple_combo(out: Path):
    """Generate and read a tiny LAS fixture, validate curves and create a three-track PNG."""
    import lasio
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    las_text = """~Version
VERS. 2.0 : CWLS LOG ASCII STANDARD
WRAP. NO : ONE LINE PER DEPTH STEP
~Well
STRT.M 1000 : START
STOP.M 1003 : STOP
STEP.M 1 : STEP
NULL. -999.25 : NULL
WELL. SYNTHETIC : WELL
~Curve
DEPT.M : Depth
GR.API : Gamma ray
RT.OHMM : Resistivity
RHOB.G/C3 : Bulk density
NPHI.V/V : Neutron porosity
~Ascii
1000 40 10 2.35 0.20
1001 50 20 2.40 0.18
1002 80 5 2.50 0.25
1003 -999.25 15 2.45 0.21
"""
    path=out/"synthetic.las";path.write_text(las_text,encoding="utf-8")
    log=lasio.read(str(path))
    depth=log["DEPT"]; gr=log["GR"]; rt=log["RT"]; rhob=log["RHOB"]; nphi=log["NPHI"]
    assert np.array_equal(depth,[1000,1001,1002,1003])
    assert np.isnan(gr[-1]) and np.all(rt>0)
    assert np.allclose(rhob,[2.35,2.40,2.50,2.45])
    assert np.allclose(nphi,[.20,.18,.25,.21])
    fig,axes=plt.subplots(1,3,sharey=True,figsize=(8,5))
    axes[0].plot(gr,depth);axes[0].set_xlabel("GR (API)")
    axes[1].semilogx(rt,depth);axes[1].set_xlabel("RT (ohm m)")
    axes[2].plot(rhob,depth,label="RHOB");axes[2].set_xlabel("RHOB (g/cm3)")
    twin=axes[2].twiny();twin.plot(nphi,depth,color="green");twin.set_xlabel("NPHI (v/v)")
    axes[0].invert_yaxis();fig.tight_layout();png=out/"triple_combo.png";fig.savefig(png);plt.close(fig)
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    return {"depth_samples":int(len(depth)),"null_values":int(np.isnan(gr).sum()),"tracks":3}

def segy_slices(out: Path):
    """Create a regular 3-D SEG-Y fixture, read its cube and plot orthogonal slices."""
    import segyio
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cube=(100*np.arange(3)[:,None,None]+10*np.arange(4)[None,:,None]+np.arange(5)[None,None,:]).astype("float32")
    path=out/"synthetic.sgy"
    spec=segyio.spec();spec.sorting=2;spec.format=5;spec.samples=np.arange(5)*2;spec.ilines=[10,11,12];spec.xlines=[20,21,22,23]
    with segyio.create(str(path),spec) as f:
        for i,il in enumerate(spec.ilines):
            for j,xl in enumerate(spec.xlines):
                k=i*len(spec.xlines)+j
                f.header[k]={segyio.TraceField.INLINE_3D:il,segyio.TraceField.CROSSLINE_3D:xl,segyio.TraceField.TRACE_SAMPLE_INTERVAL:2000}
                f.trace[k]=cube[i,j]
        f.bin[segyio.BinField.Interval]=2000
    with segyio.open(str(path),"r") as f:
        actual=segyio.tools.cube(f)
        assert np.array_equal(f.ilines,[10,11,12]) and np.array_equal(f.xlines,[20,21,22,23])
        assert np.allclose(f.samples,[0,2,4,6,8])
    assert np.array_equal(actual,cube)
    fig,ax=plt.subplots(1,3,figsize=(9,3))
    ax[0].imshow(actual[1].T,aspect="auto");ax[0].set_title("Inline 11")
    ax[1].imshow(actual[:,2,:].T,aspect="auto");ax[1].set_title("Crossline 22")
    ax[2].imshow(actual[:,:,3],aspect="auto");ax[2].set_title("Time 6 ms")
    fig.tight_layout();p=out/"orthogonal_slices.png";fig.savefig(p);plt.close(fig)
    assert p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    return {"cube_shape":list(actual.shape),"max_absolute_error":float(np.max(np.abs(actual-cube))),"slice_count":3}

def facies_classification(out: Path):
    """Well-grouped cross-validation with fold-local imputation and class metrics."""
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.model_selection import GroupKFold
    from sklearn.metrics import f1_score,confusion_matrix
    rng=np.random.default_rng(17);groups=np.repeat(np.arange(6),45);y=np.tile(np.repeat(np.arange(3),15),6)
    X=np.column_stack([25+35*y+rng.normal(0,2,len(y)),2.1+.2*y+rng.normal(0,.015,len(y)),.30-.09*y+rng.normal(0,.008,len(y))])
    X[::9,2]=np.nan; pred=np.full(len(y),-1);folds=0
    for train,test in GroupKFold(n_splits=3).split(X,y,groups):
        assert not set(groups[train])&set(groups[test])
        model=make_pipeline(SimpleImputer(strategy="median"),RandomForestClassifier(n_estimators=40,random_state=17,n_jobs=1))
        model.fit(X[train],y[train]);pred[test]=model.predict(X[test]);folds+=1
    assert np.all(pred>=0)
    score=float(f1_score(y,pred,average="macro"));cm=confusion_matrix(y,pred,labels=[0,1,2])
    assert score>=.95 and cm.sum()==len(y)
    np.savetxt(out/"facies_confusion.csv",cm,fmt="%d",delimiter=",")
    return {"macro_f1":score,"samples":int(len(y)),"wells":int(len(set(groups))),"folds":folds,"class_count":3,"confusion_matrix":cm.tolist()}

def permeability_regression(out: Path):
    """Positive synthetic core permeability, group CV and log-domain regression."""
    from sklearn.linear_model import LinearRegression
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.model_selection import GroupKFold
    rng=np.random.default_rng(29);groups=np.repeat(np.arange(6),40);phi=rng.uniform(.08,.28,len(groups));vsh=rng.uniform(.02,.35,len(groups))
    X=np.column_stack([phi,vsh]);logk=1+8*phi-2*vsh;core=10**logk
    pred=np.full(len(core),np.nan);folds=0
    for tr,te in GroupKFold(n_splits=3).split(X,logk,groups):
        assert not set(groups[tr])&set(groups[te])
        model=make_pipeline(SimpleImputer(strategy="median"),LinearRegression())
        model.fit(X[tr],np.log10(core[tr]));pred[te]=10**model.predict(X[te]);folds+=1
    log_rmse=float(np.sqrt(np.mean((np.log10(pred)-logk)**2)));relative=float(np.max(np.abs(pred/core-1)))
    assert np.all(np.isfinite(pred)) and np.all(pred>0) and log_rmse<1e-10 and relative<1e-9
    np.savetxt(out/"permeability_predictions.csv",np.column_stack([groups,core,pred]),delimiter=",",header="well_id,core_md,predicted_md",comments="")
    return {"log10_rmse":log_rmse,"max_relative_error":relative,"wells":6,"folds":folds,"samples":int(len(core))}

def spectral_decomposition(out: Path):
    """Windowed FFT baseline tested on bin-centered synthetic frequencies."""
    from scipy.signal import stft, find_peaks
    fs=250.;t=np.arange(1000)/fs;signal=np.sin(2*np.pi*25*t)+.5*np.sin(2*np.pi*50*t)
    f,tt,z=stft(signal,fs=fs,nperseg=250,noverlap=125,boundary=None,padded=False)
    power=np.mean(np.abs(z)**2,axis=1)
    # Rank distinct local maxima, not adjacent bins in the Hann-window main lobe.
    indices,_=find_peaks(power)
    peaks=f[indices[np.argsort(power[indices])[-2:]]]
    assert len(peaks)==2 and np.allclose(sorted(peaks),[25.,50.],atol=1e-12,rtol=0)
    assert np.isclose(f[1]-f[0],1.,atol=1e-12,rtol=0)
    np.savez(out/"spectral_stft.npz",frequency_hz=f,time_s=tt,amplitude=np.abs(z))
    return {"peak_frequencies_hz":sorted(peaks.tolist()),"frequency_bin_hz":float(f[1]-f[0]),"window_samples":250}

def volumetrics(out: Path):
    """Cell-based stock-tank oil volume and trapezoidal area-depth GRV baseline."""
    # 4 cells, each 100 m x 100 m x 10 m. NTG 0.8, effective PHI 0.2, Sw 0.25, Bo 1.2 rm3/sm3.
    bulk=np.full(4,100*100*10.,dtype=float);ntg=.8;phi=.2;sw=.25;bo=1.2
    grv=float(bulk.sum());stoiip=float(np.sum(bulk*ntg*phi*(1-sw)/bo))
    # Linear taper in area from 20,000 to 60,000 m2 over 10 m integrates to 400,000 m3.
    contour_grv=float(np.trapz([20000.,60000.],x=[0.,10.]))
    assert abs(grv-400000)<1e-8 and abs(contour_grv-grv)<1e-8 and abs(stoiip-40000)<1e-8
    return {"grv_m3":grv,"area_depth_grv_m3":contour_grv,"stoiip_sm3":stoiip}

def heat_in_place(out: Path):
    """Sensible stored heat (not recoverable heat or power), rock/fluid mixture."""
    volume=1e9;phi=.1;rock_rho=2600.;rock_cp=900.;fluid_rho=1000.;fluid_cp=4200.;delta_t=100.
    capacity=(1-phi)*rock_rho*rock_cp+phi*fluid_rho*fluid_cp
    heat=volume*capacity*delta_t
    assert abs(capacity-2526000.)<1e-8 and abs(heat/1e15-252.6)<1e-10
    return {"bulk_heat_capacity_j_m3_k":capacity,"stored_heat_j":heat,"stored_heat_pj":heat/1e15}

def water_saturation(out: Path):
    """Archie clean-formation reference, checked against a constructed exact answer."""
    phi=np.array([.2,.25,.3]);rw=.1;a=1.;m=2.;n=2.;expected=np.array([.25,.5,.75])
    rt=a*rw/(phi**m*expected**n)
    sw=(a*rw/(rt*phi**m))**(1/n)
    assert np.allclose(sw,expected,atol=1e-12) and np.all((sw>=0)&(sw<=1))
    return {"saturation":sw.tolist(),"max_absolute_error":float(np.max(np.abs(sw-expected)))}
