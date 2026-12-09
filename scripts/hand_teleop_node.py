#!/usr/bin/env python3
import json
import socket
import rclpy
from rclpy.node import Node
from builtin_interfaces.msg import Duration
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint


LIMITS = [
    (-2.3562, 2.3562),  # joint_1
    (-1.5708, 0.7505),  # joint_2
    (-1.5708, 0.7854),  # joint_3
    (-1.5708, 1.5708),  # joint_4
    (-3.1416, 3.1416),  # joint_5
]


class HandTeleopNode(Node):
    def __init__(self):
        super().__init__('ericc2_hand_teleop')
        self.pub = self.create_publisher(
            JointTrajectory, '/arm_controller/joint_trajectory', 10
        )
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('0.0.0.0', 5005))
        self.sock.setblocking(False)

        self.joint_names = ['joint_1', 'joint_2', 'joint_3', 'joint_4', 'joint_5']
        self.latest_positions = None
        self.timer = self.create_timer(0.05, self.control_loop)  # 20 Hz
        self.get_logger().info('Listening for Windows OpenCV hand angles on UDP :5005')

    def control_loop(self):
        while True:
            try:
                data, _ = self.sock.recvfrom(1024)
                payload = json.loads(data.decode('utf-8'))
                raw = payload.get('joints')
                if isinstance(raw, list) and len(raw) == 5:
                    self.latest_positions = [
                        max(lo, min(hi, float(val)))
                        for val, (lo, hi) in zip(raw, LIMITS)
                    ]
            except BlockingIOError:
                break
            except Exception as exc:
                self.get_logger().warn(f'Invalid packet: {exc}')
                break

        if self.latest_positions is None:
            return

        msg = JointTrajectory()
        msg.joint_names = self.joint_names
        pt = JointTrajectoryPoint()
        pt.positions = self.latest_positions
        pt.time_from_start = Duration(sec=0, nanosec=150_000_000)  # 150 ms smoothing
        msg.points.append(pt)
        self.pub.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = HandTeleopNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
