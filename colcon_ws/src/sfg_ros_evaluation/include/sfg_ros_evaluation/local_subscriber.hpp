#pragma once

#include <image_transport/image_transport.hpp>
#include <rclcpp/rclcpp.hpp>

namespace sfg_ros_evaluation
{
    class LocalSubscriber : public rclcpp::Node
    {
    public:
        LocalSubscriber(const rclcpp::NodeOptions &options);

    private:
        image_transport::Subscriber m_image_subscriber;
    };
}