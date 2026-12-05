cmake_minimum_required(VERSION 3.16)
set(EXTRA_COMPONENT_DIRS "${CMAKE_CURRENT_LIST_DIR}/../esp-claw/application/edge_agent/managed_components/espressif__mdns")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(home_node)
