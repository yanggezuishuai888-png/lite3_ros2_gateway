#!/usr/bin/env bash
set -eo pipefail
role="${1:-}"
shift
with_command=0
dry=0
while (( $# )); do
  case "$1" in
    --camera)
      [[ "${2:-}" == stereo-ir ]] || { echo 'Only --camera stereo-ir is supported.' >&2; exit 2; }
      shift 2 ;;
    --with-command) with_command=1; shift ;;
    --dry-run) dry=1; shift ;;
    *) echo 'Options: [--camera stereo-ir] [--with-command] [--dry-run]' >&2; exit 2 ;;
  esac
done
# Allow inspecting the exact invocation on a PC without installing Foxy.
if (( dry )); then
  GATEWAY_CONFIG="$(cd "$(dirname "$0")/../src/lite3_sensor_gateway/config" && pwd)"
else
  source "$(dirname "$0")/environment.bash" "$role"
fi
profile="$GATEWAY_CONFIG/profiles/wireless-source-stereo-ir"
control="$GATEWAY_CONFIG/profiles/wireless-source"
case "$role" in
  dog)
    config="$profile/sender.yaml"
    commands="$control/command_receiver.yaml"
    if (( with_command )); then
      if (( ! dry )); then
        override=/run/systemd/system/transfer_ros2.service.d/92-lite3-board-imu-clock.conf
        if ! grep -Fxq 'Environment=LITE3_IMU_BOARD_CLOCK=1' "$override" 2>/dev/null ||
           ! systemctl is-active --quiet transfer_ros2.service; then
          echo 'Integrated mode requires the Lite3 corrected-IMU service. See docs/deployment.md.' >&2
          exit 1
        fi
      fi
      cmd=(ros2 launch lite3_sensor_gateway sender.launch.py "config:=$config"
           "command_config:=$commands" imu_topic:=/imu/data_corrected)
    else
      export CYCLONEDDS_URI="file://$GATEWAY_CONFIG/cyclonedds_sender.xml"
      cmd=(ros2 run lite3_sensor_gateway sender --ros-args --params-file "$config"
           -p imu_topic:=/imu/data_corrected)
    fi ;;
  pc)
    config="$profile/receiver.yaml"
    commands="$control/command_sender.yaml"
    if (( with_command )); then
      cmd=(ros2 launch lite3_sensor_gateway receiver_with_command.launch.py
           "receiver_config:=$config" "command_config:=$commands")
    else
      cmd=(ros2 run lite3_sensor_gateway receiver --ros-args --params-file "$config")
    fi ;;
  *) echo 'Expected pc or dog.' >&2; exit 2 ;;
esac
[[ -r "$config" && -r "$commands" ]] || { echo 'Missing profile.' >&2; exit 1; }
if (( with_command )); then
  echo 'WARNING: command channel enabled, /cmd_vel can move the robot.' >&2
fi
printf '%q ' "${cmd[@]}"
printf '\n'
if (( dry )); then exit 0; fi
if [[ "${LITE3_IMAGE_AUDIT:-0}" == 1 && -z "${LITE3_IMAGE_AUDIT_FILE:-}" ]]; then
  mkdir -p "$GATEWAY_ROOT/log/image-audit"
  audit_dir="$(mktemp -d "$GATEWAY_ROOT/log/image-audit/$role.XXXXXX")"
  export LITE3_IMAGE_AUDIT_FILE="$audit_dir/images.csv"
  echo "Image audit on shutdown: $LITE3_IMAGE_AUDIT_FILE"
fi
exec "${cmd[@]}"
