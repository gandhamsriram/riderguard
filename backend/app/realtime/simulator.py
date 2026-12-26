"""
RIDERGUARD Live Telemetry Simulator (Phase 4)
Generates timestamped simulated IMU + Speed + GPS telemetry packets across
7 riding scenarios. Clearly labels every packet `is_simulated=True` and
`gps_source="simulated"` so it is never mistaken for physical sensor data.
"""
import math
from datetime import datetime, timezone
from typing import Dict, Any, List
import numpy as np

SCENARIOS: List[Dict[str, str]] = [
    {"id": "normal_riding", "label": "Normal Riding", "desc": "Steady cruising with slight natural road vibration."},
    {"id": "safe_commuting", "label": "Safe Commuting", "desc": "Mixed cruise, gentle acceleration, smooth braking, and mild turns."},
    {"id": "aggressive_riding", "label": "Aggressive Riding", "desc": "Repeated harsh acceleration, high speed, and hard braking."},
    {"id": "sudden_braking", "label": "Sudden Braking", "desc": "Normal ride interrupted by repeated emergency braking pulses."},
    {"id": "abrupt_turning", "label": "Abrupt Turning", "desc": "Sharp swerving and high yaw/roll angular rates."},
    {"id": "pothole_impact", "label": "Pothole Impact", "desc": "Brief vertical road-impact jolts with steady continued speed."},
    {"id": "suspected_crash", "label": "Suspected Crash", "desc": "High-G collision signature followed by abrupt stop & stillness."},
]

VALID_SCENARIO_IDS = {s["id"] for s in SCENARIOS}


class LiveTelemetrySimulator:
    """Stateful per-client telemetry packet generator (10 Hz default)."""

    def __init__(self, scenario: str = "safe_commuting", seed: int = 42, hz: float = 10.0):
        self.scenario = scenario if scenario in VALID_SCENARIO_IDS else "safe_commuting"
        self.hz = hz
        self.dt = 1.0 / hz
        self.rng = np.random.RandomState(seed)
        self.step_count = 0
        self.speed = 38.0
        self.lat = 12.9716
        self.lon = 77.5946
        self.heading_rad = math.radians(45.0)
        self.crashed = False

    def set_scenario(self, scenario: str) -> None:
        if scenario in VALID_SCENARIO_IDS:
            self.scenario = scenario
            self.step_count = 0
            self.crashed = False
            if self.speed < 10.0:
                self.speed = 38.0

    def next_packet(self) -> Dict[str, Any]:
        i = self.step_count
        self.step_count += 1
        t_mod = i % 160  # repeating cycle (~16 s at 10 Hz)

        ax = self.rng.normal(0.0, 0.022)
        ay = self.rng.normal(0.0, 0.022)
        az = self.rng.normal(1.0, 0.022)
        gx = self.rng.normal(0.0, 2.0)
        gy = self.rng.normal(0.0, 2.0)
        gz = self.rng.normal(0.0, 2.5)

        sc = self.scenario

        if sc == "normal_riding":
            self.speed = float(np.clip(self.speed + self.rng.normal(0.0, 0.08), 38.0, 48.0))

        elif sc == "safe_commuting":
            if 30 <= t_mod < 55:
                ax += self.rng.normal(0.20, 0.03)
                gy += self.rng.normal(4.0, 1.5)
                self.speed = min(56.0, self.speed + 0.35)
            elif 70 <= t_mod < 95:
                ay += self.rng.normal(0.22, 0.03)
                gz += self.rng.normal(24.0, 4.0)
                self.speed = float(np.clip(self.speed + self.rng.normal(0, 0.05), 28.0, 48.0))
            elif 110 <= t_mod < 135:
                ax += self.rng.normal(-0.26, 0.03)
                gy += self.rng.normal(-5.0, 1.5)
                self.speed = max(24.0, self.speed - 0.45)
            else:
                self.speed = float(np.clip(self.speed + self.rng.normal(0.0, 0.08), 34.0, 46.0))

        elif sc == "aggressive_riding":
            if t_mod < 45:
                ax += self.rng.normal(0.85, 0.1)
                self.speed = min(105.0, self.speed + 1.1)
            elif 50 <= t_mod < 75:
                ax += self.rng.normal(-1.1, 0.1)
                gy += self.rng.normal(-22.0, 4.0)
                self.speed = max(25.0, self.speed - 1.8)
            elif 90 <= t_mod < 115:
                ay += self.rng.normal(1.1, 0.12)
                gz += self.rng.normal(165.0, 22.0)
                gx += self.rng.normal(48.0, 10.0)
            else:
                self.speed = float(np.clip(self.speed + self.rng.normal(0.0, 0.2), 68.0, 96.0))

        elif sc == "sudden_braking":
            if 55 <= t_mod < 72:
                ax += self.rng.normal(-1.15, 0.1)
                gy += self.rng.normal(-26.0, 5.0)
                self.speed = max(4.0, self.speed - 2.2)
            elif t_mod < 55:
                self.speed = float(np.clip(self.speed + 0.25, 42.0, 62.0))
            else:
                self.speed = float(np.clip(self.speed + 0.4, 10.0, 50.0))

        elif sc == "abrupt_turning":
            if 45 <= t_mod < 72:
                direction = 1.0 if (i // 160) % 2 == 0 else -1.0
                ay += direction * self.rng.normal(1.25, 0.15)
                gz += direction * self.rng.normal(215.0, 25.0)
                gx += direction * self.rng.normal(68.0, 12.0)
            self.speed = float(np.clip(self.speed + self.rng.normal(0.0, 0.12), 34.0, 54.0))

        elif sc == "pothole_impact":
            if 55 <= t_mod <= 58:
                az += self.rng.normal(4.8, 0.4)
                ax += self.rng.normal(0.0, 0.4)
                ay += self.rng.normal(0.0, 0.4)
                gx += self.rng.normal(0.0, 35.0)
                gy += self.rng.normal(0.0, 38.0)
            self.speed = float(np.clip(self.speed + self.rng.normal(0.0, 0.1), 36.0, 50.0))

        elif sc == "suspected_crash":
            if i >= 55 and i < 60:
                self.crashed = True
                ax = float(self.rng.normal(5.4, 0.35))
                ay = float(self.rng.normal(4.6, 0.35))
                az = float(self.rng.normal(6.8, 0.45))
                gx = float(self.rng.normal(220.0, 22.0))
                gy = float(self.rng.normal(185.0, 22.0))
                gz = float(self.rng.normal(255.0, 25.0))
                self.speed = max(0.0, self.speed * 0.25)
            elif i >= 60:
                # Post-impact stillness
                ax = float(self.rng.normal(0.0, 0.01))
                ay = float(self.rng.normal(0.0, 0.01))
                az = float(self.rng.normal(1.0, 0.01))
                gx = float(self.rng.normal(0.0, 0.8))
                gy = float(self.rng.normal(0.0, 0.8))
                gz = float(self.rng.normal(0.0, 0.8))
                self.speed = 0.0
            else:
                self.speed = float(np.clip(self.speed + 0.18, 42.0, 62.0))

        # Advance simulated GPS position according to speed
        if self.speed > 0.1:
            dist_deg = (self.speed / 3600.0) * self.dt * 0.009
            self.heading_rad += math.radians(gz * self.dt * 0.08)
            self.lat += dist_deg * math.cos(self.heading_rad)
            self.lon += dist_deg * math.sin(self.heading_rad)

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "accel_x": round(float(ax), 4),
            "accel_y": round(float(ay), 4),
            "accel_z": round(float(az), 4),
            "gyro_x": round(float(gx), 2),
            "gyro_y": round(float(gy), 2),
            "gyro_z": round(float(gz), 2),
            "speed": round(float(max(0.0, self.speed)), 1),
            "gps_lat": round(float(self.lat), 6),
            "gps_lon": round(float(self.lon), 6),
            "gps_source": "simulated",
            "is_simulated": True,
        }
