"""Draw manuscript figures from an explicit saved input; never run receivers."""
import argparse
from pathlib import Path
import hashlib
import json
from workspace import CONFIGS

METHOD_NAMES = {'C_STMP': 'GP_MP', 'C_STMP_phase_frontend_marginal_20261104': 'GP_MP_PE',
    'GP_MP_EP': 'GP_MP_PE', 'offgrid_sbl_13': 'offgrid13', 'offgrid_sbl_25': 'offgrid25',
    'proposed': 'pretrained_first'}


def canonical(value):
    """Accept the method IDs retained in the original saved figure data."""
    if isinstance(value, dict):
        return {METHOD_NAMES.get(k, k): canonical(v) for k, v in value.items()}
    if isinstance(value, list):
        return [canonical(v) for v in value]
    return METHOD_NAMES.get(value, value) if isinstance(value, str) else value


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--figure',choices=['channel_denoising','convergence','snr_comparison','pilot_frames',
        'user_count','activity_probability','cross_channel','system_multiframe','factor_graph','learned_receiver'])
    parser.add_argument('--input',type=Path,help='Saved summary JSON; receiver schematic uses its illustrative NPZ')
    parser.add_argument('--reference',type=Path,help='Source artwork PDF, required for system/receiver schematics')
    parser.add_argument('--output',type=Path,help='New output directory')
    args=parser.parse_args(argv)
    if args.list:
        print('\n'.join(parser._option_string_actions['--figure'].choices));return 0
    if args.figure is None or args.output is None:parser.error('--figure and --output are required')
    if args.output.exists() and any(args.output.iterdir()):raise FileExistsError('Choose an empty output directory')
    args.output.mkdir(parents=True,exist_ok=True)
    if args.figure in ('system_multiframe','factor_graph','learned_receiver'):
        from plotting import vector
        vector.configure()
        if args.figure!='factor_graph' and args.reference is None:parser.error('--reference is required')
        if args.figure=='learned_receiver' and args.input is None:parser.error('--input is required')
        if args.figure=='system_multiframe':
            from plotting.system import system
            doc=system(args.reference)
        elif args.figure=='factor_graph':
            from plotting.factor import factor
            doc=factor()
        else:
            from plotting.receiver import receiver
            doc=receiver(args.input,args.reference)
        doc.subset_fonts();doc.save(args.output/(args.figure+'.pdf'),garbage=4,deflate=True);doc.close()
        return 0
    if args.input is None:parser.error('--input is required')
    data=canonical(json.loads(args.input.read_text(encoding='utf-8-sig')))
    if args.figure=='convergence':
        from plotting.ablation import draw
        draw(data,hashlib.sha256(args.input.read_bytes()).hexdigest(),args.output)
    else:
        from plotting.curves import draw,validate
        import matplotlib.pyplot as plt
        configs=json.loads((CONFIGS/'plots/figures.json').read_text(encoding='utf-8'))
        cfg=configs[args.figure]
        if 'metadata' not in data:
            data['metadata'] = {}
        fig,curves=draw(args.figure,data,cfg)
        validate(fig,curves,cfg)
        fig.savefig(args.output/(args.figure+'.pdf'),metadata={'CreationDate':None,'ModDate':None})
        fig.savefig(args.output/(args.figure+'.png'),dpi=300)
        plt.close(fig)
    return 0
