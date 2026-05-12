import os
from typing import Any

import sfg_utils.launch_utils
from launch import LaunchContext, LaunchDescription, LaunchDescriptionEntity
from launch.actions import DeclareLaunchArgument, OpaqueFunction, SetEnvironmentVariable
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode
from launch_ros.substitutions import FindPackageShare
from rospkg import get_package_name
from sfg_utils.fqn import (
    Component,
    Resource,
    RosFqnBuilder,
    RosFqnSegment,
    Scope,
    Stream,
)

package_name = get_package_name(__file__)
local_namespace = RosFqnBuilder().scope(Scope.Local).agent()
global_namespace = RosFqnBuilder().scope(Scope.Global).agent()


def launch_setup(
    context: LaunchContext, *args: Any, **kwargs: Any
) -> list[LaunchDescriptionEntity] | None:
    mode = context.perform_substitution(LaunchConfiguration("mode"))
    number_of_local_subscribers = int(
        context.perform_substitution(LaunchConfiguration("number_of_local_subscribers"))
    )
    ros_domain_id = int(
        context.perform_substitution(LaunchConfiguration("ros_domain_id"))
    )

    composable_nodes = []
    nodes: list[Node] = []
    topic_fqn_builder = (
        RosFqnBuilder()
        .scope(Scope.Global)
        .agent("sfg-go2-01")
        .component(Component.Camera, "head")
        .stream(Stream.Color)
        .resource(Resource.ImageCompressed)
    )
    transport = "ffmpeg"

    if mode == "sfg_ros":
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
        agent_decoder_node = ComposableNode(
            package="sfg_agent",
            plugin="sfg_agent::AgentDecoder",
            namespace=local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent),
            name="agent_decoder",
            parameters=[
                PathJoinSubstitution(
                    [
                        FindPackageShare(package_name),
                        "config",
                        "agent_decoder.yaml",
                    ]
                ),
                {
                    "container_name": f"{local_namespace.build(RosFqnSegment.Scope, RosFqnSegment.Agent)}/bringup_container",
                },
            ],
        )

        composable_nodes.extend(
            [
                *agent_launch_description_entities.composable_nodes,
                agent_discoverer_node,
                agent_decoder_node,
            ]
        )
        nodes.extend(agent_launch_description_entities.nodes)
        topic_fqn_builder = topic_fqn_builder.scope(Scope.Local).resource(
            Resource.ImageRaw
        )
        transport = "raw"

    for number_of_local_subscribers in range(number_of_local_subscribers):
        nodes.append(
            Node(
                package=package_name,
                executable="local_subscriber",
                namespace=local_namespace.build(
                    RosFqnSegment.Scope, RosFqnSegment.Agent
                ),
                name=f"local_subscriber_{number_of_local_subscribers}",
                parameters=[
                    PathJoinSubstitution(
                        [
                            FindPackageShare(package_name),
                            "config",
                            "local_subscriber.yaml",
                        ]
                    ),
                    {
                        "transport": transport,
                    },
                ],
                remappings=[
                    (
                        "in" if transport == "raw" else f"in/{transport}",
                        topic_fqn_builder.build(),
                    )
                ],
            )
        )

    return [
        SetEnvironmentVariable(
            "ROS_DOMAIN_ID",
            str(ros_domain_id)
            if mode != "sfg_ros"
            else os.environ.get("ROS_DOMAIN_ID", "0"),
        ),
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
                default_value="sfg_ros",
            ),
            DeclareLaunchArgument(
                "number_of_local_subscribers",
                default_value="1",
            ),
            DeclareLaunchArgument(
                "ros_domain_id",
                default_value="0",
            ),
            *agent_launch_description_entities.launch_arguments,
            OpaqueFunction(function=launch_setup),
        ]
    )
