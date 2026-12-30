#!/usr/bin/env python3
"""Read-only stereo monitor for the PC side of a ROS 2 Jazzy Lite3 gateway."""
import argparse
from collections import OrderedDict
import csv
from datetime import datetime
import json
from math import ceil
from statistics import median
from functools import partial
from pathlib import Path
from queue import SimpleQueue
import threading
import time

NS = 1_000_000_000
TOPICS = tuple(f"/lite3/camera/infra{i}/image_rect_raw" for i in (1, 2))


STATUS = "/lite3/gateway/status"


class PeerClock:
    """Accept only fresh, qualified clock mappings from the paired gateway."""
    def __init__(self):
        self.mapping = None

    def update(self, msg, received, wall):
        for row in msg.status:
            if row.name != "/lite3/gateway":
                continue
            self.mapping = None
            v = {kv.key: kv.value for kv in row.values}
            try:
                age = wall - (msg.header.stamp.sec * NS + msg.header.stamp.nanosec)
                bound = int(v["peer_bound_ns"])
                offset = int(v["peer_offset_ns"])  # PC minus dog
                remaining = int(v["clock_holdover_ns"]) - int(v["probe_age_ns"]) - int(v["clock_status_age_ns"])
                if (v["source_time_valid"] == v["clock_mapping_valid"] == "true"
                        and v["camera_timestamp_policy"].split(" ")[0] == "source"
                        and abs(offset) <= bound <= 5_000_000 and 0 <= age < NS):
                    self.mapping = (received, wall, min(NS, remaining) - age, offset, bound)
            except (KeyError, ValueError):
                pass

    def estimate(self, received, wall, stamp):
        if self.mapping:
            then, old_wall, ttl, offset, bound = self.mapping
            elapsed = received - then
            latency = wall - stamp - offset
            if (0 <= elapsed < ttl and latency >= 0
                    and abs(wall - old_wall - elapsed) <= 5_000_000):
                return latency / 1e6, offset, bound
        return None, None, None


def gaps(times):
    values = [(t - s) / 1e6 for s, t in zip(times, times[1:])]
    ordered = sorted(values)
    return {"p95_ms": ordered[ceil(.95 * len(ordered)) - 1] if ordered else None,
            "max_ms": max(values, default=None),
            "over_100ms": sum(x > 100 for x in values)}


class Metrics:
    """Only keep timestamps for the full test and images for the last few callbacks."""
    def __init__(self):
        self.times = [{}, {}]
        self.frames = OrderedDict()
        self.latest = None
        self.pairs = []
        self.events = []
        self.delays = []
        self.duplicates = [0, 0]
        self.invalid = [0, 0]
        self.profiles = [set(), set()]

    def add(self, side, received, msg, wall=None, clock=None):
        delay = offset = bound = None
        stamp = msg.header.stamp.sec * NS + msg.header.stamp.nanosec
        self.profiles[side].add(f"{msg.width}x{msg.height} {msg.encoding}")
        if (stamp <= 0 or msg.encoding != "mono8" or not (0 < msg.width <= msg.step)
                or msg.height <= 0 or len(msg.data) != msg.step * msg.height):
            self.invalid[side] += 1
            status = "invalid"
        elif stamp in self.times[side]:
            self.duplicates[side] += 1
            status = "duplicate"
        else:
            status = "unique"
            self.times[side][stamp] = received
            other = self.times[1-side].get(stamp)
            if other is not None:
                self.pairs.append((max(received, other), stamp))
                if clock and wall is not None and received >= other:
                    delay, offset, bound = clock.estimate(received, wall, stamp)
                    if delay is not None:
                        self.delays.append((received, delay))
                first = self.frames.pop(stamp, None)
                if first is not None:
                    self.latest = (first, msg) if side else (msg, first)
            else:
                self.frames[stamp] = msg
                if len(self.frames) > 16:
                    self.frames.popitem(last=False)
        self.events.append((received, side, stamp, status, wall, delay, offset, bound))

    def snapshot(self):
        # Copy only metadata. Computing percentiles must not hold the callback lock.
        other = Metrics()
        other.times = [t.copy() for t in self.times]
        other.pairs = self.pairs.copy()
        other.delays = self.delays.copy()
        other.profiles = [p.copy() for p in self.profiles]
        other.duplicates = self.duplicates.copy()
        other.invalid = self.invalid.copy()
        return other

    def summary(self, start, end, mode):
        span = (end - start) / NS
        if span <= 0:
            raise ValueError("观测窗口无效")
        completed = sorted(t for t, _ in self.pairs)
        stamps = sorted(s for _, s in self.pairs)
        n = len(completed)
        source_hz = (n-1)*NS/(stamps[-1]-stamps[0]) if n > 1 else None
        summary = dict(mode=mode, seconds=span, start_ns=start, end_ns=end,
                       topics=TOPICS, paired=n, pair_hz=n/span,
                       paired_source_hz=source_hz, source_gap=gaps(stamps),
                       pair_arrival_gap=gaps(completed),
                       last_pair_age_ms=(end-completed[-1])/1e6 if n else None)
        delays = sorted(d for _, d in self.delays)
        summary["source_to_pair"] = dict(
            valid_pairs=len(delays), unavailable_pairs=n-len(delays),
            median_ms=median(delays) if delays else None,
            p95_ms=delays[ceil(.95 * len(delays))-1] if delays else None,
            latest_valid=bool(n and self.delays and completed[-1] == self.delays[-1][0]
                              and end-completed[-1] < NS))
        for side, label in enumerate(("left", "right")):
            times = self.times[side]
            summary[label] = dict(unique=len(times), hz=len(times)/span,
                                  unpaired=len(times)-n, duplicates=self.duplicates[side],
                                  invalid=self.invalid[side], profiles=sorted(self.profiles[side]),
                                  arrival_gap=gaps(sorted(times.values())))
        return summary


def bag_report(path):
    import rosbag2_py as bag
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import Image
    from diagnostic_msgs.msg import DiagnosticArray
    clock = PeerClock()
    reader = bag.SequentialReader()
    reader.open(bag.StorageOptions(uri=str(path), storage_id="mcap"), bag.ConverterOptions("", ""))
    stats = Metrics()
    try:
        topics = {t.name:t.type for t in reader.get_all_topics_and_types()}
        if not all(topics.get(t) == "sensor_msgs/msg/Image" for t in TOPICS):
            raise ValueError("录包缺少左右红外 Image 话题")
        meta = reader.get_metadata()
        start = meta.starting_time
        if hasattr(start, "nanoseconds"):
            start = start.nanoseconds
        else:
            import yaml
            meta_yaml = yaml.safe_load((path / "metadata.yaml").read_text())["rosbag2_bagfile_information"]
            start = meta_yaml["starting_time"]["nanoseconds_since_epoch"]
        end = start + meta.duration.nanoseconds
        selected = list(TOPICS)
        if topics.get(STATUS) == "diagnostic_msgs/msg/DiagnosticArray":
            selected.append(STATUS)
        reader.set_filter(bag.StorageFilter(topics=selected))
        while reader.has_next():
            topic, data, recorded = reader.read_next()
            if topic == STATUS:
                clock.update(deserialize_message(data, DiagnosticArray), recorded, recorded)
            else:
                stats.add(TOPICS.index(topic), recorded, deserialize_message(data, Image), recorded, clock)
    finally:
        reader.close()
    return stats, stats.summary(start, end, "MCAP")


def sample_live(args, view):
    import rclpy
    from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
    from sensor_msgs.msg import Image
    from diagnostic_msgs.msg import DiagnosticArray
    clock = PeerClock()
    from rclpy.signals import SignalHandlerOptions
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node("lite3_stereo_monitor", enable_rosout=False)
    qos = QoSProfile(depth=4, reliability=ReliabilityPolicy.BEST_EFFORT,
                     durability=DurabilityPolicy.VOLATILE)
    stats = Metrics()
    lock = threading.Lock()
    start = end = None
    count = [0, 0]
    errors = SimpleQueue()
    quit_event = threading.Event()

    def collect(side, msg):
        nonlocal start, end, stats
        now = time.monotonic_ns()
        wall = time.time_ns()
        with lock:
            if end is not None and now >= end:
                return
            count[side] += 1
            stats.add(side, now, msg, wall, clock)
            if start is None and stats.pairs:
                # Do not count the warmup pair, including its first half.
                stats = Metrics()
                start = now
                end = start + args.seconds * NS

    def status(msg):
        clock.update(msg, time.monotonic_ns(), time.time_ns())

    node.create_subscription(DiagnosticArray, STATUS, status, qos)
    for side, topic in enumerate(TOPICS):
        node.create_subscription(Image, topic, partial(collect, side), qos)

    def worker():
        try:
            while not quit_event.is_set():
                rclpy.spin_once(node, timeout_sec=.05)
        except Exception as error:
            errors.put(error)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    deadline = time.monotonic() + args.wait
    last_print = 0
    last_metrics = 0
    report = None
    print("等待首对同时间戳 mono8 图像，预热首对不计入统计。", flush=True)
    try:
        while True:
            if not errors.empty():
                raise errors.get()
            snapshot = None
            with lock:
                now = time.monotonic_ns()
                if start is not None and now >= end:
                    break
                if start is None and time.monotonic() >= deadline:
                    raise RuntimeError(f"未收到有效双目对，左右回调 {count}。请检查话题、QoS、编码和源时间戳。")
                if start is not None and now > start and now-last_metrics >= 200_000_000:
                    snapshot = stats.snapshot()
                    last_metrics = now
                latest = stats.latest
                tail = stats.pairs[-151:]
            if snapshot is not None:
                report = snapshot.summary(start, now, "ROS")
            if report and now-last_print >= NS:
                print(f"{report['seconds']:6.1f} s  左 {report['left']['hz']:.2f} Hz  "
                      f"右 {report['right']['hz']:.2f} Hz  配对 {report['pair_hz']:.2f} 对/s  "
                      f"累计 {report['paired']} 对", flush=True)
                last_print = now
            if view:
                view(report, latest, tail, now, args.seconds)
            time.sleep(max(.001, .033 - (time.monotonic_ns()-now)/NS) if view else .08)
    finally:
        quit_event.set()
        thread.join()
        node.destroy_node()
        rclpy.shutdown()
    return stats, stats.summary(start, end, "ROS")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bag", type=Path, help="按整包记录时间离线统计，省略时订阅 PC 实时话题")
    p.add_argument("--seconds", type=int, default=60, help="现场测量秒数，默认 60")
    p.add_argument("--wait", type=int, default=20, help="首对等待上限，默认 20 秒")
    p.add_argument("--headless", action="store_true", help="只输出统计，无窗口、不保存画面")
    p.add_argument("--out", type=Path, help="新的报告目录")
    args = p.parse_args()
    if args.seconds <= 0 or args.wait <= 0:
        p.error("测试时长和等待上限都应为正数")
    out = args.out or Path.home()/"stereo-reports"/datetime.now().strftime("%Y%m%d-%H%M%S")
    if out.exists():
        p.error("报告目录已存在，请指定新目录")
    view = None
    if not args.headless:
        from panel import render, show
        if not args.bag:
            import os
            if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
                p.error("无图形桌面，请使用 --headless")
            view = show
    try:
        stats, result = bag_report(args.bag) if args.bag else sample_live(args, view)
    except (ValueError, RuntimeError, OSError) as error:
        p.exit(1, f"测量失败，{error}\n")
    out.mkdir(parents=True, exist_ok=False)
    (out/"summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n")
    with (out/"events.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["pc_time_ns", "side_0_left_1_right", "source_ns", "status",
                         "pc_wall_ns", "source_to_pair_ms", "peer_offset_ns", "peer_bound_ns"])
        writer.writerows(stats.events)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"报告目录 {out}")
    if not args.headless:
        image = render(result, stats.latest, stats.pairs, result["end_ns"], None)
        image.save(out/"panel.png")
        if view:
            import cv2
            import numpy as np
            print("测量结束，按任意键关闭报告窗口。")
            cv2.imshow("Lite3 | Stereo Monitor", cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR))
            cv2.waitKey(0)
            cv2.destroyAllWindows()
    if not result["paired"]:
        raise SystemExit("没有配对成功的图像，不能确认双目频率。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("已中断，未生成完整报告。")
