#!/usr/bin/env python3
import argparse
import os
import signal
import statistics
import subprocess
import time
from dataclasses import dataclass

import pandas
import psutil


@dataclass
class BenchmarkResult:
    cpu_utilization_mean: float
    cpu_utilization_stdev: float
    network_bandwidth_mean: float
    network_bandwidth_stdev: float


@dataclass
class BenchmarkConfig:
    interface: str
    ip: str
    ros_domain_id: int

    warmup: float
    sample_interval: float
    number_of_samples: int

    mode: str
    number_of_local_subscribers: int


def get_bytes_received_from(interface: str, ip: str) -> float:
    try:
        output = subprocess.check_output(
            ["sudo", "iptables", "-xnvL", "INPUT"], text=True
        )

        for line in output.split("\n"):
            if interface in line and ip in line:
                parts = line.split()

                if len(parts) >= 2:
                    return float(parts[1])
    except subprocess.CalledProcessError:
        pass

    return 0.0


def run_benchmark(config: BenchmarkConfig):
    print(config)

    cmd = [
        "ros2",
        "launch",
        "sfg_ros_evaluation",
        "bandwidth_and_resource_optimization.launch.py",
        f"mode:={config.mode}",
        f"number_of_local_subscribers:={config.number_of_local_subscribers}",
        f"ros_domain_id:={config.ros_domain_id}",
    ]

    popen = subprocess.Popen(cmd, preexec_fn=os.setsid)

    try:
        try:
            process = psutil.Process(popen.pid)
        except psutil.NoSuchProcess:
            print("Process failed to start.")
            return BenchmarkResult(0.0, 0.0, 0.0, 0.0)

        print(f"Waiting {config.warmup} seconds for warm-up (DDS discovery, etc.)...")
        time.sleep(config.warmup)

        tracked_procs: dict[int, psutil.Process] = {process.pid: process}
        tracked_procs[process.pid].cpu_percent()

        cpu_records: list[float] = []
        net_records: list[float] = []

        last_bytes_recv = get_bytes_received_from(config.interface, config.ip)
        last_time = time.perf_counter()

        while len(cpu_records) < config.number_of_samples:
            time.sleep(config.sample_interval)

            # 1. Calculate CPU.
            total_cpu = 0.0

            for child in process.children(recursive=True):
                if child.pid not in tracked_procs:
                    tracked_procs[child.pid] = child
                    child.cpu_percent()

            # Tally CPU for all known processes, removing any that died.
            for pid in list(tracked_procs.keys()):
                try:
                    total_cpu += tracked_procs[pid].cpu_percent()
                except psutil.NoSuchProcess:
                    del tracked_procs[pid]

            # 2. Calculate network (Mbps).
            current_bytes_recv = get_bytes_received_from(config.interface, config.ip)
            current_time = time.perf_counter()
            delta_time = current_time - last_time
            last_time = current_time
            delta_bytes_recv = current_bytes_recv - last_bytes_recv
            last_bytes_recv = current_bytes_recv
            # Convert bytes/sec to Megabits/sec.
            mbps = (delta_bytes_recv * 8) / 1_000_000 / delta_time

            if total_cpu <= 0.0 or mbps < 0.0:
                continue

            cpu_records.append(total_cpu)
            net_records.append(mbps)

            print(f"Sample: CPU: {total_cpu:.2f}% | Net: {mbps:.2f} Mbps")
    except KeyboardInterrupt:
        raise
    finally:
        print("Terminating ROS 2 launch.")

        try:
            os.killpg(os.getpgid(popen.pid), signal.SIGTERM)
            popen.wait()
        except ProcessLookupError:
            pass

    if len(cpu_records) < 2 or len(net_records) < 2:
        print("Failed to record sufficient metrics.")
        return BenchmarkResult(0.0, 0.0, 0.0, 0.0)

    return BenchmarkResult(
        cpu_utilization_mean=statistics.mean(cpu_records),
        cpu_utilization_stdev=statistics.stdev(cpu_records),
        network_bandwidth_mean=statistics.mean(net_records),
        network_bandwidth_stdev=statistics.stdev(net_records),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interface", required=True, type=str)
    parser.add_argument("--ip", required=True, type=str)
    parser.add_argument("--ros_domain_id", required=True, type=int)
    parser.add_argument("--warmup", default=20.0, type=float)
    parser.add_argument("--sample_interval", default=1.0, type=float)
    parser.add_argument("--number_of_samples", default=120, type=int)
    args = parser.parse_args()

    results: list[dict] = []
    skip_first_sleep = True

    try:
        subprocess.call(
            [
                "sudo",
                "iptables",
                "-I",
                "INPUT",
                "1",
                "-i",
                args.interface,
                "-s",
                args.ip,
                "-j",
                "ACCEPT",
            ]
        )

        if not skip_first_sleep:
            time.sleep(60)
            skip_first_sleep = False

        for mode in ["sfg_ros", "ros2"]:
            for number_of_local_subscribers in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
                config = BenchmarkConfig(
                    interface=args.interface,
                    ip=args.ip,
                    ros_domain_id=args.ros_domain_id,
                    warmup=args.warmup,
                    sample_interval=args.sample_interval,
                    number_of_samples=args.number_of_samples,
                    mode=mode,
                    number_of_local_subscribers=number_of_local_subscribers,
                )
                result = run_benchmark(config)
                results.append(
                    {
                        "mode": config.mode,
                        "number_of_local_subscribers": config.number_of_local_subscribers,
                        "cpu_mean": result.cpu_utilization_mean,
                        "cpu_stdev": result.cpu_utilization_stdev,
                        "network_mean": result.network_bandwidth_mean,
                        "network_stdev": result.network_bandwidth_stdev,
                    }
                )
    except KeyboardInterrupt:
        print("Terminating benchmark.")
    finally:
        subprocess.call(
            [
                "sudo",
                "iptables",
                "-D",
                "INPUT",
                "-i",
                args.interface,
                "-s",
                args.ip,
                "-j",
                "ACCEPT",
            ]
        )

    if len(results) > 0:
        csv_filename = f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_bandwidth_and_resource_optimization_results.csv"
        pandas.DataFrame(results).to_csv(csv_filename, index=False)
        print(f"Results saved to {csv_filename}.")


if __name__ == "__main__":
    main()
