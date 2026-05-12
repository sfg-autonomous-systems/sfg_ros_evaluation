import os
import socket
import time
from typing import Any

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


def launch_setup(
    context: LaunchContext, *args: Any, **kwargs: Any
) -> list[LaunchDescriptionEntity] | None:
    mode = context.perform_substitution(LaunchConfiguration("mode"))
    agent_names = context.perform_substitution(LaunchConfiguration("agent_names"))

    nodes: list[Node] = []
    composable_nodes: list[ComposableNode] = []

    if mode == "ros2":
        pass
    elif mode == "sfg_ros":
        agent_launch_description_entities = (
            sfg_utils.launch_utils.get_launch_description_entities(
                "sfg_agent", "agent.launch.py"
            )
        )

        agent_discoverer_node = ComposableNode(
            package="sfg_agent",
            plugin="sfg_agent::AgentDiscoverer",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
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

        nodes.extend(agent_launch_description_entities.nodes)
        composable_nodes.extend(agent_launch_description_entities.composable_nodes)
        composable_nodes.append(agent_discoverer_node)
    else:
        raise ValueError(f"Invalid mode: {mode}")

    for node_index in range(10):
        talker = ComposableNode(
            package="demo_nodes_cpp",
            plugin="demo_nodes_cpp::Talker",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
            name=f"talker_{node_index}",
            remappings=[("chatter", f"chatter_{node_index}")],
        )
        composable_nodes.append(talker)

    for node_index in range(10):
        listener = ComposableNode(
            package="demo_nodes_cpp",
            plugin="demo_nodes_cpp::Listener",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
            name=f"listener_{node_index}",
            remappings=[("chatter", f"chatter_{node_index}")],
        )
        composable_nodes.append(listener)

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    while True:
        try:
            print("Trying to connect to host...")
            s.connect((os.environ.get("ORCHESTRATOR"), 5656))
            print("Connected to host. Waiting for the starting gun...")
            s.recv(1)
            start_time = time.time()
            print("Starting gun received! Launching nodes!")
            break
        except socket.error:
            time.sleep(0.5)

    system_dynamics_and_discovery_node = ComposableNode(
        package="sfg_ros_evaluation",
        plugin=f"{package_name}::SystemDynamicsAndDiscovery",
        namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
        name="system_dynamics_and_discovery",
        parameters=[
            {
                "mode": mode,
                "agents_to_discover": agent_names.split(","),
                "start_time": start_time,
            }
        ],
    )
    composable_nodes.append(system_dynamics_and_discovery_node)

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
            DeclareLaunchArgument("agent_names"),
            *agent_launch_description_entities.launch_arguments,
            OpaqueFunction(function=launch_setup),
        ]
    )
