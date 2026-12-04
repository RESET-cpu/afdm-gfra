"""Vector renderers for the system model, factor graph and learned receiver."""

import io
from pathlib import Path

import matplotlib
import numpy as np
import pymupdf as fitz

matplotlib.use('Agg')

import matplotlib.pyplot as plt


ARTWORK = Path(__file__).with_name('diagram_artwork.pdf')


def configure():
    plt.rcParams.update(
        {
            'font.family': 'Times New Roman',
            'mathtext.fontset': 'stix',
            'pdf.fonttype': 42,
            'axes.unicode_minus': False,
        }
    )


class Labels:
    def __init__(self, w, h):
        self.fig = plt.figure(figsize=(w / 72, h / 72))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set(xlim=(0, w), ylim=(h, 0))
        self.ax.axis('off')

    def text(self, x, y, s, size=7, ha='center', **kw):
        self.ax.text(x, y, s, fontsize=size, ha=ha, va='center', **kw)

    def put(self, page):
        b = io.BytesIO()
        self.fig.savefig(b, format='pdf', transparent=True)
        plt.close(self.fig)
        o = fitz.open(stream=b.getvalue(), filetype='pdf')
        page.show_pdf_page(page.rect, o, 0)


def line(page, points, *, color, width):
    shape = page.new_shape()
    for start, end in zip(points, points[1:]):
        shape.draw_line(start, end)
    shape.finish(color=color, width=width, closePath=False)
    shape.commit()


def artwork_page(number):
    with fitz.open(ARTWORK) as artwork:
        document = fitz.open()
        document.insert_pdf(artwork, from_page=number, to_page=number)
    return document


def system():
    return artwork_page(0)


def factor():
    INK = (0.12,) * 3
    BLUE = (0, 112 / 255, 74 / 255)
    COPPER = (1, 0, 0)
    PALE = (0.89, 0.96, 0.92)
    ACTIVITY = (1, 0.93, 0.93)
    OBSERVATIONS = [('1', 52), ('2', 76), ('MN', 108)]
    DEVICES = [('1', 52), ('2', 76), ('K', 108)]
    OBS_X = 48
    BLOCK_X = 102
    CONSTRAINT_X = 158
    BRANCH_X = 164
    LATENT_X = 212
    PRIOR_X = 244
    OFFSET = 36
    EDGES = []

    def node(page, x, y, fill=None, square=False):
        r = 2.7
        if square:
            page.draw_rect(fitz.Rect(x - r, y - r, x + r, y + r), color=INK, fill=INK, width=0.45)
        else:
            page.draw_circle((x, y), r, color=INK, fill=fill or (1, 1, 1), width=0.5)

    def edge(page, source, target, points, color=INK, width=0.5):
        line(page, points, color=color, width=width)
        EDGES.append({'source': source, 'target': target, 'points': points})

    EDGES.clear()
    out = fitz.open()
    p = out.new_page(width=252, height=167)
    l = Labels(252, 167)
    # Dashed region outlines follow the grouping style of Shen Fig. 2.
    for bounds, color in [((1.5, 1.5, 118.5, 150), BLUE), ((122.5, 1.5, 250.5, 150), COPPER)]:
        p.draw_rect(fitz.Rect(bounds), color=color, width=0.65, dashes='[3 2] 0')
    # Every observation column contains entries from all device blocks.
    for j, oy in OBSERVATIONS:
        for k, ky in DEVICES:
            edge(
                p,
                f'likelihood_{j}',
                rf'\mathbf{{X}}_{k}',
                [(OBS_X, oy), (BLOCK_X, ky)],
                color=(0.38,) * 3,
                width=0.45,
            )
    for k, y in DEVICES:
        edge(
            p,
            rf'\mathbf{{X}}_{k}',
            f'constraint_{k}',
            [(BLOCK_X, y), (CONSTRAINT_X, y)],
            color=BLUE,
            width=0.55,
        )
        for kind, yy in [('H', y - OFFSET), ('alpha', y + OFFSET)]:
            edge(
                p,
                f'constraint_{k}',
                f'{kind}_{k}',
                [(CONSTRAINT_X, y), (BRANCH_X, y), (LATENT_X, yy)],
            )
            edge(p, f'{kind}_{k}', f'{kind}_prior_{k}', [(LATENT_X, yy), (PRIOR_X, yy)])

    # Draw variable/factor symbols over the edges; crossings receive no symbols.
    for j, y in OBSERVATIONS:
        node(p, OBS_X, y, square=True)
        l.text(41, y, rf'$p(\mathbf{{y}}_{{{j}}}|\mathbf{{x}}_{{{j}}})$', 7, ha='right')
    for k, y in DEVICES:
        node(p, BLOCK_X, y, PALE)
        node(p, CONSTRAINT_X, y, square=True)
        l.text(BLOCK_X + 8, y + 7, rf'$\mathbf{{X}}_{k}$', 7.8)
        l.text(143.5, y - 8, rf'$p(\mathbf{{X}}_{k}|\mathbf{{H}}_{k},\alpha_{k})$', 7)
        for kind, yy in [('H', y - OFFSET), ('alpha', y + OFFSET)]:
            is_h = kind == 'H'
            node(p, LATENT_X, yy, ACTIVITY)
            node(p, PRIOR_X, yy, square=True)
            l.text(LATENT_X, yy - 7, rf'$\mathbf{{H}}_{k}$' if is_h else rf'$\alpha_{k}$', 7.1)
            l.text(237, yy - 7, rf'$p(\mathbf{{H}}_{k})$' if is_h else rf'$p(\alpha_{k})$', 6.8)
    for x in [OBS_X, BLOCK_X, CONSTRAINT_X]:
        l.text(x, 92, r'$\vdots$', 7.1)
    for x in [LATENT_X, PRIOR_X]:
        l.text(x, 54, r'$\vdots$', 6.8)
        l.text(x, 126, r'$\vdots$', 6.8)
    l.text(60, 160.5, 'Linear estimation', 8.2, color=BLUE, fontweight='bold')
    l.text(186.5, 160.5, 'Joint denoising', 8.2, color=COPPER, fontweight='bold')
    l.put(p)
    out.set_metadata(
        {
            'title': 'Factor graph with device blocks',
            'subject': 'Device-block graph of the manuscript posterior factorization; prior branches follow Cai Fig. 2',
            'creator': 'Recomposed scientific figure, 2026-11-03',
        }
    )
    return out


def channel_stack(page, x, y, values, vmax):
    """Draw three 16 by 16 magnitude slices with a shared color scale."""
    cmap = matplotlib.colormaps['viridis']
    side = 30
    height, width = values.shape[1:]
    dx, dy = side / width, side / height
    for i in reversed(range(len(values))):
        left, top = x + 3 * i, y - 3 * i
        for row in range(height):
            for col in range(width):
                cell = fitz.Rect(
                    left + dx * col,
                    top + dy * row,
                    left + dx * (col + 1),
                    top + dy * (row + 1),
                )
                page.draw_rect(cell, color=None, fill=cmap(values[i, row, col] / vmax)[:3], width=0)
        page.draw_rect(
            fitz.Rect(left, top, left + side, top + side),
            color=(0.27, 0.37, 0.43),
            width=0.42,
        )


def receiver(example):
    # The approved illustration uses scene 0, device 0, v=1 and antennas 0-2.
    with np.load(example, allow_pickle=False) as data:
        noisy = np.abs(data['query'][3, 0, :3])
        denoised = np.abs(data['estimate'][3, 0, :3])
    vmax = max(noisy.max(), denoised.max()) or 1.0

    document = artwork_page(1)
    page = document[0]
    channel_stack(page, 124, 53, noisy, vmax)
    channel_stack(page, 231, 53, denoised, vmax)
    return document
