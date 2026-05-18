#!/usr/bin/env python3
import argparse
import socket
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import pandas
from fabric import Connection


@dataclass
class BenchmarkConfig:
    orchestrator: str
    orchestrator_results_filepath: str
    agent_names: list[str]
    agent_compose_filepath: str
    agent_username: str
    agent_password: str
    agent_results_filepath: str

    time_between_samples: float
    number_of_samples: int
    starting_sample: int

    mode: str
    number_of_agents: int


def run_benchmark(config: BenchmarkConfig) -> None:
    print("\nRunning benchmark with configuration:")

    for attribute, value in config.__dict__.items():
        print(f"  - {attribute}: {value}")

    current_sample = config.starting_sample

    try:
        connections = {
            agent_name: Connection(
                host=agent_name,
                user=config.agent_username,
                connect_kwargs={"password": config.agent_password},
            )
            for agent_name in config.agent_names[: config.number_of_agents]
        }

        while current_sample < config.number_of_samples:
            print(f"\nSample {current_sample + 1}/{config.number_of_samples}")

            try:
                start_agents(config, connections)
                sync_agents(config)
                result = collect_data_from_agents(config, connections)

                if len(result) == config.number_of_agents:
                    print("  [+] Successfully collected data from all agents!")
                    result["mode"] = config.mode
                    result["number_of_agents"] = config.number_of_agents
                    result["sample_index"] = current_sample
                    result.to_csv(
                        config.orchestrator_results_filepath,
                        mode="a",
                        header=not Path(config.orchestrator_results_filepath).exists(),
                        index=False,
                    )
                    current_sample += 1
                else:
                    print("  Some agents failed to provide data. Trying again...")
            except Exception as exception:
                print(f"  Execution failed: {exception}")
            finally:
                stop_agents(config, connections)

            time.sleep(config.time_between_samples)
    finally:
        for connection in connections.values():
            connection.close()


def start_agents(
    config: BenchmarkConfig,
    connections: dict[str, Connection],
) -> None:
    """Connects to all agents and launches their specific Docker containers."""
    print("  Deploying Docker containers across cluster...")

    with ThreadPoolExecutor(max_workers=config.number_of_agents) as executor:
        futures = [
            executor.submit(
                start_agent,
                config,
                agent_name,
                connection=connections[agent_name],
            )
            for agent_name in config.agent_names[: config.number_of_agents]
        ]
        for future in as_completed(futures):
            future.result()


def start_agent(
    config: BenchmarkConfig,
    agent_name: str,
    connection: Connection,
) -> None:
    """Connects to a single agent and launches its specific Docker container."""
    print(f"  [{agent_name}] Cleaning up old containers and files...")
    connection.sudo(
        "nmcli device disconnect eth0 || true",
        password=config.agent_password,
        hide=True,
    )
    connection.run(
        f"rm -f {config.agent_results_filepath} && touch {config.agent_results_filepath}",
        hide=True,
    )
    connection.run(
        f"COMPOSE_IGNORE_ORPHANS=True docker compose -f {config.agent_compose_filepath} down",
        hide=True,
    )
    connection.run(
        "docker container stop sfg_agent_devcontainer sfg_cross_domain_router || true",
        hide=True,
    )
    connection.run(
        "docker rm -f sfg_agent_devcontainer sfg_cross_domain_router || true",
        hide=True,
    )
    connection.sudo(
        "rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_* || true",
        password=config.agent_password,
        hide=True,
    )
    print(f"  [{agent_name}] Starting agent devcontainer...")

    environment_variables = [
        f"-e ORCHESTRATOR={config.orchestrator}",
        " -e RESULTS_FILEPATH=/results.csv",
    ]

    if config.mode == "ros2":
        environment_variables.append("-e ROS_DOMAIN_ID=0")

    agents_to_discover = [
        agent
        for agent in config.agent_names[: config.number_of_agents]
        if agent != agent_name
    ]

    container_cmd = (
        " ${REPOSITORY_DIRECTORY}/.devcontainer/scripts/post_start_command && "
        " source /opt/ros/${ROS_DISTRO}/setup.bash && "
        " cd ${REPOSITORY_DIRECTORY}/colcon_ws && "
        " source install/setup.bash && "
        f"exec ros2 launch sfg_ros_evaluation system_dynamics_and_discovery.launch.py mode:={config.mode} agents_to_discover:={','.join(agents_to_discover)}"
    )

    agent_cmd = (
        " COMPOSE_IGNORE_ORPHANS=True "
        f"docker compose -f {config.agent_compose_filepath} run -d --rm --name sfg_agent_devcontainer -v {config.agent_results_filepath}:/results.csv "
        f"{' '.join(environment_variables)} "
        " sfg_agent_devcontainer "
        f"bash -c '{container_cmd}'"
    )
    connection.run(agent_cmd, hide=True)

    if config.mode == "sfg_ros":
        print(f"  [{agent_name}] Starting cross domain router...")
        router_cmd = (
            f"COMPOSE_IGNORE_ORPHANS=True docker compose -f {config.agent_compose_filepath} run "
            "-d "
            " --rm "
            f"--name sfg_cross_domain_router "
            "cross_domain_router"
        )
        connection.run(router_cmd, hide=True)


def sync_agents(config: BenchmarkConfig) -> None:
    """Runs a TCP server on the laptop waiting for all ROS nodes to connect."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", 5656))
    server.listen(config.number_of_agents)
    server.settimeout(60)

    print(f"  Waiting for {config.number_of_agents} agents to connect...")
    clients: list[socket.socket] = []

    try:
        while len(clients) < config.number_of_agents:
            connection, address = server.accept()
            clients.append(connection)
            print(
                f"  Agent connected from {address[0]}! ({len(clients)}/{config.number_of_agents})"
            )

        delay = 1
        print(f"  All agents ready. Firing starting gun in {delay} seconds...")
        time.sleep(delay)

        for client in clients:
            client.send(b"GO")
    except socket.timeout:
        print("  [-] Timeout waiting for all agents to connect!")
        raise
    finally:
        for client in clients:
            client.close()

        server.close()


def collect_data_from_agents(
    config: BenchmarkConfig,
    connections: dict[str, Connection],
) -> pandas.DataFrame:
    """Connects to all agents and retrieves their results files once they are ready."""
    with ThreadPoolExecutor(max_workers=config.number_of_agents) as executor:
        futures = [
            executor.submit(
                collect_data_from_agent,
                config,
                agent_name,
                connections[agent_name],
            )
            for agent_name in config.agent_names[: config.number_of_agents]
        ]

        return pandas.concat(
            [
                future.result()
                for future in as_completed(futures)
                if future.result() is not None
            ]
        )


def collect_data_from_agent(
    config: BenchmarkConfig,
    agent_name: str,
    connection: Connection,
) -> pandas.DataFrame | None:
    """Connects to a single agent, waits for its results file to be ready, and retrieves it."""
    print(f"  [{agent_name}] Waiting for results to be written...")

    while not connection.run(
        f"test -s {config.agent_results_filepath}", hide=True, warn=True
    ).ok:
        time.sleep(1.0)

    print(f"  [{agent_name}] Results file detected.")

    with tempfile.NamedTemporaryFile() as file:
        try:
            connection.get(f"{config.agent_results_filepath}", file.name)
            result = pandas.read_csv(file.name)
            result["agent_name"] = agent_name
            print(f"  [+] Success: Data retrieved from {agent_name}")
            return result
        except Exception as exception:
            print(f"  [-] Failed to retrieve data from {agent_name}: {exception}")

    return None


def stop_agents(config: BenchmarkConfig, connections: dict[str, Connection]) -> None:
    """Connects to all agents and stops their specific Docker containers."""
    with ThreadPoolExecutor(max_workers=config.number_of_agents) as executor:
        futures = [
            executor.submit(stop_agent, config, agent_name, connections[agent_name])
            for agent_name in config.agent_names[: config.number_of_agents]
        ]

        for future in as_completed(futures):
            future.result()


def stop_agent(
    config: BenchmarkConfig,
    agent_name: str,
    connection: Connection,
) -> None:
    """Connects to a single agent and stops its specific Docker container."""
    print(f"  [{agent_name}] Stopping agent...")
    connection.run(
        f"COMPOSE_IGNORE_ORPHANS=True docker compose -f {config.agent_compose_filepath} down",
        hide=True,
    )
    connection.run(
        "docker container stop sfg_agent_devcontainer sfg_cross_domain_router || true",
        hide=True,
    )
    connection.run(
        "docker rm -f sfg_agent_devcontainer sfg_cross_domain_router || true",
        hide=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orchestrator", type=str, required=True)
    parser.add_argument("--orchestrator_results_filepath", type=str, default="")
    parser.add_argument("--agent_names", nargs="+", required=True)
    parser.add_argument("--agent_compose_filepath", type=str, required=True)
    parser.add_argument("--agent_username", type=str, required=True)
    parser.add_argument("--agent_password", type=str, required=True)
    parser.add_argument("--agent_results_filepath", type=str, required=True)
    parser.add_argument("--time_between_samples", default=10.0, type=float)
    parser.add_argument("--number_of_samples", default=120, type=int)
    args = parser.parse_args()

    if not args.orchestrator_results_filepath:
        args.orchestrator_results_filepath = f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_system_dynamics_and_discovery_results.csv"

    total_number_of_agents = len(args.agent_names)
    results: pandas.DataFrame = (
        pandas.read_csv(args.orchestrator_results_filepath)
        if Path(args.orchestrator_results_filepath).exists()
        else pandas.DataFrame()
    )

    for number_of_agents in range(2, total_number_of_agents + 1):
        for mode in ["sfg_ros", "ros2"]:
            if (
                not results.empty
                and "mode" in results.columns
                and "number_of_agents" in results.columns
            ):
                mask = (results["mode"] == mode) & (
                    results["number_of_agents"] == number_of_agents
                )
                starting_sample = results[mask]["sample_index"].nunique()
            else:
                starting_sample = 0

            if starting_sample >= args.number_of_samples:
                print(
                    f"Skipping mode '{mode}' with {number_of_agents} agents (already collected {starting_sample} samples)."
                )
                continue

            config = BenchmarkConfig(
                orchestrator=args.orchestrator,
                orchestrator_results_filepath=args.orchestrator_results_filepath,
                agent_names=args.agent_names,
                agent_compose_filepath=args.agent_compose_filepath,
                agent_username=args.agent_username,
                agent_password=args.agent_password,
                agent_results_filepath=args.agent_results_filepath,
                time_between_samples=args.time_between_samples,
                number_of_samples=args.number_of_samples,
                mode=mode,
                number_of_agents=number_of_agents,
                starting_sample=starting_sample,
            )

            run_benchmark(config)


if __name__ == "__main__":
    main()
