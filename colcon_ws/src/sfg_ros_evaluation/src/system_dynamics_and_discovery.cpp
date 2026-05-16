#include "sfg_ros_evaluation/system_dynamics_and_discovery.hpp"

#include <arpa/inet.h>
#include <fstream>
#include <netdb.h>
#include <sstream>

#include "sfg_utils/agent_utils.hpp"
#include "sfg_utils/fqn/ros_fqn_builder.hpp"

namespace sfg_ros_evaluation
{
    SystemDynamicsAndDiscovery::SystemDynamicsAndDiscovery(const rclcpp::NodeOptions &options)
        : Node("system_dynamics_and_discovery", options)
    {
        // Declare and retrieve ROS parameters.
        m_mode = declare_parameter("mode", "ros2");
        auto agents_to_discover = declare_parameter("agents_to_discover", std::vector<std::string>());
        m_agents_to_discover = std::set(agents_to_discover.begin(), agents_to_discover.end());
        m_start_time = declare_parameter("start_time", 0.0);
        m_start_bytes_received = declare_parameter("start_bytes_received", 0);

        // Set up interfaces.
        using namespace sfg_utils::fqn;

        if (m_mode == "ros2")
        {
            m_thread = std::thread(&SystemDynamicsAndDiscovery::listen_to_graph_events, this);
        }
        else if (m_mode == "sfg_ros")
        {
            m_agent_discovery_event_subscriber = create_subscription<sfg_agent_msgs::msg::DiscoveryEvent>(
                RosFqnBuilder().scope(Scope::Local).agent().resource(Resource::Custom, "agent_discovery_event").build(),
                10,
                std::bind(&SystemDynamicsAndDiscovery::agent_discovery_event_callback, this, std::placeholders::_1));
            m_get_discovered_agents_client = create_client<sfg_agent_msgs::srv::GetDiscoveredAgents>(RosFqnBuilder().scope(Scope::Local).agent().resource(Resource::Custom, "get_discovered_agents").build());
            auto request = std::make_shared<sfg_agent_msgs::srv::GetDiscoveredAgents::Request>();
            m_get_discovered_agents_client->async_send_request(request, std::bind(&SystemDynamicsAndDiscovery::get_discovered_agents_callback, this, std::placeholders::_1));
        }
        else
        {
            throw std::runtime_error("Invalid mode '" + m_mode + "'. Valid modes are 'ros2' and 'sfg_ros'.");
        }
        RCLCPP_INFO(get_logger(), "Started system dynamics and discovery.");
    }

    SystemDynamicsAndDiscovery::~SystemDynamicsAndDiscovery()
    {
        m_done = true;
        // Manually trigger a graph change to unblock the graph listener thread if it's currently waiting.
        get_node_graph_interface()->notify_graph_change();

        if (m_thread.joinable())
        {
            m_thread.join();
        }
    }

    void SystemDynamicsAndDiscovery::agent_discovery_event_callback(const sfg_agent_msgs::msg::DiscoveryEvent::ConstSharedPtr msg)
    {
        if (m_agents_to_discover.find(msg->metadata.agent_name) == m_agents_to_discover.end())
        {
            return;
        }

        switch (msg->event_type)
        {
            case sfg_agent_msgs::msg::DiscoveryEvent::DISCOVERED:
            {
                m_discovered_agents.insert(msg->metadata.agent_name);
                break;
            }
            case sfg_agent_msgs::msg::DiscoveryEvent::LOST:
            {
                m_discovered_agents.erase(msg->metadata.agent_name);
                break;
            }
        }

        if (m_discovered_agents.size() == m_agents_to_discover.size())
        {
            on_all_agents_discovered();
        }
    }

    void SystemDynamicsAndDiscovery::get_discovered_agents_callback(rclcpp::Client<sfg_agent_msgs::srv::GetDiscoveredAgents>::SharedFuture future)
    {
        if (!future.valid())
        {
            RCLCPP_ERROR(get_logger(), "Failed to get discovered agents: Future is invalid.");
            return;
        }

        std::shared_ptr<sfg_agent_msgs::srv::GetDiscoveredAgents::Response> response;

        try
        {
            response = future.get();
        }
        catch (const std::exception &exception)
        {
            RCLCPP_ERROR(get_logger(), "Failed to get discovered agents: %s", exception.what());
            return;
        }

        for (const auto &metadata : response->metadata)
        {
            m_discovered_agents.insert(metadata.agent_name);
        }

        if (m_discovered_agents.size() == m_agents_to_discover.size())
        {
            on_all_agents_discovered();
        }
    }

    void SystemDynamicsAndDiscovery::listen_to_graph_events()
    {
        while (rclcpp::ok() && !m_done)
        {
            auto event = get_graph_event();
            wait_for_graph_change(event, std::chrono::seconds(1));

            if (!rclcpp::ok() || m_done)
            {
                break;
            }

            m_discovered_agents.clear();

            for (const auto &[topic_name, _] : get_node_graph_interface()->get_topic_names_and_types())
            {
                for (const auto &agent_name : m_agents_to_discover)
                {
                    if (topic_name.find(sfg_utils::agent_utils::sanitize_agent_name(agent_name)) != std::string::npos)
                    {
                        m_discovered_agents.insert(agent_name);
                    }
                }
            }

            if (m_discovered_agents.size() == m_agents_to_discover.size())
            {
                on_all_agents_discovered();
            }
        }
    }

    void SystemDynamicsAndDiscovery::on_all_agents_discovered()
    {
        if (m_done)
        {
            return;
        }

        RCLCPP_INFO(get_logger(), "All agents discovered!");
        auto elapsed_time = rclcpp::Clock(RCL_SYSTEM_TIME).now().seconds() - m_start_time;
        std::uint64_t bytes_received = 0;

        for (const auto &agent : m_discovered_agents)
        {
            auto *host = gethostbyname(agent.c_str());

            if (!host)
            {
                RCLCPP_ERROR(get_logger(), "Failed to resolve hostname for agent '%s'.", agent.c_str());
                return;
            }

            std::string ip = inet_ntoa(*((struct in_addr *)host->h_addr_list[0]));
            auto cmd = "sudo iptables -w -xnvL SFG_ROS_BENCHMARK | grep ' " + ip + " ' | awk '{print $2}'";
            auto *pipe = popen(cmd.c_str(), "r");

            if (!pipe)
            {
                RCLCPP_ERROR(get_logger(), "Failed to run iptables command for agent '%s'.", agent.c_str());
                return;
            }

            char buffer[256];

            while (fgets(buffer, sizeof(buffer), pipe) != nullptr)
            {
                std::istringstream iss(buffer);
                std::uint64_t bytes;

                if (iss >> bytes)
                {
                    bytes_received += bytes;
                }
                else
                {
                    RCLCPP_ERROR(get_logger(), "Failed to parse iptables output for agent '%s'. Output was: %s", agent.c_str(), buffer);
                }
            }
            pclose(pipe);
        }

        std::ofstream output_file(std::getenv("RESULTS_FILEPATH"));

        if (output_file.is_open())
        {
            output_file << "elapsed_time,bytes_received" << std::endl;
            output_file << elapsed_time << "," << bytes_received - m_start_bytes_received << std::endl;
            output_file.close();
        }

        m_agent_discovery_event_subscriber.reset();
        m_get_discovered_agents_client.reset();
        m_done = true;
    }
}