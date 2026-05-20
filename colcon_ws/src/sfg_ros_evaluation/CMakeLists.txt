cmake_minimum_required(VERSION 3.8)
project(sfg_ros_evaluation)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# ########################################################################################################
# Find dependencies.                                                                                     #
# ########################################################################################################
find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(image_transport REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_components REQUIRED)
find_package(sfg_agent_msgs REQUIRED)
find_package(sfg_utils REQUIRED)

# ########################################################################################################
# Add nodes and libraries.                                                                               #
# ########################################################################################################
sfg_utils__add_component("local_subscriber" "${PROJECT_NAME}::LocalSubscriber"
  SOURCES
  "src/local_subscriber_component.cpp"
  "src/local_subscriber.cpp"
  AMENT_DEPENDENCIES
  image_transport
  rclcpp
  rclcpp_components
  sfg_utils
)

sfg_utils__add_component("system_dynamics_and_discovery" "${PROJECT_NAME}::SystemDynamicsAndDiscovery"
  SOURCES
  "src/system_dynamics_and_discovery_component.cpp"
  "src/system_dynamics_and_discovery.cpp"
  AMENT_DEPENDENCIES
  rclcpp
  rclcpp_components
  sfg_agent_msgs
  sfg_utils
)

ament_python_install_package(${PROJECT_NAME})
install(PROGRAMS
  "sfg_ros_evaluation/bandwidth_and_resource_optimization/benchmark.py"
  DESTINATION "lib/${PROJECT_NAME}"
  RENAME "bandwidth_and_resource_optimization_benchmark"
)
install(PROGRAMS
  "sfg_ros_evaluation/bandwidth_and_resource_optimization/evaluation.py"
  DESTINATION "lib/${PROJECT_NAME}"
  RENAME "bandwidth_and_resource_optimization_evaluation"
)
install(PROGRAMS
  "sfg_ros_evaluation/system_dynamics_and_discovery/benchmark.py"
  DESTINATION "lib/${PROJECT_NAME}"
  RENAME "system_dynamics_and_discovery_benchmark"
)
install(PROGRAMS
  "sfg_ros_evaluation/system_dynamics_and_discovery/evaluation.py"
  DESTINATION "lib/${PROJECT_NAME}"
  RENAME "system_dynamics_and_discovery_evaluation"
)

# ########################################################################################################
# Add other files/directories.                                                                           #
# ########################################################################################################
install(DIRECTORY
  "config"
  "launch"
  DESTINATION "share/${PROJECT_NAME}/"
)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)

  # The following line skips the linter which checks for copyrights.
  # Comment the line when a copyright and license is added to all source files.
  set(ament_cmake_copyright_FOUND TRUE)

  # The following line skips cpplint (only works in a git repo).
  # Comment the line when this package is in a git repo and when
  # a copyright and license is added to all source files.
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()