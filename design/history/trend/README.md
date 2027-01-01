# Trend labels: how they are calculated

This document explains how the statistics page ([`assets/stats.html`](../../../assets/stats.html)) computes the **Trend** label and optional reversal note for **3 d**, **7 d**, and **14 d** windows. All figures use `data/history.sqlite` (Régulier, 481 runs ending `2027-01-01 16:20 UTC` / `11:20` Montréal time).

Reproduce the charts with:

```bash
uv run python design/history/trend/make_figures.py
```

## Why not use the raw hourly prices?

In Greater Montréal, stations jump roughly **+5¢ to +10¢** around `00:20` local time every night and drift downward over the day (see [`../clustering/README.md`](../clustering/README.md)). A linear fit on the raw hourly mean picks up *where in that daily cycle the window starts and ends* rather than whether the underlying price level moved:

![Why we smooth with a 24 h rolling mean before fitting a trend](output/smoothing_24h.png)

On **Terrebonne / Mascouche (24 h)**, the raw fit reports `+13.99 ¢/day` simply because the window starts before the midnight jump and ends on the plateau, while the 24 h rolling mean actually trends down (`−2.79 ¢/day`). On **3 d+**, smoothing cancels the daily cycle and lets the underlying direction come through. That is why trend cards are **hidden on the 24 h window**.

## Step 1: Smooth with a trailing 24-hour rolling mean

For every hourly step `i` in the full 14-day series, average the non-missing hourly mean prices in `[max(0, i − 23), i]`. A point is kept only if at least **12** hourly samples exist (`ROLLING_MIN_SAMPLES = 12`), so partial data at the start of history does not skew the curve.

## Step 2: Fit a straight line inside the selected window

Take all valid rolling-mean points `(x, y)` inside the selected window (`[first, last]`), where `x` is elapsed **days** (`(i - first) / 24`) and `y` is the rolling mean price in `¢/L`.

Compute the ordinary least squares (OLS) slope `rate` in **¢/day**:

```text
rate = sum((x_i - mean(x)) * (y_i - mean(y))) / sum((x_i - mean(x))^2)
```

Using `¢/day` keeps the categories comparable across **3 d**, **7 d**, and **14 d** instead of treating a `3¢` total shift the same over 3 days and 14 days. The card also displays the net change (`y_end - y_start`) alongside the label (e.g., `−2.8¢ avg`).

## Step 3: Map the slope to one of five labels

Thresholds in [`assets/stats.html`](../../../assets/stats.html): `TREND_FLAT_RATE = 0.4 ¢/day` and `TREND_SHARP_RATE = 1.5 ¢/day`.

| Label | Slope (`¢/day`) | Direction colour |
| :--- | :---: | :--- |
| **Rising sharply** | `≥ +1.5` | Red (more expensive) |
| **Rising** | `+0.4` to `< +1.5` | Red |
| **Steady** | `−0.4` to `+0.4` | Neutral gray |
| **Falling** | `−1.5` to `< −0.4` | Green (cheaper) |
| **Falling sharply** | `≤ −1.5` | Green |

![Mapping OLS slope to the five trend labels](output/trend_labels.png)

*Note on slope vs. net change:* **All regions (7 d)** ended `−2.8¢` lower than it started (`150.0¢ → 147.2¢`), yet its OLS slope across the full 7 days is `−0.28 ¢/day`, so it reads **Steady** (`−2.8¢ avg`). **Terrebonne / Mascouche (14 d)** (below) ended `+3.5¢` higher than it started, but rose and then fell back, leaving an OLS slope of just `+0.02 ¢/day` (**Steady**).

## Step 4: Secondary reversal labels

A single slope can hide a meaningful V-shape or Λ-shape inside the window. Rather than inventing extra primary trend categories, the code appends a short secondary qualifier **only when an interior minimum or maximum sits at least `1.5¢` (`REVERSAL_MIN_SWING = 1.5`) away from both endpoints** of the smoothed curve:

```text
dipSwing  = min(y_start - y_min, y_end - y_min)   # 0 if min is at start or end
peakSwing = min(y_max - y_start, y_max - y_end)   # 0 if max is at start or end
```

- If `dipSwing >= 1.5` and `dipSwing >= peakSwing` → **`dipped, then rebounded`**
- Else if `peakSwing >= 1.5` → **`rose, then fell`**
- Otherwise → **no secondary label**

Measuring distance from **both** endpoints is what filters out monotonic moves and tiny wobbles:

- A **monotonic drop** has its minimum at the end (`dipSwing = 0`), so it gets no reversal note.
- A **shallow bounce** under `1.5¢` is ignored so the card stays uncluttered.
- If a curve has **both** an interior dip and an interior peak `>= 1.5¢` from both ends (like **West Island 14 d**: `dip = 4.39¢`, `peak = 2.66¢`), the **larger swing wins** so at most one qualifier is ever shown.

![Secondary reversal labels: included vs excluded](output/reversals.png)

## Constants to tune

All thresholds live together near the statistics block in [`assets/stats.html`](../../../assets/stats.html):

- `PERIOD_STATS_MIN_HOURS = 72` — shortest window that displays Trend and Lowest.
- `ROLLING_WINDOW_HOURS = 24` / `ROLLING_MIN_SAMPLES = 12` — smoothing window and minimum valid hours.
- `TREND_FLAT_RATE = 0.4` — boundary (`¢/day`) between Steady and Rising/Falling.
- `TREND_SHARP_RATE = 1.5` — boundary (`¢/day`) for sharp rises or drops.
- `REVERSAL_MIN_SWING = 1.5` — minimum swing (`¢`) from both endpoints to show a secondary label.
