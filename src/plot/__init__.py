"""Render figures from checked experiment summaries."""


def render(kind, out, summary):
    import matplotlib

    matplotlib.use("Agg")
    out.mkdir(parents=True, exist_ok=True)
    if kind == "denoise":
        from plot.channel_denoising import plot

        plot(out, summary)
    elif kind == "conv":
        from plot.convergence import plot

        plot(out, summary)
    elif kind in ("pilot", "scan"):
        from plot.performance import plot

        plot(kind, out, summary)
    else:
        raise ValueError(kind)
