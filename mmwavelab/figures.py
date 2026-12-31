"""Headless publication figures and numeric exports."""
import csv
from io import BytesIO, StringIO

import numpy as np
from scipy.signal import periodogram

TEAL = "#00796f"
CORAL = "#c04b32"


def label_change(change):
    if not change:
        return "Baseline"
    if "off" in change:
        return f"Bypass #{change['off']}"
    return "   ".join(f"{key}={v:g}" for key, v in change.items())


def axis_title(key):
    if key == "window_s":
        return "Window (s)"
    i, name = key.split(".", 1)
    title = {
        "lo": "Low cutoff (Hz)",
        "hi": "High cutoff (Hz)",
        "order": "Filter order",
        "bin": "Range bin",
        "channel": "Channel",
    }.get(name, name)
    return f"{title} [#{i}]"


def figure(data, cfg):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(cfg["mm"] / 25.4, cfg["mm"] / 25.4 * 0.59), layout="constrained")
    FigureCanvasAgg(fig)
    size = cfg["font"]
    mode = cfg["mode"]
    if mode < 3:
        ax = fig.subplots()
        rows = data["rows"]
        metric = cfg["metric"]
        ylabel = {
            "mae": "MAE (min$^{-1}$)",
            "focus": "Peak power fraction",
            "rmse": "RMSE (min$^{-1}$)",
            "magnitude": "Mean magnitude",
        }[metric]
        vals = np.array([r[metric] for r in rows], float)
        if mode == 0:
            xs = list(dict.fromkeys(r["change"][cfg["x"]] for r in rows[1:]))
            ys = list(dict.fromkeys(r["change"][cfg["y"]] for r in rows[1:]))
            grid = vals[1:].reshape(len(ys), len(xs))
            mesh = ax.pcolormesh(
                grid,
                cmap="viridis_r" if metric in ("mae", "rmse") else "viridis",
                edgecolors="white",
                linewidth=0.7,
            )
            fig.colorbar(mesh, ax=ax, label=ylabel)
            ax.set_xticks(
                np.arange(len(xs)) + 0.5, [f"{x:g}" for x in xs], rotation=45 if len(xs) > 7 else 0
            )
            ax.set_yticks(np.arange(len(ys)) + 0.5, [f"{y:g}" for y in ys])
            ax.set(xlabel=axis_title(cfg["x"]), ylabel=axis_title(cfg["y"]))
            if grid.size <= 48 and max(grid.shape) < 10:
                for (j, i), v in np.ndenumerate(grid):
                    if np.isfinite(v):
                        rgb = mesh.cmap(mesh.norm(v))
                        ax.text(
                            i + 0.5,
                            j + 0.5,
                            f"{v:.3f}",
                            color="white" if rgb[1] < 0.58 else "#102237",
                            ha="center",
                            va="center",
                            fontsize=max(6, size - 2),
                        )
        elif mode == 1:
            labels = [label_change(r["change"]) for r in rows]
            ax.barh(labels, vals, color=[TEAL] + [CORAL] * (len(rows) - 1))
            ax.invert_yaxis()
            ax.set_xlabel(ylabel)
            ax.grid(axis="x", alpha=0.2)
        else:
            ax.bar(
                np.arange(20), vals[1:], color=[CORAL if j == cfg["bin"] else TEAL for j in range(20)]
            )
            ax.axvline(cfg["bin"], alpha=0.55, color=CORAL, ls="--", lw=0.9)
            ax.set_xticks(range(0, 20, 2))
            ax.set(xlabel="Range bin", ylabel=ylabel)
            ax.grid(axis="y", alpha=0.2)
        if not np.isfinite(vals[1:]).any():
            ax.text(0.5, 0.5, "No valid values", ha="center", transform=ax.transAxes)
    elif mode == 3:
        ax = fig.subplots()
        t, f, z, ridge = (data[k] for k in ("t", "f", "z", "ridge"))
        stride = max(1, int(np.ceil(len(t) / 480)))
        tm = t[::stride]
        dt = (tm[1] - tm[0]) if len(tm) > 1 else cfg["segment"]
        edges = np.r_[tm - dt / 2, tm[-1] + dt / 2]
        dy = f[1] - f[0]
        image = ax.pcolormesh(
            edges, np.r_[f - dy / 2, f[-1] + dy / 2], z[:, ::stride], cmap="magma", vmin=-45, vmax=0
        )
        fig.colorbar(image, ax=ax, label="Relative power (dB)")
        ax.plot(
            t,
            ridge,
            color="#67fff0",
            linewidth=1.4,
            label="Peak frequency",
            marker="." if len(t) < 3 else None,
        )
        ax.set(xlabel="Time (s)", ylabel="Frequency (Hz)")
        ax.legend(loc="upper right", fontsize=size - 1)
    else:
        kind = cfg["paper"]
        axs = np.atleast_1d(fig.subplots(2 if kind == 0 else 1, 1))
        mono = cfg.get("palette") == "mono"
        for letter, x, c in zip("AB", data["signals"], ["black", "#444444"] if mono else [TEAL, CORAL]):
            style = "--" if mono and letter == "B" else "-"
            if kind != 2:
                axs[0].plot(data["t"], x, color=c, lw=1.1, ls=style, label=letter)
                axs[0].set(xlabel="Time (s)", ylabel="Phase (rad)")
            if kind != 1:
                f, p = periodogram(x, cfg["fs"], window="hann", nfft=max(2048, len(x)))
                axs[-1].plot(
                    f,
                    10 * np.log10(np.maximum(p / max(1e-20, p.max()), 1e-8)),
                    color=c,
                    lw=1.1,
                    ls=style,
                    label=letter,
                )
                axs[-1].set(
                    xlabel="Frequency (Hz)",
                    ylabel="Power (dB)",
                    xlim=(0, min(cfg.get("max_hz", 3), cfg["fs"] / 2)),
                    ylim=(-65, 3),
                )
        for ax in axs:
            ax.legend(loc="upper right", fontsize=size - 1, ncol=2)
            ax.grid(alpha=0.19)
    for ax in fig.axes:
        ax.tick_params(labelsize=max(6, size - 1), colors="#314561")
        ax.xaxis.label.set_size(size)
        ax.yaxis.label.set_size(size)
        ax.set_axisbelow(True)
        for side in ("right", "top"):
            ax.spines[side].set_visible(False)
    if cfg["title"]:
        fig.suptitle(cfg["title"], fontsize=size + 1, fontweight="bold", parse_math=False)
    if mode == 4:
        from matplotlib.text import Text

        for item in fig.findobj(Text):
            item.set_fontfamily(cfg.get("family", "DejaVu Sans"))
    return fig


def render(fig, fmt, dpi):
    from matplotlib import rc_context

    buf = BytesIO()
    with rc_context({"pdf.fonttype": 42, "svg.fonttype": "path", "text.usetex": False}):
        fig.savefig(buf, format=fmt, dpi=dpi, facecolor="white")
    return buf.getvalue()


def csv_bytes(data):
    with StringIO(newline="") as f:
        writer = csv.writer(f)
        if "rows" in data:
            rows = data["rows"]
            writer.writerow(rows[0].keys())
            for row in rows:
                writer.writerow([label_change(row["change"]), *list(row.values())[1:]])
        elif "ridge" in data:
            writer.writerow(["time_s", "peak_hz", "rate_per_min", *[f"db_{v:.6g}Hz" for v in data["f"]]])
            for t, r, z in zip(data["t"], data["ridge"], data["z"].T):
                writer.writerow([t, r if np.isfinite(r) else "", 60 * r if np.isfinite(r) else "", *z])
        else:
            writer.writerow(["time_s", "a_rad", "b_rad"])
            writer.writerows(zip(data["t"], *data["signals"]))
        return f.getvalue().encode("utf-8-sig")
