#pragma once

#include <rclcpp/rclcpp.hpp>

#include "sfg_agent_msgs/msg/discovery_event.hpp"
#include "sfg_agent_msgs/srv/get_discovered_agents.hpp"

namespace sfg_ros_evaluation
{
    class SystemDynamicsAndDiscovery : public rclcpp::Node
    {
    public:
        SystemDynamicsAndDiscovery(const rclcpp::NodeOptions &options);
        ~SystemDynamicsAndDiscovery();

    private:
        void listen_to_graph_events();
        void agent_discovery_event_callback(const sfg_agent_msgs::msg::DiscoveryEvent::ConstSharedPtr msg);
        void get_discovered_agents_callback(rclcpp::Client<sfg_agent_msgs::srv::GetDiscoveredAgents>::SharedFuture future);
        void on_all_agents_discovered();

        // ROS parameters
        std::string m_mode;
        std::set<std::string> m_agents_to_discover;
        double m_start_time;
        std::uint64_t m_start_bytes_received;

        std::set<std::string> m_discovered_agents;
        std::thread m_thread;
        std::atomic<bool> m_done = false;
        rclcpp::Subscription<sfg_agent_msgs::msg::DiscoveryEvent>::SharedPtr m_agent_discovery_event_subscriber;
        rclcpp::Client<sfg_agent_msgs::srv::GetDiscoveredAgents>::SharedPtr m_get_discovered_agents_client;
    };
}