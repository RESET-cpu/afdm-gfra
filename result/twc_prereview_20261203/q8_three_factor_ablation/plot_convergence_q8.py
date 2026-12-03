"""Render saved full-batch curves, using the existing manuscript style."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import json,hashlib,subprocess

OUT=Path(__file__).resolve().parent
ROOT=next(p for p in OUT.parents if (p/'FINAL.json').exists())
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from plotting.manuscript.experiments import configure,axis_style,LEGEND,validate
import matplotlib.pyplot as plt


def main():
    data=json.loads((OUT/'SUMMARY_CONVERGENCE_Q8.json').read_text(encoding='utf-8'))
    assert data['status']=='COMPLETE' and data['validation']['status']=='PASSED'
    configure()
    fig,ax=plt.subplots(figsize=(3.50,2.42))
    # Same physical bottom/top allocation as the approved Figs. 6-9.
    fig.subplots_adjust(left=.155,right=.965,bottom=.7665131293402777/2.42,top=1-.065/2.42)
    styles=[('GP_full','GP-MP','#ff0000','-',1.15),
            ('GP_no_kappa',r'GP-MP w/o $\kappa$','#e66101','-.',1.0),
            ('GP_gaussian','Gaussian evidence','#0000ff','-',1.0),
            ('GP_var_second','1st+2nd-order networks','#ff00ff','--',1.0)]
    visible=[]
    for method,label,color,ls,lw in styles:
        curve=data['curves'][method]
        x=np.arange(1,151)
        y=np.asarray([np.nan if v is None else v for v in curve['nmse_db']],float)
        line,=ax.plot(x,y,label=label,color=color,linestyle=ls,linewidth=lw,clip_on=True)
        line.set_clip_path(ax.patch)
        finite=np.isfinite(y)
        visible.append(dict(method=method,x=x[finite].tolist(),y=y[finite].tolist()))
    axis_style(ax,'Receiver iteration',[1,25,50,75,100,125,150])
    ax.set_xlim(1,150);ax.set_ylim(-15,30);ax.set_yticks(list(range(-15,31,5)))
    legend=fig.legend(*ax.get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.5,.008),
        ncol=2,borderaxespad=0,**dict(LEGEND,handlelength=1.65,columnspacing=.55))
    legend.get_frame().set_linewidth(.45)
    validate(fig,visible,dict(point_count=sum(len(c['x']) for c in visible)))
    assert all(line.get_clip_on() for line in ax.lines)
    assert plt.rcParams['pdf.fonttype']==42
    assert ax.xaxis.label.get_fontsize()==8.5 and ax.yaxis.label.get_fontsize()==8.5
    pdf=OUT/'convergence_q8.pdf'
    fig.savefig(pdf)
    fig.canvas.draw();renderer=fig.canvas.get_renderer()
    layout=dict(size_inches=list(fig.get_size_inches()),axes_bounds_pixels=list(ax.get_window_extent(renderer).bounds),
        legend_bounds_pixels=list(legend.get_window_extent(renderer).bounds),axes_fontsize=8.5,legend_fontsize=8,
        line_colors=[l.get_color() for l in ax.lines],line_widths=[l.get_linewidth() for l in ax.lines],
        full_batch_finite_points={c['method']:len(c['x']) for c in visible},
        pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
        source_summary_sha256=hashlib.sha256((OUT/'SUMMARY_CONVERGENCE_Q8.json').read_bytes()).hexdigest(),
        layout_validation='PASSED: existing manuscript validate() rejects overlap and out-of-page text')
    plt.close(fig)
    subprocess.run(['pdftoppm','-singlefile','-r','600','-png',str(pdf),str(OUT/'convergence_q8_preview')],check=True)
    (OUT/'PLOT_VALIDATION.json').write_text(json.dumps(layout,indent=2),encoding='utf-8')
    print(json.dumps(layout))


if __name__=='__main__':main()
