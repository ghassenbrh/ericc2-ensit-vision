cmake_minimum_required(VERSION 3.8)
project(ericc2_description)

find_package(ament_cmake REQUIRED)

install(DIRECTORY urdf meshes launch rviz config worlds
  DESTINATION share/${PROJECT_NAME}
)

install(PROGRAMS
  scripts/hand_teleop_node.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()
