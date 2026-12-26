"""Generate publication-ready B&W diagrams and decent-color graphs from real results.

Usage:
    cd acadguard-ai/backend
    .\\.venv\\Scripts\\python.exe -m scripts.generate_paper_figures
"""

import csv
from pathlib import Path
import sys
from typing import Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = (BACKEND_DIR / "results").resolve()
OUT_DIR = (RESULTS_DIR / "paper_figures").resolve()
OUT_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.fontsize": 9,
        "figure.dpi": 300,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    }
)


def _draw_bw_box(ax, x, y, w, h, text, bold=False, lw=1.4, linestyle="-", fill="#FFFFFF"):
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.03",
        linewidth=lw,
        linestyle=linestyle,
        edgecolor="#000000",
        facecolor=fill,
    )
    ax.add_patch(box)
    ax.text(
        x + w / 2,
        y + h / 2,
        text,
        ha="center",
        va="center",
        fontsize=8.5,
        fontweight="bold" if bold else "normal",
        color="#000000",
    )


def _draw_bw_arrow(ax, x1, y1, x2, y2, label="", lx_off=0.0, ly_off=0.02):
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>", color="#000000", lw=1.2, mutation_scale=12),
    )
    if label:
        ax.text(
            (x1 + x2) / 2 + lx_off,
            (y1 + y2) / 2 + ly_off,
            label,
            ha="center",
            va="center",
            fontsize=7.5,
            color="#000000",
            bbox=dict(boxstyle="square,pad=0.1", facecolor="#FFFFFF", edgecolor="none"),
        )


def make_fig1_architecture_bw() -> Path:
    """Fig 1: Black-and-white Two-Gate AcadGuard AI System Architecture Diagram."""
    fig, ax = plt.subplots(figsize=(10.5, 5.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.8)
    ax.axis("off")

    ax.text(
        5.0,
        5.55,
        "AcadGuard AI: Two-Gate Regulation-Isolated RAG Architecture",
        ha="center",
        va="center",
        fontsize=12,
        fontweight="bold",
        color="#000000",
    )

    # Row 1: Input & Detection
    _draw_bw_box(ax, 0.25, 4.2, 1.9, 0.85, "User Query +\nRegd. No. / Staff Scope", bold=True)
    _draw_bw_box(ax, 2.55, 4.2, 2.2, 0.85, "Cohort Detector\n(1A Regular / 5A Lateral)\n+ Intent Router")
    _draw_bw_box(ax, 5.25, 4.3, 1.9, 0.68, "Clarification Gate\n(If Scope Missing)", linestyle="--")
    _draw_bw_box(ax, 7.65, 4.2, 2.1, 0.85, "Verified FAQ Fast Path\n(Gate 1 + Gate 2 Checked,\n0 LLM Calls)", fill="#F2F2F2")

    _draw_bw_arrow(ax, 2.15, 4.62, 2.55, 4.62)
    _draw_bw_arrow(ax, 4.75, 4.62, 5.25, 4.62, "No Reg", ly_off=0.18)
    # Route FAQ Match cleanly below Clarification Gate
    ax.plot([4.35, 4.35, 8.7, 8.7], [4.2, 3.88, 3.88, 4.2], color="#000000", lw=1.2)
    ax.annotate("", xy=(8.7, 4.2), xytext=(8.7, 3.95), arrowprops=dict(arrowstyle="-|>", color="#000000", lw=1.2, mutation_scale=12))
    ax.text(6.5, 3.88, "FAQ Match", ha="center", va="center", fontsize=7.5, color="#000000", bbox=dict(boxstyle="square,pad=0.12", facecolor="#FFFFFF", edgecolor="none"))

    # Row 2: Two-Gate Pipeline (boxed, leaving right lane clear for Instant FAQ arrow)
    pipeline_frame = FancyBboxPatch(
        (0.25, 1.65),
        8.45,
        1.85,
        boxstyle="round,pad=0.02,rounding_size=0.04",
        linewidth=1.5,
        linestyle="--",
        edgecolor="#000000",
        facecolor="#FAFAFA",
    )
    ax.add_patch(pipeline_frame)
    ax.text(
        4.48,
        3.32,
        "Two-Gate Regulation Pipeline (Locked Cohort Only)",
        ha="center",
        va="center",
        fontsize=9,
        fontweight="bold",
        color="#000000",
    )

    _draw_bw_box(ax, 0.45, 1.9, 1.75, 1.1, "1. Query Norm.\nSynonyms +\nFollow-up Rules")
    _draw_bw_box(ax, 2.5, 1.9, 1.95, 1.1, "2. Gate 1: Cohort Lock\nChromaDB where={reg}\n+ Per-Reg BM25", bold=True, fill="#EFEFEF")
    _draw_bw_box(ax, 4.75, 1.9, 1.95, 1.1, "3. Gate 2: Supersession\nNetworkX Pruner\n+ Circular Inject", bold=True, fill="#EFEFEF")
    _draw_bw_box(ax, 7.0, 1.9, 1.5, 1.1, "4. Grounded LLM\nLocal Ollama\n+ Number Check")

    _draw_bw_arrow(ax, 3.3, 4.2, 1.35, 3.02, "Reg Mode", lx_off=-0.45, ly_off=0.08)
    _draw_bw_arrow(ax, 2.2, 2.45, 2.5, 2.45)
    _draw_bw_arrow(ax, 4.45, 2.45, 4.75, 2.45)
    _draw_bw_arrow(ax, 6.7, 2.45, 7.0, 2.45)

    # Row 3: Stores & Output
    _draw_bw_box(ax, 2.3, 0.25, 2.4, 0.9, "Persistent Vector & Rule Stores\nChromaDB (Cosine) + SQLite\n+ supersession_map.json")
    _draw_bw_box(ax, 5.5, 0.25, 4.25, 0.9, "Grounded Output + Transparency\nReadable Citations + Two-Gate Audit Log\n+ Latency Breakdown", bold=True)

    _draw_bw_arrow(ax, 3.48, 1.15, 3.48, 1.9)
    _draw_bw_arrow(ax, 7.75, 1.9, 7.2, 1.17)
    _draw_bw_arrow(ax, 9.25, 4.2, 9.25, 1.17, "Instant\n(0 LLM)", lx_off=0.0, ly_off=0.0)

    out = OUT_DIR / "fig1_twogate_architecture_bw.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


def make_fig2_isolation_flow_bw() -> Path:
    """Fig 2: Black-and-white Role Lock & Staff Compare Isolation Diagram."""
    fig, ax = plt.subplots(figsize=(10.0, 4.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.8)
    ax.axis("off")

    ax.text(
        5.0,
        4.5,
        "Cohort Isolation & Staff Compare Execution Model",
        ha="center",
        va="center",
        fontsize=12,
        fontweight="bold",
        color="#000000",
    )

    # Left: Student Profile Lock
    _draw_bw_box(ax, 0.3, 0.35, 4.3, 3.8, "", linestyle="-", fill="#FFFFFF")
    ax.text(2.45, 3.9, "(a) Student Profile Lock (RBAC)", ha="center", va="center", fontsize=9.5, fontweight="bold")
    _draw_bw_box(ax, 0.6, 2.95, 3.7, 0.65, "Student Request (23FE1A0542 -> R23)")
    _draw_bw_box(ax, 0.6, 1.9, 3.7, 0.65, "Backend Guard: Override Attempt?\nregulation_override='R19' -> HTTP 403", linestyle="--", fill="#F2F2F2")
    _draw_bw_box(ax, 0.6, 0.7, 3.7, 0.75, "Locked TwoGateRAG(reg='R23')\nZero Cross-Cohort Context", bold=True)
    _draw_bw_arrow(ax, 2.45, 2.95, 2.45, 2.55)
    _draw_bw_arrow(ax, 2.45, 1.9, 2.45, 1.45, "Valid", lx_off=0.35)

    # Right: Staff Compare Mode
    _draw_bw_box(ax, 5.2, 0.35, 4.5, 3.8, "", linestyle="-", fill="#FFFFFF")
    ax.text(7.45, 3.9, "(b) Staff Compare Mode (Isolated Contexts)", ha="center", va="center", fontsize=9.5, fontweight="bold")
    _draw_bw_box(ax, 5.5, 2.95, 3.9, 0.65, "Faculty Query + Scope: Compare (R23 vs R20)")
    _draw_bw_box(ax, 5.45, 1.75, 1.85, 0.8, "Pipeline A: R23\nGate 1 + Gate 2\nLLM Call #1", fill="#EFEFEF")
    _draw_bw_box(ax, 7.6, 1.75, 1.85, 0.8, "Pipeline B: R20\nGate 1 + Gate 2\nLLM Call #2", fill="#EFEFEF")
    _draw_bw_box(ax, 5.5, 0.7, 3.9, 0.65, "Side-by-Side Output + Separate Audit Logs\n(Contexts Never Merged in One Prompt)", bold=True)
    _draw_bw_arrow(ax, 6.7, 2.95, 6.38, 2.55)
    _draw_bw_arrow(ax, 8.2, 2.95, 8.52, 2.55)
    _draw_bw_arrow(ax, 6.38, 1.75, 6.7, 1.35)
    _draw_bw_arrow(ax, 8.52, 1.75, 8.2, 1.35)

    out = OUT_DIR / "fig2_isolation_flow_bw.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


def make_fig3_safety_comparison() -> Path:
    """Fig 3: Color grouped bar chart from eval_results.csv (n=64)."""
    rows: Dict[str, Dict[str, float]] = {}
    with (RESULTS_DIR / "eval_results.csv").open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows[r["system"]] = {k: float(v) for k, v in r.items() if k != "system"}

    systems = ["Vanilla RAG", "Cohort RAG (Gate 1)", "Two-Gate RAG"]
    metrics = [
        ("leakage_rate_pct", "Cross-Cohort Leakage (%) ↓"),
        ("citation_recall_pct", "Citation Recall (%) ↑"),
        ("clarification_accuracy_pct", "Clarification Acc. (%) ↑"),
    ]
    colors = ["#c44e52", "#2b8cbe", "#1b4f72"]

    x = np.arange(len(metrics))
    width = 0.25

    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    for i, sys_name in enumerate(systems):
        vals = [rows[sys_name][m[0]] for m in metrics]
        bars = ax.bar(x + (i - 1) * width, vals, width, label=sys_name, color=colors[i], edgecolor="#ffffff")
        for b in bars:
            h = b.get_height()
            ax.annotate(
                f"{h:.1f}%",
                xy=(b.get_x() + b.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
            )

    ax.set_ylabel("Percentage (%)")
    ax.set_title("Safety & Retrieval Comparison Across RAG Architectures (n = 64)")
    ax.set_xticks(x)
    ax.set_xticklabels([m[1] for m in metrics])
    ax.set_ylim(0, 115)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="#ffffff", edgecolor="#dddddd", loc="upper left")

    out = OUT_DIR / "fig3_leakage_safety_comparison.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


def make_fig4_anova_eta_squared() -> Path:
    """Fig 4: Color horizontal bar chart of Factorial ANOVA eta^2 on dev hit@3."""
    factors = ["Distance (Cosine vs IP)", "Reranker (None/MiniLM/BGE)", "Synonyms (Generic/All)", "Retriever (Dense/Hybrid/HyPE)", "Chunker (Legacy vs Clause-600)"]
    etas = [0.0000, 0.0031, 0.0042, 0.0260, 0.8414]
    pvals = ["p = 1.000", "p = 0.458", "p = 0.149", "p = 0.002*", "p < 0.001***"]
    colors = ["#95a5a6", "#95a5a6", "#6c8ebf", "#2b8cbe", "#1b4f72"]

    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    y = np.arange(len(factors))
    bars = ax.barh(y, etas, color=colors, height=0.55)
    for bar, val, pv in zip(bars, etas, pvals):
        ax.text(
            val + 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"η² = {val:.4f} ({pv})",
            va="center",
            ha="left",
            fontsize=8.5,
            fontweight="bold" if val >= 0.02 else "normal",
        )

    ax.set_yticks(y)
    ax.set_yticklabels(factors)
    ax.set_xlabel("Effect Size (Partial Eta Squared, η²)")
    ax.set_title("Factorial ANOVA Effect Sizes on hit@3 (72-Cell Dev Ablation, N = 26)")
    ax.set_xlim(0, 1.12)
    ax.grid(axis="x", linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    out = OUT_DIR / "fig4_anova_effect_sizes.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


def make_fig5_dev_vs_test() -> Path:
    """Fig 5: Color grouped bar chart of Locked Config dev (n=26) vs test (n=18) with 95% CIs."""
    labels = ["R@1 (%)", "hit@3 (60%, %)", "Clause hit@3 (80%, %)", "Page hit@3 (%)", "MRR (×100)"]
    dev_vals = [65.4, 92.3, 80.8, 100.0, 77.0]
    test_vals = [50.0, 72.2, 61.1, 83.3, 59.0]
    # 95% CI half-widths from ret5_test_summary.json where available
    dev_err_lo = [65.4 - 46.2, 92.3 - 80.8, 0, 0, 77.0 - 64.0]
    dev_err_hi = [84.6 - 65.4, 100.0 - 92.3, 0, 0, 90.0 - 77.0]
    test_err_lo = [50.0 - 27.8, 72.2 - 50.0, 0, 0, 59.0 - 39.0]
    test_err_hi = [72.2 - 50.0, 94.4 - 72.2, 0, 0, 80.0 - 59.0]

    x = np.arange(len(labels))
    width = 0.34

    fig, ax = plt.subplots(figsize=(8.8, 4.7))
    b1 = ax.bar(
        x - width / 2,
        dev_vals,
        width,
        yerr=[dev_err_lo, dev_err_hi],
        capsize=4,
        label="Dev Split (n = 26)",
        color="#2b8cbe",
        error_kw={"ecolor": "#1f3a52", "lw": 1.1},
    )
    b2 = ax.bar(
        x + width / 2,
        test_vals,
        width,
        yerr=[test_err_lo, test_err_hi],
        capsize=4,
        label="Test Split (--final, n = 18)",
        color="#e68a00",
        error_kw={"ecolor": "#6e4200", "lw": 1.1},
    )

    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.annotate(
                f"{h:.1f}",
                xy=(b.get_x() + b.get_width() / 2, h),
                xytext=(0, 4),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
            )

    ax.set_ylabel("Score (% / ×100)")
    ax.set_title("Locked Retrieval Config (Cosine + Hybrid + Legacy): Dev vs. Held-Out Test")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 118)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="#ffffff", edgecolor="#dddddd", loc="upper right")
    ax.text(
        0.02,
        0.93,
        "Cross-regulation leakage = 0.0% | Superseded citations = 0.0%",
        transform=ax.transAxes,
        fontsize=8.5,
        color="#1b4f72",
        fontweight="bold",
    )

    out = OUT_DIR / "fig5_dev_vs_test_metrics.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


def make_fig6_ablation_chunker_retriever() -> Path:
    """Fig 6: Color grouped bar chart of mean dev hit@3 by Chunker x Retriever from ablation.csv."""
    buckets: Dict[tuple, List[float]] = {}
    with (RESULTS_DIR / "ablation.csv").open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            key = (r["chunker"], r["retriever"])
            buckets.setdefault(key, []).append(float(r["hit3"]))

    retrievers = ["dense", "hybrid", "hybrid+hype"]
    ret_labels = ["Dense Only", "Hybrid (Dense + BM25)", "Hybrid + HyPE"]
    leg_means = [float(np.mean(buckets[("legacy", r)])) for r in retrievers]
    c600_means = [float(np.mean(buckets[("clause_600", r)])) for r in retrievers]

    x = np.arange(len(retrievers))
    width = 0.34

    fig, ax = plt.subplots(figsize=(7.8, 4.4))
    b1 = ax.bar(x - width / 2, leg_means, width, label="Legacy Clause-Structure Chunker", color="#1b4f72")
    b2 = ax.bar(x + width / 2, c600_means, width, label="Clause-600 Fixed-Window Chunker", color="#55a868")

    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.annotate(
                f"{h:.1f}%",
                xy=(b.get_x() + b.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8.5,
                fontweight="bold",
            )

    ax.set_ylabel("Mean Dev hit@3 (%)")
    ax.set_title("Mean Dev hit@3 Across Chunker and Retriever Strategies (72-Cell Ablation)")
    ax.set_xticks(x)
    ax.set_xticklabels(ret_labels)
    ax.set_ylim(0, 108)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="#ffffff", edgecolor="#dddddd", loc="upper right")

    out = OUT_DIR / "fig6_ablation_chunker_retriever.png"
    fig.savefig(out, facecolor="#FFFFFF")
    plt.close(fig)
    return out


if __name__ == "__main__":
    outputs = [
        make_fig1_architecture_bw(),
        make_fig2_isolation_flow_bw(),
        make_fig3_safety_comparison(),
        make_fig4_anova_eta_squared(),
        make_fig5_dev_vs_test(),
        make_fig6_ablation_chunker_retriever(),
    ]
    for p in outputs:
        print("GENERATED:", p)
