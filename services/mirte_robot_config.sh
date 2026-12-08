#!/bin/bash
# Source this to find the robot config (the yaml that ROS uses), in
# ROBOT_CONFIG. Like mirte_ros.sh picks the launch file, MIRTE_TYPE picks the
# config:
#   mirte_master_config.yaml   see minimal_master.launch.py
#   mirte_user_config.yaml     see minimal.launch.py
# From the packages built on the robot (mirte_ws) if they are there, otherwise
# from the prebuilt ones. Also sets BRINGUP_PREFIX and TMX_PREFIX: where those
# packages are installed.

source "$(dirname "${BASH_SOURCE[0]}")/mirte_ros_type.sh"
if [[ $MIRTE_TYPE == "mirte-master" || $MIRTE_TYPE == "mirte_master" ]]; then
	ROBOT_CONFIG_NAME=mirte_master_config.yaml
else
	ROBOT_CONFIG_NAME=mirte_user_config.yaml
fi

MIRTE_WS_INSTALL=/home/mirte/mirte_ws/install
ROS_PREFIX=/opt/ros/humble
TMX_PREFIX=$ROS_PREFIX
[ -d $MIRTE_WS_INSTALL/mirte_telemetrix_cpp ] && TMX_PREFIX=$MIRTE_WS_INSTALL/mirte_telemetrix_cpp
BRINGUP_PREFIX=$ROS_PREFIX
[ -d $MIRTE_WS_INSTALL/mirte_bringup ] && BRINGUP_PREFIX=$MIRTE_WS_INSTALL/mirte_bringup

ROBOT_CONFIG=$BRINGUP_PREFIX/share/mirte_bringup/config/telemetrix/$ROBOT_CONFIG_NAME
