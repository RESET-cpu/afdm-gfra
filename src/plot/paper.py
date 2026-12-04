"""Draw the paper figures from explicitly supplied saved data."""

import argparse
import hashlib
import json
import math
from importlib import import_module
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.legend import Legend

from plot import style
from plot.data import canonical
from workspace import CONFIGS


FIGURE_MODULES = {
    'channel_denoising': '01_channel_denoising_performance',
    'convergence': '02_convergence_and_component_analysis',
    'snr_comparison': '04_jadce_performance',
    'pilot_frames': '04_jadce_performance',
    'user_count': '04_jadce_performance',
    'activity_probability': '04_jadce_performance',
    'cross_channel': '05_comparison_across_channel_profiles',
}


LEGEND = dict(
    fontsize=8,
    handlelength=2,
    handletextpad=0.4,
    columnspacing=0.85,
    borderpad=0.3,
    labelspacing=0.25,
    frameon=True,
    fancybox=False,
    framealpha=1,
    edgecolor='#777777',
)


def figure_module(name):
    return import_module(f'.{FIGURE_MODULES[name]}', 'plot')


def configure():
    style.configure()
    plt.rcParams.update(
        {
            'font.size': 8.5,
            'axes.labelsize': 8.5,
            'axes.titlesize': 8.5,
            'xtick.labelsize': 8.5,
            'ytick.labelsize': 8.5,
        }
    )


def axis_style(ax, xlabel, xs):
    ax.set_xlabel(xlabel, labelpad=1)
    ax.set_ylabel('NMSE (dB)', labelpad=1)
    ax.set_xlim(min(xs), max(xs))
    ax.set_xticks(sorted(set(xs)))
    ax.tick_params(which='both', direction='in', top=True, right=True, pad=3, length=3, width=0.55)
    ax.grid(True, which='major', color='#b9b9b9', alpha=0.65, linewidth=0.45)


def coordinate(row, key):
    return row[key] if key in row else row['parameters'][key]


def add_curves(ax, raw, cfg, channel=None):
    curves = []
    for method in cfg['methods']:
        rows = sorted(
            (
                r
                for r in raw['rows']
                if r['method'] == method and (channel is None or r['channel_model'] == channel)
            ),
            key=lambda r: coordinate(r, cfg['x']),
        )
        if not rows:
            raise ValueError(f'Missing saved rows: {method}, {channel}')
        x = [coordinate(r, cfg['x']) for r in rows]
        y = [r['nmse_db'] for r in rows]
        ax.plot(x, y, label=cfg['labels'][method], **cfg['styles'][method])
        curves.append(dict(method=method, channel=channel, metric='nmse_db', x=x, y=y))
    return curves


def saved_nmse(raw, cfg):
    """Retain the approved 1000-scene sweep and A/B/C cross-channel layouts."""
    width, height = cfg['size_inches']
    channels = cfg.get('panel_order', [None])
    fig, axes = plt.subplots(1, len(channels), figsize=(width, height), squeeze=False)
    layout = cfg['layout_inches']
    fig.subplots_adjust(
        left=layout['left'],
        right=layout['right'],
        bottom=layout['bottom'] / height,
        top=1 - layout['top'] / height,
        wspace=layout.get('wspace', 0.2),
    )
    curves = []
    for i, (ax, channel) in enumerate(zip(axes[0], channels)):
        selected = add_curves(ax, raw, cfg, channel)
        curves.extend(selected)
        axis_style(ax, cfg['xlabel'], [x for c in selected for x in c['x']])
        ax.set_ylim(cfg['ylim'])
        ax.set_yticks(cfg['yticks'])
        if channel is not None:
            ax.set_title('NTN-TDL-' + channel, pad=5)
            if i:
                ax.set_ylabel('')
        for line in ax.lines:
            line.set_clip_on(True)
            line.set_clip_path(ax.patch)
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc='lower center',
        bbox_to_anchor=(0.5, 0.008),
        ncol=cfg['legend_columns'],
        borderaxespad=0,
        **dict(LEGEND, **cfg['legend_style']),
    )
    return fig, curves


def draw(name, raw, cfg):
    """Draw a paper figure from its saved rows and plotting configuration."""
    configure()
    section = figure_module(name)
    if name == 'convergence':
        return section.draw_legacy(raw, cfg)
    return section.draw(name, raw, cfg)


def validate(fig, curves, cfg):
    if sum(len(c['x']) for c in curves) != cfg['point_count']:
        raise ValueError('Unexpected number of curve points')
    if not all(math.isfinite(v) for c in curves for v in c['x'] + c['y']):
        raise ValueError('Nonfinite plot values')
    fig.canvas.draw()
    if fig.get_layout_engine() is not None:
        fig.canvas.draw()
        fig.set_layout_engine(None)
    renderer = fig.canvas.get_renderer()
    legends = fig.findobj(Legend)
    if not legends:
        raise ValueError('Missing legend')
    for legend in legends:
        legend.get_frame().set_linewidth(0.45)
        box = legend.get_window_extent(renderer)
        if any(t.get_fontsize() != 8 for t in legend.get_texts()):
            raise ValueError('Unexpected legend font size')
        if box.x0 < 0 or box.y0 < 0 or box.x1 > fig.bbox.width or box.y1 > fig.bbox.height:
            raise ValueError('Legend outside canvas')
        for ax in fig.axes:
            if legend in ax.get_children():
                if any(
                    line.get_path()
                    .transformed(line.get_transform())
                    .intersects_bbox(box, filled=False)
                    for line in ax.lines
                ):
                    raise ValueError('Legend overlaps curve')
            elif box.overlaps(ax.get_tightbbox(renderer)):
                raise ValueError('Legend overlaps panel labels')
    excluded = set()
    for ax in fig.axes:
        for axis, limits in [(ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())]:
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                if not min(limits) <= tick.get_loc() <= max(limits):
                    excluded.update([tick.label1, tick.label2])
    for text in fig.findobj(
        match=lambda t: hasattr(t, 'get_text') and hasattr(t, 'get_window_extent')
    ):
        if text in excluded or not text.get_visible() or not text.get_text():
            continue
        b = text.get_window_extent(renderer)
        if (
            b.width
            and b.height
            and (b.x0 < -1 or b.y0 < -1 or b.x1 > fig.bbox.width + 1 or b.y1 > fig.bbox.height + 1)
        ):
            raise ValueError(f'Text outside canvas: {text.get_text()}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', action='store_true')
    parser.add_argument(
        '--figure',
        choices=[
            'channel_denoising',
            'convergence',
            'snr_comparison',
            'pilot_frames',
            'user_count',
            'activity_probability',
            'cross_channel',
            'system_multiframe',
            'factor_graph',
            'learned_receiver',
        ],
    )
    parser.add_argument(
        '--input',
        type=Path,
        help='Saved summary JSON; receiver schematic uses its illustrative NPZ',
    )
    parser.add_argument(
        '--reference', type=Path, help='Source artwork PDF, required for system/receiver schematics'
    )
    parser.add_argument('--output', type=Path, help='New output directory')
    args = parser.parse_args(argv)
    if args.list:
        print('\n'.join(parser._option_string_actions['--figure'].choices))
        return 0
    if args.figure is None or args.output is None:
        parser.error('--figure and --output are required')
    if args.output.exists() and any(args.output.iterdir()):
        raise FileExistsError('Choose an empty output directory')
    args.output.mkdir(parents=True, exist_ok=True)
    if args.figure in ('system_multiframe', 'factor_graph', 'learned_receiver'):
        from plot import diagrams

        diagrams.configure()
        if args.figure != 'factor_graph' and args.reference is None:
            parser.error('--reference is required')
        if args.figure == 'learned_receiver' and args.input is None:
            parser.error('--input is required')
        if args.figure == 'system_multiframe':
            doc = diagrams.system(args.reference)
        elif args.figure == 'factor_graph':
            doc = diagrams.factor()
        else:
            doc = diagrams.receiver(args.input, args.reference)
        doc.subset_fonts()
        doc.save(args.output / (args.figure + '.pdf'), garbage=4, deflate=True)
        doc.close()
        return 0
    if args.input is None:
        parser.error('--input is required')
    data = canonical(json.loads(args.input.read_text(encoding='utf-8-sig')))
    if args.figure == 'convergence':
        figure_module('convergence').draw(
            data, hashlib.sha256(args.input.read_bytes()).hexdigest(), args.output
        )
    else:
        configs = json.loads((CONFIGS / 'plots/figures.json').read_text(encoding='utf-8'))
        cfg = configs[args.figure]
        if 'metadata' not in data:
            data['metadata'] = {}
        fig, curves = draw(args.figure, data, cfg)
        validate(fig, curves, cfg)
        fig.savefig(
            args.output / (args.figure + '.pdf'), metadata={'CreationDate': None, 'ModDate': None}
        )
        fig.savefig(args.output / (args.figure + '.png'), dpi=300)
        plt.close(fig)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
