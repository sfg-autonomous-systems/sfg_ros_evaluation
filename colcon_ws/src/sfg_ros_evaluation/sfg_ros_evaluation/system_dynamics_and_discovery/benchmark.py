#!/usr/bin/env python3
import argparse
import socket
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import pandas
from fabric import Connection


@dataclass
class BenchmarkConfig:
    orchestrator: str
    agent_names: list[str]
    agent_compose_filepath: str
    agent_user: str
    agent_password: str
    agent_results_filepath: str

    time_between_samples: float
    number_of_samples: int

    mode: str
    number_of_agents: int


def run_benchmark(config: BenchmarkConfig) -> pandas.DataFrame | None:
    print(config)
    results: list[pandas.DataFrame] = []

    while len(results) < config.number_of_samples:
        try:
            print("Deploying Docker containers across cluster...")
            with ThreadPoolExecutor(max_workers=config.number_of_agents) as executor:
                futures = [
                    executor.submit(start_agent, config, agent_name)
                    for agent_name in config.agent_names[: config.number_of_agents]
                ]
                for future in as_completed(futures):
                    future.result()

            sync_agents(config)
            print("Waiting for tests to complete and collecting data...")

            with ThreadPoolExecutor(max_workers=config.number_of_agents) as executor:
                futures = [
                    executor.submit(collect_data_and_stop, config, agent_name)
                    for agent_name in config.agent_names[: config.number_of_agents]
                ]

                result = pandas.concat(
                    [
                        future.result()
                        for future in as_completed(futures)
                        if future.result() is not None
                    ]
                )

                if len(result) == config.number_of_agents:
                    print(" [+] Successfully collected data from all agents!")
                    print(result)
                    results.append(result)
                else:
                    print("Some agents failed to provide data.")

        except Exception as exception:
            print(f"\nExecution failed: {exception}")

        time.sleep(config.time_between_samples)

    return pandas.concat(results) if len(results) > 0 else None


def start_agent(config: BenchmarkConfig, agent_name: str) -> None:
    """Connects to a single agent and launches its specific Docker container."""
    ros_domain_id = 0 if config.mode == "ros2" else None

    with Connection(
        host=agent_name,
        user=config.agent_user,
        connect_kwargs={"password": config.agent_password},
    ) as connection:
        print(f"[{agent_name}] Cleaning up old containers and files...")
        connection.run(
            f"rm -f {config.agent_results_filepath} && touch {config.agent_results_filepath}",
            hide=True,
        )
        connection.run(
            "docker container stop sfg_agent_devcontainer sfg_cross_domain_router || true",
            hide=True,
        )
        print(f"[{agent_name}] Starting agent devcontainer...")

        environment_variables = [
            f"-e ORCHESTRATOR={config.orchestrator}",
            "-e RESULTS_FILEPATH=/results.csv",
        ]

        if config.mode == "ros2":
            environment_variables.append(f"-e ROS_DOMAIN_ID={ros_domain_id}")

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
            f"ros2 launch sfg_ros_evaluation system_dynamics_and_discovery.launch.py mode:={config.mode} agents_to_discover:={','.join(agents_to_discover)}"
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
            print(f"[{agent_name}] Starting cross domain router...")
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

    print(f"Waiting for {config.number_of_agents} agents to connect...")
    clients: list[socket.socket] = []

    try:
        while len(clients) < config.number_of_agents:
            connection, address = server.accept()
            clients.append(connection)
            print(
                f"Agent connected from {address[0]}! ({len(clients)}/{config.number_of_agents})"
            )

        print("All agents ready. Firing starting gun in 3 seconds...")
        time.sleep(3)

        for client in clients:
            client.send(b"GO")
    except socket.timeout:
        print("[-] Timeout waiting for all agents to connect!")
        raise
    finally:
        for client in clients:
            client.close()

        server.close()


def collect_data_and_stop(
    config: BenchmarkConfig,
    agent_name: str,
) -> pandas.DataFrame | None:
    """Waits for the run to finish, grabs the data, and ensures containers are stopped."""

    with Connection(
        host=agent_name,
        user=config.agent_user,
        connect_kwargs={"password": config.agent_password},
    ) as connection:
        print(f"[{agent_name}] Waiting for results to be written...")

        while not connection.run(
            f"test -s {config.agent_results_filepath}", hide=True, warn=True
        ).ok:
            time.sleep(1.0)

        print(f"[{agent_name}] Results file detected. Stopping containers...")
        connection.run("docker stop sfg_agent_devcontainer || true", hide=True)

        if config.mode == "sfg_ros":
            connection.run(
                "docker container stop sfg_cross_domain_router || true", hide=True
            )

        with tempfile.NamedTemporaryFile() as file:
            try:
                connection.get(f"{config.agent_results_filepath}", file.name)
                result = pandas.read_csv(file.name)
                result["agent_name"] = agent_name
                print(f" [+] Success: Data retrieved from {agent_name}")
                return result
            except Exception as exception:
                print(f" [-] Failed to retrieve data from {agent_name}: {exception}")

    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orchestrator", type=str, required=True)
    parser.add_argument("--agent_names", nargs="+", required=True)
    parser.add_argument("--agent_compose_filepath", type=str, required=True)
    parser.add_argument("--agent_user", type=str, required=True)
    parser.add_argument("--agent_password", type=str, required=True)
    parser.add_argument("--agent_results_filepath", type=str, required=True)
    parser.add_argument("--time_between_samples", default=60.0, type=float)
    parser.add_argument("--number_of_samples", default=120, type=int)
    args = parser.parse_args()

    total_number_of_agents = len(args.agent_names)
    results: list[pandas.DataFrame] = []

    for mode in ["sfg_ros", "ros2"]:
        for number_of_agents in range(2, total_number_of_agents + 1):
            config = BenchmarkConfig(
                orchestrator=args.orchestrator,
                agent_names=args.agent_names,
                agent_compose_filepath=args.agent_compose_filepath,
                agent_user=args.agent_user,
                agent_password=args.agent_password,
                agent_results_filepath=args.agent_results_filepath,
                time_between_samples=args.time_between_samples,
                number_of_samples=args.number_of_samples,
                mode=mode,
                number_of_agents=number_of_agents,
            )

            result = run_benchmark(config)

            if result is not None:
                result["mode"] = config.mode
                result["number_of_agents"] = config.number_of_agents
                results.append(result)

    if len(results) > 0:
        csv_filename = f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_system_dynamics_and_discovery_results.csv"
        pandas.concat(results).to_csv(csv_filename, index=False)
        print(f"Results saved to {csv_filename}.")


if __name__ == "__main__":
    main()
