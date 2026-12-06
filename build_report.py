"""Build the six-page MiniOS report from local experiment artifacts."""

from pathlib import Path
from textwrap import fill

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

RESULTS = Path("results")


def page(pdf, number, title, body, image=None):
    figure = plt.figure(figsize=(8.27, 11.69), facecolor="white")
    figure.text(.08, .95, title, fontsize=19, weight="bold", color="#15304d")
    figure.text(.08, .90, body, fontsize=10, va="top", linespacing=1.5,
                family="monospace" if number == 5 else "sans-serif")
    if image:
        axis = figure.add_axes([.07, .09, .86, .54])
        axis.imshow(plt.imread(RESULTS / "plots" / image))
        axis.axis("off")
    figure.text(.08, .04, f"MiniOS Lab  |  {number} / 6", color="#4b6075")
    pdf.savefig(figure)
    plt.close(figure)


def probe_summary():
    data = pd.read_csv(RESULTS / "probe.csv")
    switches = data.groupby("workload").nonvoluntary_ctxt_switches.mean()
    wall = data[data.workload == "cpu"].groupby("nice").wall_seconds.mean()
    higher = switches.idxmax()
    return (
        f"{higher.upper()} workers averaged more involuntary switches in these trials.\n"
        f"CPU workers averaged {switches.cpu:.1f} and pipe readers {switches.io:.1f}.\n"
        "CPU workers stay runnable and can be preempted. Pipe reads often block voluntarily.\n"
        f"CPU mean wall times for nice 0, 5 and 10 were {wall[0]:.3f}, {wall[5]:.3f} and {wall[10]:.3f} s.\n"
        "Linux weights CPU shares by nice. MiniOS Round Robin uses a fixed quantum.\n"
        "Five trials ran on CPU 0 under Ubuntu 24.04 in WSL 2."
    )


def hidden_table():
    path = RESULTS / "secret_results.csv"
    if not Path("workloads/secret.csv").is_file() or not path.is_file():
        return "Pending release of the instructor's secret.csv."
    data = pd.read_csv(path)
    policies = data.apply(
        lambda row: f"RR {int(row.quantum)}" if row.algo == "rr" else row.algo.upper(), axis=1
    )
    metrics = data[["avg_wt", "avg_tat", "avg_rt", "switches"]].copy()
    metrics.insert(0, "policy", policies)
    best = metrics.loc[metrics.avg_wt.idxmin()]
    return (metrics.to_string(index=False, float_format=lambda value: f"{value:.2f}")
            + f"\n\n{best.policy} had the lowest mean wait ({best.avg_wt:.2f} ticks).")


def main():
    # Scheduler evaluation: assemble the design, measurements and submission evidence.
    summary = (RESULTS / "recommendations.txt").read_text(encoding="utf-8").splitlines()
    with PdfPages("REPORT.pdf", metadata={"Title": "MiniOS Lab — Semester Project"}) as pdf:
        page(pdf, 1, "MiniOS design", (
            "Subsystem          Data structure and responsibility\n\n"
            "Shell                  Command dispatcher and session state\n"
            "Process table    PID-indexed PCBs and state-transition history\n"
            "Scheduler         Ready queue, runtime copies, timeline and metrics\n"
            "Synchronization  Threads, mutexes, semaphores and event log\n"
            "Banker              Available, Allocation, Max and calculated Need\n"
            "Memory            Ordered blocks, page tables and replacement frames\n"
            "Probe               Child processes, Linux /proc and CSV measurements\n"
            "Benchmark        Seeded workloads, structured results and plots\n\n"
            "One workload can feed every scheduler because each simulation uses\n"
            "private runtime state. Algorithm tie breaks use arrival and PID. "
            "The shell\nhandles input errors and continues the session."
        ))
        page(pdf, 2, "Linux probe and waiting time", probe_summary(), "waiting_ci.png")
        page(pdf, 3, "Round Robin quantum sweep", (
            "The sweep compares quanta 1, 2, 4, 8 and 16 ticks across ten seeds.\n"
            "A shorter quantum gives jobs earlier turns at the cost of more switches.\n"
            "The simulator counts switches and assigns them zero simulated time."
        ), "rr_quantum.png")
        page(pdf, 4, "Recommendations and response time",
             "\n\n".join(fill(line, 89) for line in summary), "response.png")
        page(pdf, 5, "Hidden workload", hidden_table())
        page(pdf, 6, "Changes and team contributions", (
            "Change Request A\nPending instructor brief and reviewed change details.\n\n"
            "Change Request B\nPending instructor brief and reviewed change details.\n\n"
            "Contribution statement\nRecord each member's actual work and obtain their signature here.\n\n"
            "Member 1: ____________________    Signature: ____________________\n\n"
            "Member 2: ____________________    Signature: ____________________\n\n"
            "Member 3: ____________________    Signature: ____________________"
        ))


if __name__ == "__main__":
    main()
