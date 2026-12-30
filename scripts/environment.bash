# Source with 'pc' or 'dog'. Use this checkout's isolated colcon installation.
stereo_environment() {
  local role="$1" distro prefix
  case "$role" in
    dog) distro=foxy ;;
    pc) distro=jazzy ;;
    *) echo 'Expected pc or dog' >&2; return 2 ;;
  esac
  if [[ -n "${ROS_DISTRO:-}" && "$ROS_DISTRO" != "$distro" ]]; then
    echo "Open a clean $distro terminal for $role." >&2
    return 1
  fi
  GATEWAY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 1
  prefix="$GATEWAY_ROOT/install/lite3_sensor_gateway"
  if [[ ! -r "$GATEWAY_ROOT/install/local_setup.bash" || ! -d "$prefix" ]]; then
    echo "Build lite3_sensor_gateway in $GATEWAY_ROOT first." >&2
    return 1
  fi
  source "/opt/ros/$distro/setup.bash" || return 1
  source "$GATEWAY_ROOT/install/local_setup.bash" || return 1
  export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
  unset ROS_LOCALHOST_ONLY ROS_DISCOVERY_SERVER CYCLONEDDS_URI ROS_AUTOMATIC_DISCOVERY_RANGE
  GATEWAY_CONFIG="$prefix/share/lite3_sensor_gateway/config"
  if [[ "$role" == pc ]]; then
    export ROS_DOMAIN_ID=74 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
    export CYCLONEDDS_URI="file://$GATEWAY_CONFIG/cyclonedds_pc_localhost.xml"
  else
    export ROS_DOMAIN_ID=0
  fi
  if [[ "$(ros2 pkg prefix lite3_sensor_gateway)" != "$prefix" ]]; then
    echo 'Wrong overlay. Open a clean terminal.' >&2
    return 1
  fi
}
stereo_environment "$@"
