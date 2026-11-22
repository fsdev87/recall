"""The deck's charts, as PNGs. One axis each, fixed colour per role, values labelled directly."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

FOLDER = Path(__file__).resolve().parent / "charts"

# Checked for colour-blind separation and contrast. Colour follows the role, never the rank.
OURS, BASELINE, SECOND_BASELINE = "#058C7E", "#D97A1E", "#7A5FC0"
INK, MUTED, GRID = "#22302E", "#5B6866", "#E2E6E5"

plt.rcParams.update(
    {
        "font.family": "Calibri",
        "font.size": 13,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": INK,
        "ytick.color": MUTED,
        "axes.edgecolor": GRID,
        "axes.titlesize": 15,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
    }
)


def grouped(name: str, title: str, labels: list[str], series: list[tuple[str, list, str]],
            size: tuple[float, float], percent: bool = True) -> Path:
    """`series` is (legend, values, colour). None is drawn as "n/a", never as a zero."""
    figure, axis = plt.subplots(figsize=size, dpi=200)
    count = len(series)
    width = min(0.8 / count, 0.36)
    scale = 100 if percent else 1
    top = max((v * scale for _, values, _ in series for v in values if v is not None), default=1)
    for index, (legend, values, colour) in enumerate(series):
        at = [x + (index - (count - 1) / 2) * width for x in range(len(labels))]
        heights = [(v or 0) * scale for v in values]
        axis.bar(at, heights, width * 0.9, label=legend, color=colour, zorder=3)
        for x, value, height in zip(at, values, heights, strict=True):
            shown = "n/a" if value is None else (f"{height:.0f}" if percent else f"{height:.1f}")
            axis.text(x, height + top * 0.015, shown, ha="center", va="bottom", fontsize=11, color=INK, zorder=4)
    axis.set_xticks(range(len(labels)), labels)
    axis.set_ylim(0, 112 if percent else top * 1.18)
    if percent:
        axis.set_yticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100%"])
    axis.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    axis.tick_params(length=0)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.set_title(title, pad=30 if count > 1 else 12)
    if count > 1:
        axis.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncol=count, frameon=False, fontsize=12)
    figure.tight_layout()
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{name}.png"
    figure.savefig(path, facecolor="white")
    plt.close(figure)
    return path


def latency(name: str, title: str, rows: list[tuple[str, float, float]], size: tuple[float, float]) -> Path:
    """p50 to p95 as a range with both ends marked, in seconds."""
    figure, axis = plt.subplots(figsize=size, dpi=200)
    positions = list(range(len(rows)))[::-1]
    top = max(p95 for _, _, p95 in rows)
    for y, (_, p50, p95) in zip(positions, rows, strict=True):
        axis.plot([p50, p95], [y, y], color=GRID, linewidth=5, zorder=2, solid_capstyle="round")
        axis.scatter([p50], [y], s=90, color=OURS, zorder=3, edgecolor="white", linewidth=1.5)
        axis.scatter([p95], [y], s=90, color=BASELINE, zorder=3, marker="D", edgecolor="white", linewidth=1.5)
        axis.text(p95 + top * 0.025, y, f"{p50:.1f} / {p95:.1f} s", va="center", fontsize=11, color=INK)
    axis.scatter([], [], s=90, color=OURS, label="p50")
    axis.scatter([], [], s=90, color=BASELINE, marker="D", label="p95")
    axis.set_yticks(positions, [label for label, _, _ in rows])
    axis.set_xlim(0, top * 1.32)
    axis.set_xlabel("seconds")
    axis.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
    axis.tick_params(length=0)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.set_title(title, pad=30)
    axis.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncol=2, frameon=False, fontsize=12)
    figure.tight_layout()
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{name}.png"
    figure.savefig(path, facecolor="white")
    plt.close(figure)
    return path
