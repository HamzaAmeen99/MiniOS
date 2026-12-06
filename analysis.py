"""Plot seeded benchmarks and summarize scheduler recommendations."""

from pathlib import Path

import matplotlib
import pandas as pd

from minios.bench import WORKLOADS, starvation_wait

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULTS = Path("results")


def save(fig, name: str) -> None:
    fig.tight_layout()
    fig.savefig(RESULTS / "plots" / name, dpi=160)
    plt.close(fig)


def plot_waiting(data) -> None:
    # Lecture 7: compare policy means and t intervals across ten seed runs.
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for workload, axis in zip(WORKLOADS, axes):
        group = data[data.workload == workload].groupby("policy").avg_wt
        stats = group.agg(["mean", "sem", "count"])
        if not stats["count"].eq(10).all():
            raise ValueError("Expected ten benchmark seeds per workload and policy")
        axis.bar(stats.index, stats["mean"], yerr=2.262157 * stats["sem"], capsize=3)
        axis.set_title(workload)
        axis.set_xlabel("Scheduling policy")
        axis.set_ylabel("Mean waiting time (ticks)")
        axis.tick_params(axis="x", rotation=45)
    fig.suptitle("Mean waiting time with 95% confidence intervals")
    save(fig, "waiting_ci.png")


def plot_quantum(data) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    rr = data[data.algo == "rr"]
    for workload in WORKLOADS:
        group = rr[rr.workload == workload].groupby("quantum")[["avg_wt", "switches"]].mean()
        for axis, metric, label in zip(
            axes, ("avg_wt", "switches"), ("Mean waiting time (ticks)", "Mean context switches (count)")
        ):
            axis.plot(group.index, group[metric], marker="o", label=workload)
            axis.set(xlabel="Round Robin quantum (ticks)", ylabel=label, xticks=[1, 2, 4, 8, 16])
    axes[0].legend()
    fig.suptitle("Round Robin quantum, waiting time, and context switches")
    save(fig, "rr_quantum.png")


def plot_response(data) -> None:
    means = data.groupby(["policy", "workload"]).avg_rt.mean().unstack()
    axis = means.plot.bar(figsize=(10, 4), rot=45)
    axis.set(title="Mean response time by scheduling policy",
             xlabel="Scheduling policy", ylabel="Mean response time (ticks)")
    save(axis.figure, "response.png")


def recommendations(data) -> str:
    # Lecture 7: compare the waiting-time winner with the response-time winner.
    lines = []
    for workload in WORKLOADS:
        means = data[data.workload == workload].groupby("policy")[["avg_wt", "avg_rt", "switches"]].mean()
        chosen = means.idxmin()["avg_wt"]
        other = means.idxmin()["avg_rt"]
        if other == chosen:
            other = means.drop(index=chosen).idxmin()["avg_rt"]
        a, b = means.loc[chosen], means.loc[other]
        lines.append(
            f"{workload}: Recommend {chosen} for minimum mean waiting time "
            f"({a.avg_wt:.2f} ticks vs {b.avg_wt:.2f} for {other}). "
            f"Mean response is {a.avg_rt:.2f} vs {b.avg_rt:.2f} ticks, "
            f"and mean switches are {a.switches:.1f} vs {b.switches:.1f}."
        )
    lines.append(
        f"Priority starvation example: the low-priority job waits {starvation_wait(10)} ticks "
        f"with 10 consecutive high-priority jobs and {starvation_wait(100)} with 100."
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    data = pd.read_csv(RESULTS / "bench.csv")
    data["policy"] = [
        f"RR {int(quantum)}" if algo == "rr" else algo.upper()
        for algo, quantum in zip(data.algo, data.quantum)
    ]
    (RESULTS / "plots").mkdir(parents=True, exist_ok=True)
    plot_waiting(data)
    plot_quantum(data)
    plot_response(data)
    summary = recommendations(data)
    (RESULTS / "recommendations.txt").write_text(summary, encoding="utf-8")
    print(summary, end="")


if __name__ == "__main__":
    main()
