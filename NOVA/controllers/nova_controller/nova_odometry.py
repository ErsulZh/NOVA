"""Pose estimates that do not use the simulator's ground truth: encoders only, and encoders + IMU heading.

Both start from a known pose (the start or the charging station) and accumulate error; the Webots
supervisor pose is used only to measure that error (shown on the map), never inside these estimates.
Webots' InertialUnit has no drift or noise unless configured, so the IMU heading here is optimistic:
on a real robot the gyro drifts and the magnetometer is disturbed indoors.
"""
import math


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


class PoseEstimate:
    """Differential-drive dead reckoning. heading_source='encoders' or 'imu'."""
    def __init__(self, wheel_radius, track, heading_source='encoders'):
        self.r, self.track, self.source = wheel_radius, track, heading_source
        self.x = self.y = self.yaw = 0.
        self.distance = 0.
        self.last = None
        self.imu_offset = None

    def reset(self, x, y, yaw):
        self.x, self.y, self.yaw = x, y, yaw
        self.distance = 0.; self.last = None; self.imu_offset = None

    def update(self, encoders, imu_yaw=None):
        """encoders: (left_rad, right_rad); imu_yaw: absolute IMU yaw (rad) if the IMU is used."""
        if self.last is None:
            self.last = tuple(encoders)
            if imu_yaw is not None: self.imu_offset = wrap(self.yaw - imu_yaw)
            return
        dl = (encoders[0] - self.last[0]) * self.r; dr = (encoders[1] - self.last[1]) * self.r
        self.last = tuple(encoders)
        travel = (dl + dr) / 2
        if self.source == 'imu' and imu_yaw is not None:
            if self.imu_offset is None: self.imu_offset = wrap(self.yaw - imu_yaw)
            new_yaw = wrap(imu_yaw + self.imu_offset)
            mid = self.yaw + wrap(new_yaw - self.yaw) / 2
        else:
            rotation = (dr - dl) / self.track
            new_yaw = wrap(self.yaw + rotation); mid = self.yaw + rotation / 2
        self.x += travel * math.cos(mid); self.y += travel * math.sin(mid); self.yaw = new_yaw
        self.distance += abs(travel)

    def set_pose(self, x, y, yaw):
        """Accept a correction (e.g. from map matching) without losing the encoder / IMU references."""
        if self.imu_offset is not None: self.imu_offset = wrap(self.imu_offset + wrap(yaw - self.yaw))
        self.x, self.y, self.yaw = x, y, wrap(yaw)

    def error(self, x, y, yaw):
        """Position error (m) and heading error (rad) against a reference pose."""
        return math.hypot(self.x - x, self.y - y), abs(wrap(self.yaw - yaw))
