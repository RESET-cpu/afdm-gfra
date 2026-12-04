"""Vector drawings for the system, factor graph and learned receiver."""

import io
import json
import math
import re

import matplotlib
import numpy as np
import pymupdf as fitz

matplotlib.use('Agg')

import matplotlib.pyplot as plt

from workspace import ROOT


GREY = (0.47,) * 3


def configure():
    plt.rcParams.update(
        {
            'font.family': 'Times New Roman',
            'mathtext.fontset': 'stix',
            'pdf.fonttype': 42,
            'axes.unicode_minus': False,
        }
    )


def recolor(doc, mappings):
    pattern = re.compile(rb'(?<![\d.])([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(sc|SC|rg|RG)\b')
    for x in range(1, doc.xref_length()):
        if not doc.xref_is_stream(x):
            continue
        if '/Subtype /Image' in doc.xref_object(x):
            continue
        data = doc.xref_stream(x)

        def replace(m):
            old = tuple(float(m.group(i)) for i in (1, 2, 3))
            for src, dst in mappings:
                if max(abs(a - b) for a, b in zip(old, src)) < 0.001:
                    return ('%.6f %.6f %.6f ' % dst).encode() + m.group(4)
            return m.group(0)

        changed = pattern.sub(replace, data)
        if changed != data:
            doc.update_stream(x, changed)


def erase_text(page, boxes):
    for box in boxes:
        page.add_redact_annot(fitz.Rect(box), fill=False, cross_out=False)
    page.apply_redactions(images=0, graphics=0, text=0)


def isolate(page, rect):
    # Remove surrounding manuscript material, instead of merely hiding it.
    r = fitz.Rect(rect)
    w, h = page.rect.width, page.rect.height
    for b in [(0, 0, w, r.y0), (0, r.y1, w, h), (0, r.y0, r.x0, r.y1), (r.x1, r.y0, w, r.y1)]:
        if b[2] > b[0] and b[3] > b[1]:
            page.add_redact_annot(fitz.Rect(b), fill=False, cross_out=False)
    page.apply_redactions(images=1, graphics=1, text=0)


def crop(doc, number, box):
    r = fitz.Rect(box)
    new = fitz.open()
    p = new.new_page(width=r.width, height=r.height)
    p.show_pdf_page(p.rect, doc, number, clip=r)
    return new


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


def line(p, pts, color=GREY, width=0.6, dash=None, arrow=False):
    shape = p.new_shape()
    for a, b in zip(pts, pts[1:]):
        shape.draw_line(a, b)
    shape.finish(color=color, width=width, dashes=dash, closePath=False)
    shape.commit()
    if arrow:
        a, b = pts[-2:]
        dx, dy = b[0] - a[0], b[1] - a[1]
        v = math.hypot(dx, dy)
        dx /= v
        dy /= v
        tip = fitz.Point(*b)
        l = 3.1
        z = 1.4
        sh = p.new_shape()
        sh.draw_polyline(
            [
                tip,
                fitz.Point(b[0] - l * dx + z * dy, b[1] - l * dy - z * dx),
                fitz.Point(b[0] - l * dx - z * dy, b[1] - l * dy + z * dx),
                tip,
            ]
        )
        sh.finish(color=color, fill=color, width=0.2, closePath=True)
        sh.commit()


def copy_paths(source, page, clip, target, mappings=(), path_filter=None):
    """Copy exact original Bezier paths; no tracing of a raster screenshot."""
    clip = fitz.Rect(clip)
    target = fitz.Rect(target)
    sx, sy = target.width / clip.width, target.height / clip.height

    def point(p):
        return fitz.Point(target.x0 + (p.x - clip.x0) * sx, target.y0 + (p.y - clip.y0) * sy)

    def color(c):
        if c is None:
            return None
        for a, b in mappings:
            if max(abs(x - y) for x, y in zip(c, a)) < 0.002:
                return b
        return c

    count = 0
    for d in source.get_drawings():
        if path_filter is not None and not path_filter(d):
            continue
        r = d['rect']
        if not clip.contains(r):
            continue
        sh = page.new_shape()
        for item in d['items']:
            if item[0] == 'l':
                sh.draw_line(point(item[1]), point(item[2]))
            elif item[0] == 'c':
                sh.draw_bezier(*[point(v) for v in item[1:]])
            elif item[0] == 're':
                z = item[1]
                sh.draw_rect(fitz.Rect(point(z.tl), point(z.br)))
            elif item[0] == 'qu':
                sh.draw_quad(fitz.Quad(*[point(z) for z in item[1]]))
            else:
                raise ValueError(item[0])
        sh.finish(
            color=color(d['color']),
            fill=color(d['fill']),
            width=(d['width'] or 0.5) * min(sx, sy),
            dashes=d['dashes'],
            closePath=d['closePath'],
            even_odd=d['even_odd'],
            fill_opacity=d['fill_opacity'] if d['fill_opacity'] is not None else 1,
            stroke_opacity=d['stroke_opacity'] if d['stroke_opacity'] is not None else 1,
        )
        sh.commit()
        count += 1
    return count


def system(reference):
    BLUE = (0.18, 0.36, 0.48)
    INK = (0.12,) * 3
    GREY = (0.52,) * 3
    PALE = (0.84, 0.90, 0.93)
    ACTIVE = [(40, 132), (151, 135)]
    INACTIVE = [(23, 122), (84, 116), (117, 117), (169, 121), (87, 140), (128, 141), (181, 132)]
    # Lower satellite-body corner and top-right array element; one straight segment.
    UPA_LEADER = [
        (188 + (537.56201171875 - 525) * 38 / 33, 16 + (126.88800048828125 - 102) * 37 / 32),
        (237.6709442138672, 99.26016235351562),
    ]
    FRAME_WIDTH = 0.5
    FRAME_COLOR = (0.3,) * 3

    def node(p, x, y, fill=None, r=2.7, square=False):
        if square:
            p.draw_rect(fitz.Rect(x - r, y - r, x + r, y + r), color=INK, fill=INK, width=0.45)
        else:
            p.draw_circle((x, y), r, color=INK, fill=fill or (1, 1, 1), width=0.5)

    srcdoc = fitz.open(reference)
    src = srcdoc[2]
    out = fitz.open()
    p = out.new_page(width=252, height=166)
    l = Labels(252, 166)
    cmap = [
        ((0.470947, 0.580078, 0.250977), BLUE),
        ((0.875, 0.783203, 0.501953), (0.92, 0.945, 0.95)),
    ]
    copy_paths(
        src,
        p,
        (312, 171, 506, 222),
        (5, 105, 198, 151),
        cmap,
        path_filter=lambda d: d['rect'].width > 100,
    )
    copy_paths(src, p, (525, 102, 558, 134), (188, 16, 226, 53), cmap)
    l.text(207, 8, 'LEO satellite', 8)
    line(p, [(40, 132), (194, 49)], color=BLUE, width=0.75, arrow=True)
    line(p, [(151, 135), (197, 51)], color=BLUE, width=0.75, arrow=True)
    l.text(123, 78, 'TSL', 7.4, rotation=27, rotation_mode='anchor')
    for x, y in ACTIVE:
        node(p, x, y, BLUE, r=3)
    for x, y in INACTIVE:
        node(p, x, y, r=3)
    l.text(61, 137, r'Device $k$', 7.1)
    for x, q in [(6, '0'), (56, '1'), (119, 'Q-1')]:
        l.text(x + 20.5, 16, rf'$q={q}$', 7.1)
        # Fills have no strokes; each boundary is drawn only once at a common width.
        p.draw_rect(fitz.Rect(x, 26, x + 41, 44), color=None, fill=PALE)
        p.draw_rect(fitz.Rect(x, 26, x + 13, 44), color=None, fill=(0.95,) * 3)
        p.draw_rect(fitz.Rect(x, 26, x + 41, 44), color=FRAME_COLOR, width=FRAME_WIDTH)
        line(p, [(x + 13, 26), (x + 13, 44)], color=FRAME_COLOR, width=FRAME_WIDTH)
        if q == '0':
            l.text(x + 6.5, 35, 'CPP', 5.7)
            l.text(x + 27, 35, 'AFDM', 6.6)
    l.text(108, 35, r'$\cdots$', 8.5)
    line(p, [(6, 50), (6, 55), (160, 55), (160, 50)], color=FRAME_COLOR, width=FRAME_WIDTH)
    l.text(83, 65, r'$Q$ AFDM frames', 7.5)
    line(p, [(37.6, 130.2), (8, 87), (8, 59)], color=GREY, width=0.45, dash='[2 2] 0')
    # UPA dimensions are relabelled at the final column scale.
    ud = fitz.open(reference)
    up = ud[2]
    recolor(
        ud,
        [
            ((0.611328, 0.290039, 0.0353088), (1, 1, 1)),
            ((0.917969, 0.438965, 0.0509949), (1, 1, 1)),
        ],
    )
    erase_text(
        up,
        [
            (519.5, 176.8, 525.2, 183),
            (550.8, 202.5, 556, 209),
            (524, 194, 530, 199),
            (523, 205, 529, 210),
        ],
    )
    clip = (508, 169, 565, 222)
    isolate(up, clip)
    a = crop(ud, 2, clip)
    al = Labels(57, 53)
    al.text(15, 10, r'$M_z$', 7.4)
    al.text(45, 38, r'$M_y$', 7.4)
    al.put(a[0])
    # Draw the leader first so its final point meets the array element beneath it.
    line(p, UPA_LEADER, color=(0.65,) * 3, width=0.4, dash='[2 2] 0')
    p.show_pdf_page(fitz.Rect(201, 87, 251, 133.5), a, 0)
    l.text(212, 78, 'UPA', 7.4)
    node(p, 11, 159, BLUE, r=2.4)
    l.text(17, 159, 'Active', 7, ha='left')
    node(p, 50, 159, r=2.4)
    l.text(56, 159, 'Inactive', 7, ha='left')
    l.text(139, 159, r'$K$ devices', 7.6)
    l.put(p)
    return out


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


def receiver(example, reference):
    BLACK = (0, 0, 0)
    GREEN = (0, 112 / 255, 74 / 255)
    RED = (1, 0, 0)
    PALE_GREEN = (0.89, 0.96, 0.92)
    PALE_RED = (1, 0.93, 0.93)
    # Network colors follow Cai's blue / light-green / orange layer coding.
    NODE_BLUE = (0.31, 0.57, 0.78)
    NODE_GREEN = (0.64, 0.80, 0.52)
    NODE_ORANGE = (0.92, 0.63, 0.44)

    # Fixed illustrative selection: first stored scene/device, v=1, antennas 0-2.
    with np.load(example, allow_pickle=False) as data:
        INPUT = np.abs(data['query'][3, 0, :3])
        OUTPUT = np.abs(data['estimate'][3, 0, :3])
    VMAX = float(max(INPUT.max(), OUTPUT.max()))
    CMAP = matplotlib.colormaps['viridis']

    def box(p, l, bounds, labels, color=BLACK, width=0.65, bold=False, fill=None):
        p.draw_rect(fitz.Rect(bounds), color=color, fill=fill, width=width)
        x = (bounds[0] + bounds[2]) / 2
        for y, text, size in labels:
            l.text(x, y, text, size, color=BLACK, fontweight='bold' if bold else 'normal')

    def arrow(p, pts, width=0.6):
        line(p, pts, color=BLACK, width=width, arrow=True)

    def classifier(p, x, y):
        layers = []
        for i, n in enumerate((3, 5, 1)):
            xx = x + 17 * i
            ys = [y] if n == 1 else [y - 10 + j * 20 / (n - 1) for j in range(n)]
            layers.append([(xx, yy) for yy in ys])
        for left, right in zip(layers, layers[1:]):
            for a in left:
                for z in right:
                    line(p, [a, z], color=(0.68,) * 3, width=0.25)
        for i, layer in enumerate(layers):
            for pt in layer:
                p.draw_circle(pt, 2.05, color=None, fill=(NODE_BLUE, NODE_GREEN, NODE_ORANGE)[i])

    def channel_stack(p, x, y, values):
        """Real saved magnitudes, identical normalization, vector cells, no filtering."""
        side = 25
        for i in reversed(range(3)):
            xx, yy = x + 2.5 * i, y - 2.5 * i
            for row in range(16):
                for col in range(16):
                    r = fitz.Rect(
                        xx + side * col / 16,
                        yy + side * row / 16,
                        xx + side * (col + 1) / 16,
                        yy + side * (row + 1) / 16,
                    )
                    p.draw_rect(r, color=None, fill=CMAP(values[i, row, col] / VMAX)[:3], width=0)
            p.draw_rect(
                fitz.Rect(xx, yy, xx + side, yy + side), color=(0.27, 0.37, 0.43), width=0.35
            )

    # Stable labels reproduce the adopted diagram without a disposable LaTeX build.
    labels = json.loads(
        (ROOT / 'src/configs/plots/receiver_labels.json').read_text(encoding='utf-8')
    )

    out = fitz.open()
    p = out.new_page(width=468, height=158)
    l = Labels(468, 158)
    box(p, l, (21, 26, 83, 54), [(40, 'MFLE', 9.5)], GREEN, 1.4, True, fill=PALE_GREEN)
    box(p, l, (21, 110, 83, 138), [(124, 'GPJD', 9.5)], RED, 1.4, True, fill=PALE_RED)
    l.text(52, 12, r'$\mathbf{Y},\widehat{\mathbf{A}}$', 8.5)
    arrow(p, [(52, 19), (52, 26)])
    arrow(p, [(31, 54), (31, 110)], 0.7)
    l.text(15, 82, r'$\mathbf{R}_k,v$', 8.3)
    arrow(p, [(73, 110), (73, 54)], 0.7)
    l.text(52, 82, r'$\mathbf{X}^{\rm pri},\gamma$', 8.2)

    line(p, [(83, 110), (116, 8)], color=BLACK, width=0.45, dash='[2 2] 0')
    line(p, [(83, 138), (116, 153)], color=BLACK, width=0.45, dash='[2 2] 0')
    p.draw_rect(fitz.Rect(116, 8, 466, 153), color=BLACK, width=1.4)

    # The same antenna slices enter and leave the denoiser, as in Cai Fig. 3.
    channel_stack(p, 125, 52, INPUT)
    l.text(140, 87, r'$\mathbf{R}_k,v$', 8.5)
    arrow(p, [(155, 65), (173, 65)])
    p.draw_circle((164, 65), 1.05, color=None, fill=BLACK)
    line(p, [(164, 65), (164, 125), (197, 125)], color=BLACK, width=0.6)
    l.text(181, 115, r'$\mathbf{R}_k,v$', 8.2)

    cd = fitz.open(reference)
    mappings = [
        ((0.3568628, 0.6, 0.827451), NODE_BLUE),
        ((0.6666667, 0.8196079, 0.5568628), NODE_GREEN),
        ((0.9254902, 0.6705883, 0.4941176), NODE_ORANGE),
    ]
    copy_paths(cd[9], p, (345, 86, 402, 124), (173, 49, 207, 77), mappings)
    l.text(190, 86, labels['denoiser'], 8.3)
    arrow(p, [(207, 65), (225, 65)])
    channel_stack(p, 225, 52, OUTPUT)
    l.text(240, 87, r'$\mathbf{F}_k$', 8.5)
    arrow(p, [(255, 65), (281, 65)])

    # Keep the variance estimate and device pooling visible.
    # Center the box between the two vertical branches; both horizontal arms are 19.25 pt.
    box(
        p,
        l,
        (183.25, 16, 287.25, 39),
        [
            (24, r'$\{\widehat\tau_k\}_{k=1}^{K}\ \to\ \tau^{\rm post}$', 8.5),
            (34, labels['variance'], 8),
        ],
    )
    arrow(p, [(164, 65), (164, 28), (183.25, 28)], 0.5)
    arrow(p, [(287.25, 28), (306.5, 28), (306.5, 48)], 0.5)
    box(
        p,
        l,
        (281, 48, 332, 90),
        [
            (56, 'Gaussian site', 8),
            (69, r'$\mathbf{H}_k^{\rm post},t_k$', 8.5),
            (78, labels['site'][0], 7),
            (86, labels['site'][1], 7),
        ],
    )
    l.text(306.5, 99, r'$(\mathbf{R}_k,v)$', 8)
    arrow(p, [(306.5, 95), (306.5, 90)], 0.45)

    # Both inputs meet outside the classifier. Neither enters a hidden neuron.
    line(p, [(240, 94), (240, 106), (197, 106), (197, 125)], color=BLACK, width=0.5)
    p.draw_circle((197, 125), 1.05, color=None, fill=BLACK)
    arrow(p, [(197, 125), (208.9, 125)], 0.6)
    classifier(p, 211, 125)
    l.text(228, 143, r'$z_\phi$', 8.5)
    arrow(p, [(247, 125), (281, 125)])
    l.text(264, 116, r'$\ell_k$', 8.3)
    box(p, l, (281, 113, 332, 138), [(120, r'$p_k$', 8.5), (131, labels['activity'], 8)])
    l.text(306.5, 146, r'$\rho$', 8)
    arrow(p, [(306.5, 142.5), (306.5, 138)], 0.4)

    box(
        p,
        l,
        (347, 67, 394, 103),
        [(78, r'$\widehat{\mathbf{X}}_k,\overline{t}_X$', 8.5), (94, labels['mixture'], 8)],
    )
    arrow(p, [(332, 68), (339, 68), (339, 75), (347, 75)])
    arrow(p, [(332, 125), (339, 125), (339, 94), (347, 94)])
    box(p, l, (405, 67, 461, 103), [(78, 'Extrinsic', 8.3), (94, labels['extrinsic'], 8)])
    arrow(p, [(394, 85), (405, 85)])
    l.text(433, 55, r'$(\mathbf{R}_k,v)$', 8)
    arrow(p, [(433, 61), (433, 67)], 0.45)
    arrow(p, [(433, 103), (433, 116)], 0.5)
    l.text(433, 128, r'$\mathbf{X}_{k,\rm out},\gamma_{\rm out}$', 8.2)
    l.put(p)
    return out
