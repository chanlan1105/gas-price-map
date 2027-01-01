"""
Generates the explanatory figures for ``design/history/trend/README.md`` from ``data/history.sqlite``.

Usage
-----
uv run python design/history/trend/make_figures.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from scripts import history, stats  # noqa: E402

OUT_DIR = Path(__file__).parent / "output"
ROLLING_WINDOW = 24
ROLLING_MIN_SAMPLES = 12
FLAT_RATE = 0.4
SHARP_RATE = 1.5
REVERSAL_MIN_SWING = 1.5

# Match the statistics page palette.
BLUE = "#007aff"
RED = "#c0392b"
GREEN = "#1e8e3e"
GRAY = "#555555"
LIGHT_GRAY = "#b8c0cc"
ORANGE = "#d47318"


def _combine_mean(clusters: list[dict], steps: int) -> np.ndarray:
    """Computes the hourly mean price series across the given clusters."""
    out = np.full(steps, np.nan)
    for i in range(steps):
        n = sum(c["series"]["n"][i] for c in clusters)
        if n:
            out[i] = sum(c["series"]["sum"][i] for c in clusters if c["series"]["n"][i]) / n
    return out


def _rolling_mean(values: np.ndarray) -> np.ndarray:
    """Computes the trailing 24-hour rolling mean, requiring at least 12 valid samples."""
    out = np.full(len(values), np.nan)
    for i in range(len(values)):
        seg = values[max(0, i - ROLLING_WINDOW + 1) : i + 1]
        valid = seg[~np.isnan(seg)]
        if len(valid) >= ROLLING_MIN_SAMPLES:
            out[i] = float(valid.mean())
    return out


def _analyse(values: np.ndarray, times: np.ndarray, hours: int) -> dict:
    """Mirrors ``computeTrend`` from ``assets/stats.html`` and returns arrays for plotting."""
    steps = len(values)
    first = max(0, steps - 1 - hours)
    last = steps - 1
    smoothed = _rolling_mean(values)

    idx = np.arange(first, last + 1)
    dates = np.array([datetime.fromtimestamp(float(t), timezone.utc) for t in times[idx]])
    raw_y = values[idx]
    smooth_y = smoothed[idx]

    # Raw OLS fit (for the smoothing comparison figure).
    rm = ~np.isnan(raw_y)
    rx = np.arange(len(idx))[rm] / 24.0
    raw_slope, raw_intercept = np.polyfit(rx, raw_y[rm], 1)

    # Smoothed OLS fit (matches assets/stats.html).
    sm = ~np.isnan(smooth_y)
    sx = np.arange(len(idx))[sm] / 24.0
    sy = smooth_y[sm]
    slope, intercept = np.polyfit(sx, sy, 1)

    if slope >= SHARP_RATE:
        label, color = "Rising sharply", RED
    elif slope >= FLAT_RATE:
        label, color = "Rising", RED
    elif slope <= -SHARP_RATE:
        label, color = "Falling sharply", GREEN
    elif slope <= -FLAT_RATE:
        label, color = "Falling", GREEN
    else:
        label, color = "Steady", GRAY

    # Reversal swing measured against both endpoints.
    s_dates = dates[sm]
    min_i = int(np.argmin(sy))
    max_i = int(np.argmax(sy))
    dip = float(min(sy[0] - sy[min_i], sy[-1] - sy[min_i])) if 0 < min_i < len(sy) - 1 else 0.0
    peak = float(min(sy[max_i] - sy[0], sy[max_i] - sy[-1])) if 0 < max_i < len(sy) - 1 else 0.0
    reversal = ""
    if dip >= REVERSAL_MIN_SWING and dip >= peak:
        reversal = "dipped, then rebounded"
    elif peak >= REVERSAL_MIN_SWING:
        reversal = "rose, then fell"

    return {
        "dates": dates,
        "raw_y": raw_y,
        "raw_fit": raw_slope * (np.arange(len(idx)) / 24.0) + raw_intercept,
        "raw_slope": float(raw_slope),
        "s_dates": s_dates,
        "sy": sy,
        "s_fit": slope * sx + intercept,
        "slope": float(slope),
        "delta": float(sy[-1] - sy[0]),
        "label": label,
        "color": color,
        "min_i": min_i,
        "max_i": max_i,
        "dip": dip,
        "peak": peak,
        "reversal": reversal,
    }


def _style_axes(ax: plt.Axes, date_fmt: str = "%b %d") -> None:
    """Applies clean minimal styling shared by all figures."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.grid(axis="y", color="#eeeeee", linewidth=0.8)
    ax.tick_params(colors="#555555", labelsize=8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter(date_fmt))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=4))


def make_smoothing_figure(series_by_name: dict[str, np.ndarray], times: np.ndarray) -> None:
    """Compares raw hourly OLS vs. 24 h rolling-mean OLS on Terrebonne / Mascouche (24 h and 3 d)."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), dpi=160)
    panels = [
        (axes[0], "Terrebonne / Mascouche", 24, "24 h window (daily cycle dominates)", "%H:%M"),
        (axes[1], "Terrebonne / Mascouche", 72, "3 d window (true direction emerges)", "%b %d"),
    ]
    for ax, name, hours, subtitle, dfmt in panels:
        a = _analyse(series_by_name[name], times, hours)
        ax.plot(a["dates"], a["raw_y"], color=LIGHT_GRAY, linewidth=1.4, label="Raw hourly mean")
        ax.plot(
            a["dates"],
            a["raw_fit"],
            color=ORANGE,
            linestyle="--",
            linewidth=1.8,
            label=f"Raw OLS ({a['raw_slope']:+.2f} ¢/day)",
        )
        ax.plot(a["s_dates"], a["sy"], color=BLUE, linewidth=2.2, label="24 h rolling mean")
        ax.plot(
            a["s_dates"],
            a["s_fit"],
            color=GREEN,
            linewidth=2.0,
            linestyle="-",
            label=f"Smoothed OLS ({a['slope']:+.2f} ¢/day)",
        )
        _style_axes(ax, dfmt)
        ax.set_title(f"{name}\n{subtitle}", fontsize=10, fontweight="bold", color="#222222", pad=8)
        ax.set_ylabel("¢/L", fontsize=9, color="#555555")
        ax.legend(frameon=False, fontsize=7.8, loc="best")

    fig.suptitle("Why we smooth with a 24 h rolling mean before fitting a trend", fontsize=11.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "smoothing_24h.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_labels_figure(series_by_name: dict[str, np.ndarray], times: np.ndarray) -> None:
    """Shows the five slope bands on a number line above four representative smoothed curves."""
    fig = plt.figure(figsize=(10, 5.2), dpi=160)
    gs = fig.add_gridspec(2, 4, height_ratios=[1.15, 1.45], hspace=0.55, wspace=0.28)

    # --- Top row: slope threshold number line -----------------------------------------
    ax_bar = fig.add_subplot(gs[0, :])
    xlim = (-2.3, 1.9)
    bands = [
        (xlim[0], -SHARP_RATE, "#d8f3df", GREEN, "Falling\nsharply\n(≤ −1.5)"),
        (-SHARP_RATE, -FLAT_RATE, "#eaf8ee", GREEN, "Falling\n(−1.5 to −0.4)"),
        (-FLAT_RATE, FLAT_RATE, "#f0f1f3", GRAY, "Steady\n(−0.4 to +0.4)"),
        (FLAT_RATE, SHARP_RATE, "#fdecea", RED, "Rising\n(+0.4 to +1.5)"),
        (SHARP_RATE, xlim[1], "#fad4d0", RED, "Rising\nsharply\n(≥ +1.5)"),
    ]
    for lo, hi, bg, fg, text in bands:
        ax_bar.axvspan(lo, hi, ymin=0.22, ymax=0.72, color=bg, zorder=1)
        ax_bar.text((lo + hi) / 2, 0.80, text, ha="center", va="bottom", fontsize=7.8, color=fg, fontweight="bold", transform=ax_bar.get_xaxis_transform())
    for boundary in (-SHARP_RATE, -FLAT_RATE, FLAT_RATE, SHARP_RATE):
        ax_bar.axvline(boundary, ymin=0.22, ymax=0.72, color="#ffffff", linewidth=1.5, zorder=2)

    examples = [
        ("Terrebonne / Mascouche", 72, "Terrebonne\n(3 d)", 0.05, "bottom"),
        ("Châteauguay / Brossard", 336, "Châteauguay\n(14 d)", 0.56, "bottom"),
        ("Longueuil / Brossard", 72, "Longueuil\n(3 d)", 0.05, "bottom"),
        ("Saint-Jean-sur-Richelieu", 168, "St-Jean\n(7 d)", 0.56, "bottom"),
        ("Sorel-Tracy", 72, "Sorel-Tracy\n(3 d)", 0.05, "bottom"),
        ("Repentigny / L'Assomption", 72, "Repentigny\n(3 d)", 0.05, "bottom"),
    ]
    for name, hours, short, y_text, va in examples:
        a = _analyse(series_by_name[name], times, hours)
        ax_bar.plot(a["slope"], 0.45, "o", color=a["color"], markersize=7.5, markeredgecolor="white", markeredgewidth=1.2, zorder=4)
        ax_bar.text(a["slope"], y_text, short, ha="center", va=va, fontsize=7.0, color="#333333")

    ax_bar.set_xlim(*xlim)
    ax_bar.set_ylim(0, 1.0)
    ax_bar.set_yticks([])
    ax_bar.set_xlabel("Smoothed OLS slope (¢/day)", fontsize=9, color="#444444")
    for side in ("top", "right", "left"):
        ax_bar.spines[side].set_visible(False)
    ax_bar.spines["bottom"].set_color("#cccccc")
    ax_bar.tick_params(axis="x", colors="#555555", labelsize=8)

    # --- Bottom row: four representative curves ---------------------------------------
    cards = [
        ("Terrebonne / Mascouche", 72, "Terrebonne (3 d)"),
        ("Longueuil / Brossard", 72, "Longueuil (3 d)"),
        ("Sorel-Tracy", 72, "Sorel-Tracy (3 d)"),
        ("Repentigny / L'Assomption", 72, "Repentigny (3 d)"),
    ]
    for col, (name, hours, title) in enumerate(cards):
        ax = fig.add_subplot(gs[1, col])
        a = _analyse(series_by_name[name], times, hours)
        ax.plot(a["s_dates"], a["sy"], color=BLUE, linewidth=2.0)
        ax.plot(a["s_dates"], a["s_fit"], color=a["color"], linestyle="--", linewidth=1.6)
        _style_axes(ax, "%b %d")
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=1))
        ax.tick_params(axis="x", labelsize=7)
        if col == 0:
            ax.set_ylabel("24 h avg (¢/L)", fontsize=8.5, color="#555555")
        pad = max(1.0, (a["sy"].max() - a["sy"].min()) * 0.25)
        ax.set_ylim(a["sy"].min() - pad, a["sy"].max() + pad)
        slope_disp = 0.0 if abs(a["slope"]) < 0.005 else a["slope"]
        ax.set_title(f"{title}\n{a['label']} ({slope_disp:+.2f} ¢/d)", fontsize=8.6, fontweight="bold", color=a["color"], pad=5)

    fig.suptitle("Mapping OLS slope (¢/day) to the five trend labels", fontsize=11.5, fontweight="bold", y=1.03)
    fig.savefig(OUT_DIR / "trend_labels.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_reversals_figure(series_by_name: dict[str, np.ndarray], times: np.ndarray) -> None:
    """Illustrates included vs. excluded reversal qualifiers using dipSwing and peakSwing."""
    cases = [
        ("Saint-Hyacinthe", 72, "Saint-Hyacinthe (3 d)"),
        ("Montréal (West Island)", 336, "West Island (14 d)"),
        ("Terrebonne / Mascouche", 336, "Terrebonne (14 d)"),
        ("Châteauguay / Brossard", 72, "Châteauguay (3 d)"),
        ("Longueuil / Brossard", 72, "Longueuil (3 d)"),
        ("Saint-Jean-sur-Richelieu", 168, "St-Jean (7 d)"),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(10.5, 5.8), dpi=160)
    for idx, (name, hours, short) in enumerate(cases):
        ax = axes[idx // 3, idx % 3]
        a = _analyse(series_by_name[name], times, hours)
        sy = a["sy"]
        sd = a["s_dates"]

        ax.plot(sd, sy, color=BLUE, linewidth=2.0, zorder=3)
        ax.plot(sd, a["s_fit"], color=a["color"], linestyle="--", linewidth=1.2, alpha=0.8, zorder=2)
        ax.plot([sd[0], sd[-1]], [sy[0], sy[-1]], "o", color="#222222", markersize=4.5, zorder=5)

        # Annotate the larger interior swing against the nearer endpoint level.
        is_dip = a["dip"] >= a["peak"]
        swing = a["dip"] if is_dip else a["peak"]
        if swing > 0.1:
            pt_i = a["min_i"] if is_dip else a["max_i"]
            ref_y = min(sy[0], sy[-1]) if is_dip else max(sy[0], sy[-1])
            color = ORANGE if swing >= REVERSAL_MIN_SWING else "#999999"
            ax.axhline(ref_y, color=color, linestyle=":", linewidth=1.0, zorder=1)
            ax.plot(sd[pt_i], sy[pt_i], "o", color=color, markersize=5.5, markeredgecolor="white", zorder=6)
            ax.annotate(
                "",
                xy=(sd[pt_i], sy[pt_i]),
                xytext=(sd[pt_i], ref_y),
                arrowprops={"arrowstyle": "<->", "color": color, "lw": 1.6},
                zorder=5,
            )
            tag = f"{'dip' if is_dip else 'peak'} = {swing:.2f}¢"
            align_left = pt_i < len(sd) * 0.65
            ax.text(
                sd[pt_i],
                (sy[pt_i] + ref_y) / 2,
                f"  {tag}" if align_left else f"{tag}  ",
                color=color,
                fontsize=7.3,
                fontweight="bold",
                va="center",
                ha="left" if align_left else "right",
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.2, "alpha": 0.88},
                zorder=7,
            )
        else:
            ax.text(0.5, 0.12, "monotonic (0.00¢ swing)", transform=ax.transAxes, ha="center", fontsize=7.3, color="#777777")

        _style_axes(ax, "%b %d")
        pad = max(1.0, (sy.max() - sy.min()) * 0.22)
        ax.set_ylim(sy.min() - pad, sy.max() + pad)
        if idx % 3 == 0:
            ax.set_ylabel("24 h avg (¢/L)", fontsize=8.5, color="#555555")
        sub = a["reversal"] if a["reversal"] else "no secondary label"
        title_color = "#222222" if a["reversal"] else "#666666"
        ax.set_title(f"{short}\n{a['label']} · {sub}", fontsize=8.7, fontweight="bold", color=title_color, pad=6)

    fig.text(0.5, 0.99, "Secondary reversal labels: swing ≥ 1.5¢ from both endpoints", ha="center", fontsize=11.5, fontweight="bold")
    fig.text(0.5, 0.945, "Top row: included (orange ≥ 1.5¢)   ·   Bottom row: excluded (gray < 1.5¢ or monotonic)", ha="center", fontsize=8.6, color="#666666")
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    fig.savefig(OUT_DIR / "reversals.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    """Loads the local history database and writes all trend README figures."""
    conn = history.connect()
    try:
        latest = conn.execute("SELECT MAX(fetched_at) FROM runs").fetchone()[0]
        end = datetime.strptime(latest, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        data = stats.build_stats(conn, now=end)
    finally:
        conn.close()

    if data is None:
        raise SystemExit("No price history found.")

    steps = len(data["times"])
    times = np.array(data["times"], dtype=float)
    series_by_name = {"All regions": _combine_mean(data["clusters"], steps)}
    for cluster in data["clusters"]:
        series_by_name[cluster["name"]] = _combine_mean([cluster], steps)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_smoothing_figure(series_by_name, times)
    make_labels_figure(series_by_name, times)
    make_reversals_figure(series_by_name, times)
    print(f"Wrote 3 figures to {OUT_DIR} (snapshot {latest})")


if __name__ == "__main__":
    main()
