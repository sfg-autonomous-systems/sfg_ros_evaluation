#!/usr/bin/env python3
import argparse

import numpy
import pandas


def get_latex(varname: str, dataframe: pandas.DataFrame, metric: str) -> str:
    data = " \\\\\n    ".join(
        f"{x} {y} {err}"
        for x, y, err in zip(
            dataframe["number_of_local_subscribers"],
            dataframe[f"{metric}_mean"],
            dataframe[f"{metric}_stdev"],
        )
    )
    return f"\\pgfplotstableread[row sep=crcr]{{\n    x y err \\\\\n    {data} \\\\\n}}\\{varname}\n"


def get_slope(dataframe: pandas.DataFrame, metric: str) -> float:
    return numpy.polyfit(
        dataframe["number_of_local_subscribers"],
        dataframe[f"{metric}_mean"],
        1,
    )[0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filepath", required=True, type=str)
    args = parser.parse_args()

    dataframe = pandas.read_csv(args.filepath)

    sfg_ros = dataframe[dataframe["mode"] == "sfg_ros"]
    ros2 = dataframe[dataframe["mode"] == "ros2"]

    sfg_cpu_slope = get_slope(sfg_ros, "cpu")
    ros_cpu_slope = get_slope(ros2, "cpu")

    print(f"ROS CPU utilization per subscriber: {ros_cpu_slope:.2f}%")
    print(f"SFG-ROS CPU utilization per subscriber: {sfg_cpu_slope:.2f}%")
    print(
        f"Percentage reduction in CPU utilization: {(1 - sfg_cpu_slope / ros_cpu_slope) * 100:.2f}%\n"
    )

    latex_exports = [
        ("dataSfgRosCpu", sfg_ros, "cpu"),
        ("dataSfgRosNet", sfg_ros, "network"),
        ("dataRosCpu", ros2, "cpu"),
        ("dataRosNet", ros2, "network"),
    ]

    for varname, data, metric in latex_exports:
        print(get_latex(varname, data, metric))


if __name__ == "__main__":
    main()
