"""Use retained plotting functions with verified data and a separate output root."""
import hashlib
import json
from pathlib import Path

from workspace import ROOT


def render_saved(entries, output):
    output = Path(output).resolve()
    preview_root = (ROOT/'tmp').resolve()
    is_preview = output != preview_root and output.is_relative_to(preview_root)
    # Never direct output into source, frozen data, or the manuscript figures.
    for protected in ('src', 'archive', 'paper', 'results/models', 'results/shared',
                      'results/_records', 'results/twc_prereview_20261203'):
        protected_root = (ROOT/protected).resolve()
        if not is_preview and (output == protected_root or output.is_relative_to(protected_root)):
            raise FileExistsError(f'Choose a new preview directory outside protected assets: {output}')
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError(f'Output must be an empty directory: {output}')
    output.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, entry in entries.items():
        source = ROOT/entry['source']
        data = json.loads(source.read_text(encoding='utf-8-sig'))
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        if entry['renderer'] == 'ablation_500':
            from plotting.ablation import draw
            results[name] = draw(data, source_hash, output)
        else:
            from plotting import curves as experiments
            import matplotlib.pyplot as plt
            cfg = entry['plot_configuration']
            plt.rcdefaults()
            fig, curves = experiments.draw(name, data, cfg)
            try:
                experiments.validate(fig, curves, cfg)
                fig.savefig(output/(name+'.pdf'), metadata={'CreationDate':None, 'ModDate':None})
                fig.savefig(output/(name+'.png'), dpi=300)
            finally:
                plt.close(fig)
            results[name] = dict(points=cfg['point_count'], source_sha256=source_hash,
                                 pdf_sha256=hashlib.sha256((output/(name+'.pdf')).read_bytes()).hexdigest())
    return results
