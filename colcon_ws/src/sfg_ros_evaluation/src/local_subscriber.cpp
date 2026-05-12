
#include "sfg_ros_evaluation/local_subscriber.hpp"

namespace sfg_ros_evaluation
{
    LocalSubscriber::LocalSubscriber(const rclcpp::NodeOptions &options) : Node("local_subscriber", options)
    {
        // Declare and retrieve ROS parameters.
        auto transport = declare_parameter("transport", "ffmpeg");

        // Set up interfaces.
        m_image_subscriber = image_transport::create_subscription(
            this,
            "in",
            [this](const sensor_msgs::msg::Image::ConstSharedPtr &)
            {
                // Do nothing with the received message, as we only care about the latency and bandwidth of receiving it.
            },
            transport,
            rmw_qos_profile_sensor_data);

        RCLCPP_INFO(get_logger(), "Started local subscriber.");
    }
}