# SFG-ROS Evaluation

## System Dynamics & Discovery

### RPi Agent Setup

Follow below steps to configure the RPis for evaluating system dynamics and discovery:

1. Install `network-manager` on the RPis.
2. Copy `config/50-cloud-init.yaml` to `/etc/netplan/50-cloud-init.yaml` and ensure the permissions are `-rw------- 1 root root 774 May  8 17:28 /etc/netplan/50-cloud-init.yaml`.
3. Check the new netplan config by running `sudo netplan try` and accept it if it succeeds.

```
export PASSWORD=...
export INDEX=...
```

```
# Build images.
sshpass -p "${PASSWORD}" ssh ubuntu@rpi-bc-node-${INDEX} "cd ~/sfg_test/.devcontainer_user && docker compose -f compose.user.yaml build"

# Make scripts executable.
sshpass -p "${PASSWORD}" ssh ubuntu@rpi-bc-node-${INDEX} 'cd ~/sfg_test && chmod +x .devcontainer/scripts/*'

# Build software stack.
sshpass -p "${PASSWORD}" ssh ubuntu@rpi-bc-node-${INDEX} 'cd ~/sfg_test && .devcontainer/scripts/initialize_command LOCAL_WORKSPACE_DIRECTORY=${PWD} CONTAINER_WORKSPACE_DIRECTORY=/workspace && cd .devcontainer_user && docker compose -f compose.user.yaml run --rm sfg_agent_devcontainer bash -c "source /opt/ros/humble/setup.bash && cd /workspace/sfg_test/colcon_ws && sudo rm -rf build install log && colcon build --packages-up-to sfg_ros_evaluation"'
```

### Run Benchmark

```
export USERNAME=...
export PASSWORD=...
```

```
ros2 run sfg_ros_evaluation system_dynamics_and_discovery_benchmark \
    --orchestrator $(hostname) \
    --agent_names rpi-bc-node-1 rpi-bc-node-2 ... \
    --agent_compose_filepath "/home/${USERNAME}/sfg_ros_evaluation/.devcontainer_user/compose.user.yaml" \
    --agent_username ${USERNAME} \
    --agent_password ${PASSWORD} \
    --agent_results_filepath "/tmp/results.csv"
```
