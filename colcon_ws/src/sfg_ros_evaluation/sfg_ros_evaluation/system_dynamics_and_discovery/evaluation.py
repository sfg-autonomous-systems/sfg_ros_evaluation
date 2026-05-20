#!/usr/bin/env python3
import argparse

import matplotlib.patches as mpatches
import numpy
import pandas
import seaborn
from matplotlib import pyplot
from scipy.stats import gaussian_kde


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filepath", required=True, type=str)
    args = parser.parse_args()

    dataframe = pandas.read_csv(args.filepath)

    # Convert bytes to Megabytes.
    dataframe["mb_received"] = dataframe["bytes_received"] / (1024 * 1024)
    dataframe["log10_mb_received"] = numpy.log10(dataframe["mb_received"] + 1e-3)

    time_colors = {"sfg_ros": "#FF0000", "ros2": "#0000CC"}
    data_colors = {"sfg_ros": "#FF0000", "ros2": "#0000CC"}

    seaborn.set_theme(style="whitegrid")
    fig, ax1 = pyplot.subplots(figsize=(12, 6))

    # --- SECONDARY Y-AXIS: Megabytes Received ---
    ax2 = ax1.twinx()

    seaborn.violinplot(
        data=dataframe,
        x="number_of_agents",
        y="log10_mb_received",
        hue="mode",
        split=True,
        density_norm="width",
        inner=None,
        linewidth=0,
        width=0.8,
        palette=time_colors,
        alpha=0.2,
        ax=ax2,
    )

    ax2.set_ylabel("Network Traffic [MB]")

    for collection in ax2.collections:
        collection.set_hatch("....")
        face_color = collection.get_facecolor()
        collection.set_edgecolor(face_color)

    # --- PRIMARY Y-AXIS: Discovery Time ---
    seaborn.violinplot(
        data=dataframe,
        x="number_of_agents",
        y="elapsed_time",
        hue="mode",
        split=True,
        density_norm="width",
        inner=None,
        linewidth=0,
        width=0.8,
        palette=data_colors,
        alpha=0.5,
        ax=ax1,
    )

    ax1.set_xlabel("Number of Agents")
    ax1.set_ylabel("Discovery Time [s]")
    ax1.grid(
        visible=True,
        axis="x",  # Target the x-axis specifically
        color="gray",
        alpha=0.4,  # Keep them faint so they don't overpower the violins
    )

    # --- UNIFIED LEGEND ---

    # 1. Extract the handles from both axes.
    legend_elements = [
        mpatches.Patch(facecolor="#FF0000", alpha=0.5, label="SFG-ROS (Time)"),
        mpatches.Patch(
            facecolor="#FF0000",
            alpha=0.2,
            hatch="....",
            edgecolor="#FF0000",
            linewidth=0,
            label="SFG-ROS (Net)",
        ),
        mpatches.Patch(facecolor="#0000CC", alpha=0.5, label="ROS 2 (Time)"),
        mpatches.Patch(
            facecolor="#0000CC",
            alpha=0.2,
            hatch="....",
            edgecolor="#0000CC",
            linewidth=0,
            label="ROS 2 (Net)",
        ),
    ]

    ax1.legend(
        handles=legend_elements,
        loc="center left",
    )

    if ax2.get_legend() is not None:
        ax2.get_legend().remove()

    # --- MANUAL Y-TICK ALIGNMENT ---
    ax1.set_yticks([0, 10, 20, 30, 40])
    ax1.set_ylim(0, 45)

    ax2.set_yticks([-3, -2, -1, 0, 1])
    ax2.set_ylim(-3, 1.5)

    ax2.set_yticklabels(["0.001", "0.01", "0.1", "1", "10"])
    ax2.set_ylabel("Network Traffic [MB] (Log Scale)")

    filename = "system_dynamics_and_discovery__plot.png"
    pyplot.savefig(filename, dpi=300, bbox_inches="tight")
    print(f"Plot saved to {filename}")

    def export_kde(col, y_min, y_max, filename):
        y_eval = numpy.linspace(y_min, y_max, 500)
        data_dict = {"y": y_eval}
        number_of_agents = sorted(dataframe["number_of_agents"].unique())

        for agent_count in number_of_agents:
            for mode in ["sfg_ros", "ros2"]:
                subset = dataframe[
                    (dataframe["number_of_agents"] == agent_count)
                    & (dataframe["mode"] == mode)
                ][col].dropna()
                if len(subset) > 1:
                    kde = gaussian_kde(subset)
                    density = kde(y_eval)
                    # Normalize density to mimic seaborn's density_norm="width"
                    if density.max() > 0:
                        density /= density.max()
                else:
                    density = numpy.zeros_like(y_eval)
                data_dict[f"a{agent_count}_{mode}"] = density

        pandas.DataFrame(data_dict).to_csv(filename, sep="\t", index=False)
        print(f"Exported KDE data to {filename}")

    export_kde(
        "elapsed_time",
        -5,
        50,
        "system_dynamics_and_discovery__discovery_time_kde.tsv",
    )
    export_kde(
        "log10_mb_received",
        -3.5,
        2.0,
        "system_dynamics_and_discovery__network_traffic_kde.tsv",
    )


if __name__ == "__main__":
    main()
