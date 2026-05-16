import os
import socket
import subprocess
import time

import sfg_utils.launch_utils
from launch import LaunchContext, LaunchDescription, LaunchDescriptionEntity
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode
from launch_ros.substitutions import FindPackageShare
from rospkg import get_package_name
from sfg_utils.fqn import (
    RosFqnBuilder,
    RosFqnSegment,
    Scope,
)

package_name = get_package_name(__file__)
local_namespace = RosFqnBuilder().scope(Scope.Local).agent()
global_namespace = RosFqnBuilder().scope(Scope.Global).agent()


def set_up_iptables_rules(agents_to_discover: list[str]) -> None:
    # Create a custom chain if it doesn't exist, flush it if it does.
    subprocess.call(
        "sudo iptables -w -N SFG_ROS_BENCHMARK || sudo iptables -w -F SFG_ROS_BENCHMARK",
        shell=True,
    )

    # Ensure our custom chain is evaluated by the INPUT chain.
    subprocess.call(
        "sudo iptables -w -C INPUT -j SFG_ROS_BENCHMARK || sudo iptables -w -I INPUT -j SFG_ROS_BENCHMARK",
        shell=True,
    )

    for agent_name in agents_to_discover:
        try:
            ip = socket.gethostbyname(agent_name)
            subprocess.call(
                [
                    "sudo",
                    "iptables",
                    "-w",
                    "-A",
                    "SFG_ROS_BENCHMARK",
                    "-s",
                    ip,
                    "-j",
                    "ACCEPT",
                ]
            )
        except socket.gaierror:
            print(f"Could not resolve IP for agent {agent_name}.")


def wait_for_starting_gun() -> float:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        while True:
            try:
                print("Trying to connect to host...")
                sock.connect((os.environ.get("ORCHESTRATOR"), 5656))
                print("Connected to host. Waiting for the starting gun...")
                sock.recv(1)
                start_time = time.time()
                print("Starting gun received! Launching nodes!")
                return start_time
            except socket.error:
                time.sleep(0.5)


def get_bytes_received(agents_to_discover: list[str]) -> int:
    try:
        total_bytes = 0

        for agent_name in agents_to_discover:
            ip = socket.gethostbyname(agent_name)
            cmd = (
                "sudo iptables -w -xnvL SFG_ROS_BENCHMARK | grep ' "
                + ip
                + " ' | awk '{print $2}'"
            )

            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                check=True,
            )

            if result.stdout.strip():
                total_bytes += int(result.stdout.strip())

        return total_bytes
    except subprocess.CalledProcessError:
        pass

    return 0


def populate_nodes(
    mode: str, agents_to_discover: list[str]
) -> tuple[list[Node], list[ComposableNode]]:
    nodes: list[Node] = []
    composable_nodes: list[ComposableNode] = []

    for index in range(10):
        composable_nodes.append(
            ComposableNode(
                package="demo_nodes_cpp",
                plugin="demo_nodes_cpp::Talker",
                namespace=local_namespace.build(
                    RosFqnSegment.Scope, RosFqnSegment.Agent
                ),
                name=f"talker_{index}",
                remappings=[("chatter", f"chatter_{index}")],
            )
        )

    for index in range(10):
        composable_nodes.append(
            ComposableNode(
                package="demo_nodes_cpp",
                plugin="demo_nodes_cpp::Listener",
                namespace=local_namespace.build(
                    RosFqnSegment.Scope, RosFqnSegment.Agent
                ),
                name=f"listener_{index}",
                remappings=[("chatter", f"chatter_{index}")],
            )
        )

    if mode == "sfg_ros":
        agent_launch_description_entities = (
            sfg_utils.launch_utils.get_launch_description_entities(
                "sfg_agent", "agent.launch.py"
            )
        )

        nodes.extend(agent_launch_description_entities.nodes)
        composable_nodes.extend(agent_launch_description_entities.composable_nodes)
        composable_nodes.append(
            ComposableNode(
                package="sfg_agent",
                plugin="sfg_agent::AgentDiscoverer",
                namespace=local_namespace.build(
                    RosFqnSegment.Scope, RosFqnSegment.Agent
                ),
                name="agent_discoverer",
                parameters=[
                    PathJoinSubstitution(
                        [
                            FindPackageShare(package_name),
                            "config",
                            "agent_discoverer.yaml",
                        ]
                    ),
                ],
            )
        )

    composable_nodes.append(
        ComposableNode(
            package="sfg_ros_evaluation",
            plugin=f"{package_name}::SystemDynamicsAndDiscovery",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
            name="system_dynamics_and_discovery",
            parameters=[
                {
                    "mode": mode,
                    "agents_to_discover": agents_to_discover,
                    "start_time": wait_for_starting_gun(),
                    "start_bytes_received": get_bytes_received(agents_to_discover),
                }
            ],
        )
    )

    return nodes, composable_nodes


def launch_setup(context: LaunchContext) -> list[LaunchDescriptionEntity] | None:
    mode = context.perform_substitution(LaunchConfiguration("mode"))
    agents_to_discover = context.perform_substitution(
        LaunchConfiguration("agents_to_discover")
    ).split(",")
    set_up_iptables_rules(agents_to_discover)
    nodes, composable_nodes = populate_nodes(mode, agents_to_discover)

    return [
        *nodes,
        ComposableNodeContainer(
            package="rclcpp_components",
            executable="component_container_mt",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
            name="bringup_container",
            composable_node_descriptions=composable_nodes,
            output="screen",
        ),
    ]


def generate_launch_description() -> LaunchDescription:
    agent_launch_description_entities = (
        sfg_utils.launch_utils.get_launch_description_entities(
            "sfg_agent", "agent.launch.py"
        )
    )

    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "mode",
                choices=["sfg_ros", "ros2"],
            ),
            DeclareLaunchArgument("agents_to_discover"),
            *agent_launch_description_entities.launch_arguments,
            OpaqueFunction(function=launch_setup),
        ]
    )
