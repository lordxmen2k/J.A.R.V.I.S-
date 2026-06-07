#!/usr/bin/env python
"""
JARVIS Basketball Simulation — Working Version
============================================================
PyBullet 3D basketball with autonomous player + voice command support.
Muted speech — prints only, no TTS blocking physics.

COMMANDS:
  practice, free throw, layup, auto, shoot, manual, score,
  shot chart, status, reset ball, face hoop, quit
============================================================
"""

import pybullet as p
import pybullet_data
import time
import math
import random
import json
import sys
from pathlib import Path

# ── Speech: print only, no TTS ───────────────────────────────────────────────
def speak(text):
    print(f"[JARVIS] {text}", flush=True)

# ── Court positions ──────────────────────────────────────────────────────────
COURT_SPOTS = [
    (4.5,  0.0,  "free throw line",     "easy"),
    (2.5,  0.0,  "close range",         "easy"),
    (1.2,  0.5,  "layup",               "easy"),
    (5.5,  0.0,  "mid range",           "medium"),
    (5.5,  2.0,  "mid range wing",      "medium"),
    (5.5, -2.0,  "mid range wing",      "medium"),
    (6.5,  3.35, "corner three",        "hard"),
    (6.5, -3.35, "corner three",        "hard"),
    (4.5,  3.0,  "three point wing",    "hard"),
    (4.5, -3.0,  "three point wing",    "hard"),
    (3.0,  0.0,  "deep two",            "hard"),
    (0.5,  0.0,  "half court",          "legendary"),
]

SHOOT_CALLOUTS = ["Shooting!", "Three pointer!", "Going up!", "Pull up jumper!",
                  "From downtown!", "Let it fly!", "Money ball!"]
SCORE_CALLOUTS = ["Swish!", "Buckets!", "And it's good!", "Score!",
                  "That's automatic!", "Splash!"]
MISS_CALLOUTS = ["Brick.", "No good.", "Missed that one.", "Airball!",
                 "Off the rim.", "Left it short."]
WALK_CALLOUTS = ["Setting up at the {spot}.", "Moving to the {spot}.",
                 "Spotting up at the {spot}.", "Going to the {spot}."]
ANNOUNCE_CALLOUTS = ["Taking the shot from the {spot}.", "{spot}, let's see it.",
                     "From the {spot} — here we go."]

# ── Autonomous player ────────────────────────────────────────────────────────
class AutonomousPlayer:
    ARRIVE_THRESHOLD = 0.4
    WATCH_TICKS = 180
    REACT_TICKS = 120
    RESET_TICKS = 60

    def __init__(self, sim):
        self.sim = sim
        self.state = "idle"
        self.mode = "auto"
        self._target_pos = None
        self._target_label = ""
        self._target_diff = ""
        self._ticks = 0
        self._spot_idx = 0
        self._streak = 0
        self._last_result = None
        self._spot_stats = {}
        self._enabled = False

    def enable(self, mode="auto"):
        self.mode = mode
        self._enabled = True
        self.state = "pick_spot"
        self._ticks = 0

    def disable(self):
        self._enabled = False
        self.state = "idle"

    def notify_result(self, result: str):
        if self.state == "watch":
            self._last_result = result
            self.state = "react"
            self._ticks = self.REACT_TICKS

    def step(self, dt: float):
        if not self._enabled:
            return
        rc = self.sim.robot
        sim = self.sim

        if self.state == "idle":
            pass

        elif self.state == "pick_spot":
            spot = self._pick_spot()
            self._target_pos = (spot[0], spot[1])
            self._target_label = spot[2]
            self._target_diff = spot[3]
            speak(random.choice(WALK_CALLOUTS).format(spot=self._target_label))
            rc.state = "walk_forward"
            self.state = "walk_to_spot"

        elif self.state == "walk_to_spot":
            rpos, _ = rc.get_position()
            tx, ty = self._target_pos
            dist = math.sqrt((tx - rpos[0])**2 + (ty - rpos[1])**2)
            dx, dy = tx - rpos[0], ty - rpos[1]
            target_yaw = math.atan2(dy, dx)
            _, orn = p.getBasePositionAndOrientation(rc.robot, physicsClientId=sim.client)
            cur_yaw = p.getEulerFromQuaternion(orn)[2]
            yaw_err = (target_yaw - cur_yaw + math.pi) % (2*math.pi) - math.pi

            if abs(yaw_err) > 0.3:
                rc.state = "turn_left" if yaw_err > 0 else "turn_right"
            else:
                rc.state = "walk_forward"

            if dist < self.ARRIVE_THRESHOLD:
                rc.state = "idle"
                rc.pose_stand()
                self.state = "face_hoop"
                self._ticks = 30

        elif self.state == "face_hoop":
            self._ticks -= 1
            if self._ticks <= 0:
                rc.face_hoop()
                # --- DOWNTOWN FIX: face_hoop uses atan2(dx, dy) which is swapped ---
                # Left wing faces backward/sideways. Recompute correct yaw.
                if self.mode == "3 point":
                    rpos, _ = rc.get_position()
                    dy = 0.0 - rpos[1]
                    dx = RIM_X - rpos[0]
                    correct_yaw = math.atan2(dy, dx)
                    quat = p.getQuaternionFromEuler([0, 0, correct_yaw])
                    p.resetBasePositionAndOrientation(
                        rc.robot, rpos, quat, physicsClientId=sim.client)
                # --- END DOWNTOWN FIX ---
                rc.state = "idle"
                self.state = "announce"
                self._ticks = 45

        elif self.state == "announce":
            self._ticks -= 1
            if self._ticks <= 0:
                speak(random.choice(ANNOUNCE_CALLOUTS).format(spot=self._target_label))
                self.state = "windup"
                self._ticks = 30

        elif self.state == "windup":
            self._ticks -= 1
            rc.pose_shoot_windup()
            if self._ticks <= 0:
                self.state = "shoot"

        elif self.state == "shoot":
            speak(random.choice(SHOOT_CALLOUTS))
            rc.start_shoot_animation()
            rpos, _ = rc.get_position()
            error = {"easy": 0.03, "medium": 0.08,
                     "hard": 0.15, "legendary": 0.25}.get(self._target_diff, 0.1)
            aim_y = random.gauss(0, error)
            if self.mode == "free throw":
                arc = 3.5
            elif self.mode == "layup":
                arc = 1.1
            elif self.mode == "3 point":
                arc = 3.7
            else:
                arc = 1.5
            sim.ball.shoot(rpos, aim_offset_y=aim_y, arc_boost=arc)
            sim.detector.register_shot()
            sl = self._target_label
            makes, attempts = self._spot_stats.get(sl, (0, 0))
            self._spot_stats[sl] = (makes, attempts + 1)
            self.state = "watch"
            self._ticks = self.WATCH_TICKS

        elif self.state == "watch":
            self._ticks -= 1
            if self._ticks <= 0:
                self._last_result = "miss"
                self.state = "react"
                self._ticks = self.REACT_TICKS

        elif self.state == "react":
            self._ticks -= 1
            if self._ticks == self.REACT_TICKS - 1:
                if self._last_result == "score":
                    self._streak += 1
                    sl = self._target_label
                    makes, attempts = self._spot_stats.get(sl, (0, 1))
                    self._spot_stats[sl] = (makes + 1, attempts)
                    rc.pose_celebrate()
                    if self._streak >= 3:
                        speak("On fire!")
                else:
                    self._streak = 0
                    rc.pose_stand()
            if self._ticks <= 0:
                rc.pose_stand()
                self.state = "reset_ball"
                self._ticks = self.RESET_TICKS

        elif self.state == "reset_ball":
            self._ticks -= 1
            if self._ticks <= 0:
                rpos, _ = rc.get_position()
                sim.ball.reset([rpos[0] - 0.8, rpos[1], 0.5])
                self.state = "pick_spot"

    def _pick_spot(self):
        if self.mode == "practice":
            spot = COURT_SPOTS[self._spot_idx % len(COURT_SPOTS)]
            self._spot_idx += 1
            return spot
        elif self.mode == "free throw":
            base = next(s for s in COURT_SPOTS if s[2] == "free throw line")
            return (1.3, base[1], base[2], base[3])
        elif self.mode == "layup":
            base = next(s for s in COURT_SPOTS if s[2] == "layup")
            return (4.5, 0.0, base[2], base[3])
        elif self.mode == "3 point":
            # Behind the 3-point line (purple arc), ~0.1m back so it's legal
            return random.choice([
                (-0.1,  0.0,  "three point top",   "hard"),
                ( 0.2,  3.0,  "three point wing",  "hard"),
                ( 0.2, -3.0,  "three point wing",  "hard"),
                ( 0.4,  4.0,  "corner three",      "hard"),
                ( 0.4, -4.0,  "corner three",      "hard"),
            ])
        else:
            weights = []
            for spot in COURT_SPOTS:
                makes, attempts = self._spot_stats.get(spot[2], (0, 0))
                pct = makes / attempts if attempts > 0 else 0.5
                base = {"easy": 2.0, "medium": 1.5,
                        "hard": 1.0, "legendary": 0.3}.get(spot[3], 1.0)
                weights.append(base + pct * 0.5)
            return random.choices(COURT_SPOTS, weights=weights)[0]

    def report_hot_spots(self):
        if not self._spot_stats:
            speak("No shot data yet.")
            return
        lines = []
        for spot, (makes, attempts) in sorted(
            self._spot_stats.items(),
            key=lambda x: x[1][0]/max(1,x[1][1]), reverse=True
        ):
            pct = makes / max(1, attempts) * 100
            lines.append(f"{spot}: {makes}/{attempts} ({pct:.0f}%)")
        speak("Shot chart: " + ", ".join(lines[:4]))

# ── Hoop ─────────────────────────────────────────────────────────────────────
RIM_HEIGHT = 3.05
RIM_RADIUS = 0.2286
RIM_X = 6.0
BACKBOARD_X = RIM_X + 0.15

class HoopBuilder:
    def __init__(self, client):
        self.client = client
        self.rim_pos = [RIM_X, 0, RIM_HEIGHT]

    def build(self):
        self._pole()
        self._backboard()
        self._rim()

    def _pole(self):
        # Brushed titanium pole
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_CYLINDER, radius=0.06, height=RIM_HEIGHT,
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_CYLINDER, radius=0.06, length=RIM_HEIGHT,
                rgbaColor=[0.55, 0.65, 0.75, 1.0],
                physicsClientId=self.client),
            basePosition=[RIM_X + 0.3, 0, RIM_HEIGHT/2],
            physicsClientId=self.client)
        # Glow ring at pole base
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_CYLINDER, radius=0.13, height=0.06,
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_CYLINDER, radius=0.13, length=0.06,
                rgbaColor=[0.0, 0.9, 1.0, 0.85],
                physicsClientId=self.client),
            basePosition=[RIM_X + 0.3, 0, 0.03],
            physicsClientId=self.client)

    def _backboard(self):
        # Holographic glass backboard
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_BOX, halfExtents=[0.02, 0.915, 0.535],
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_BOX, halfExtents=[0.02, 0.915, 0.535],
                rgbaColor=[0.15, 0.75, 1.0, 0.35],
                physicsClientId=self.client),
            basePosition=[BACKBOARD_X, 0, RIM_HEIGHT + 0.3],
            physicsClientId=self.client)
        # Shooter's square — neon cyan outline (4 edges)
        sq_x = BACKBOARD_X + 0.025
        sq_hw, sq_hh = 0.225, 0.225
        for (sy, sz, ex, ey, ez) in [
            (0,  RIM_HEIGHT + 0.3 + sq_hh,  0.005, sq_hw, 0.01),   # top
            (0,  RIM_HEIGHT + 0.3 - sq_hh,  0.005, sq_hw, 0.01),   # bottom
            ( sq_hw, RIM_HEIGHT + 0.3,       0.005, 0.01,  sq_hh),  # right
            (-sq_hw, RIM_HEIGHT + 0.3,       0.005, 0.01,  sq_hh),  # left
        ]:
            p.createMultiBody(
                baseMass=0,
                baseCollisionShapeIndex=p.createCollisionShape(
                    p.GEOM_BOX, halfExtents=[ex, ey, ez],
                    physicsClientId=self.client),
                baseVisualShapeIndex=p.createVisualShape(
                    p.GEOM_BOX, halfExtents=[ex, ey, ez],
                    rgbaColor=[0.0, 0.9, 1.0, 1.0],
                    physicsClientId=self.client),
                basePosition=[sq_x, sy, sz],
                physicsClientId=self.client)
        # Support arm from pole to backboard
        arm_cx = RIM_X + 0.3 + (BACKBOARD_X - RIM_X - 0.3) / 2
        arm_len = abs(BACKBOARD_X - RIM_X - 0.3) / 2
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_BOX, halfExtents=[arm_len, 0.03, 0.03],
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_BOX, halfExtents=[arm_len, 0.03, 0.03],
                rgbaColor=[0.55, 0.65, 0.75, 1.0],
                physicsClientId=self.client),
            basePosition=[arm_cx, 0, RIM_HEIGHT + 0.55],
            physicsClientId=self.client)

    def _rim(self):
        """Real basketball rim — ring of collision segments with genuine hole.

        Physics check:
        • Inner hole radius = 0.2286m → hole diameter = 0.4572m
        • Ball radius = 0.12m → ball diameter = 0.24m
        • 0.4572m > 0.24m → ball passes through hole cleanly ✓

        Each segment is positioned so its INNER face is at exactly RIM_RADIUS.
        Nothing extends inward. The center is a true void.
        """
        N = 24
        # Real NBA rim: 18" inner diameter, ~3/4" thick steel tube
        HOLE_RADIUS = 0.2286        # 9 inches — inner opening
        METAL_THICKNESS = 0.019     # ~3/4 inch steel
        METAL_DEPTH = 0.015         # front-to-back depth of rim metal
        METAL_HEIGHT = 0.018        # vertical height of rim metal

        # Center of each box sits OUTSIDE the hole, metal extends only outward
        SEG_CENTER_R = HOLE_RADIUS + METAL_THICKNESS / 2

        # Gap check: inner circumference = 2π × 0.2286 ≈ 1.436m
        # 24 segments × 0.050m each ≈ 1.20m coverage
        # Gap between segments ≈ 0.01m — far smaller than ball (0.24m) ✓
        SEG_ARC_LENGTH = 0.050

        for i in range(N):
            theta = 2 * math.pi * i / N
            cx = RIM_X + SEG_CENTER_R * math.cos(theta)
            cy = SEG_CENTER_R * math.sin(theta)
            cz = RIM_HEIGHT

            # Rotate so box Y-axis is tangent to the circle
            quat = p.getQuaternionFromEuler([0, 0, theta])

            p.createMultiBody(
                baseMass=0,
                baseCollisionShapeIndex=p.createCollisionShape(
                    p.GEOM_BOX,
                    halfExtents=[METAL_THICKNESS/2, SEG_ARC_LENGTH/2, METAL_HEIGHT/2],
                    physicsClientId=self.client),
                baseVisualShapeIndex=p.createVisualShape(
                    p.GEOM_BOX,
                    halfExtents=[METAL_THICKNESS/2, SEG_ARC_LENGTH/2, METAL_HEIGHT/2],
                    rgbaColor=[0.0, 0.9, 1.0, 1.0],
                    physicsClientId=self.client),
                basePosition=[cx, cy, cz],
                baseOrientation=quat,
                physicsClientId=self.client)

        # Holographic net — 6 descending rings of spheres
        net_color = [0.0, 0.7, 0.9, 0.4]
        net_dot_r = 0.013
        net_n = 12
        for ring in range(1, 7):
            frac = ring / 6
            ring_r = HOLE_RADIUS * (1 - frac * 0.45)
            drop = 0.055 * ring
            for i in range(net_n):
                a = 2 * math.pi * i / net_n
                sx = RIM_X + ring_r * math.cos(a)
                sy = ring_r * math.sin(a)
                sz = RIM_HEIGHT - drop
                p.createMultiBody(
                    baseMass=0,
                    baseCollisionShapeIndex=p.createCollisionShape(
                        p.GEOM_SPHERE, radius=net_dot_r,
                        physicsClientId=self.client),
                    baseVisualShapeIndex=p.createVisualShape(
                        p.GEOM_SPHERE, radius=net_dot_r,
                        rgbaColor=net_color,
                        physicsClientId=self.client),
                    basePosition=[sx, sy, sz],
                    physicsClientId=self.client)

# ── Ball ─────────────────────────────────────────────────────────────────────
class Basketball:
    def __init__(self, client):
        self.client = client
        self.body = None
        self._reset()

    def _reset(self):
        if self.body is not None:
            p.removeBody(self.body, physicsClientId=self.client)
        shape = p.createCollisionShape(
            p.GEOM_SPHERE, radius=0.12,
            physicsClientId=self.client)
        vis = p.createVisualShape(
            p.GEOM_SPHERE, radius=0.12,
            rgbaColor=[0.0, 0.85, 1.0, 1.0],
            physicsClientId=self.client)
        self.body = p.createMultiBody(
            baseMass=0.6, baseCollisionShapeIndex=shape,
            baseVisualShapeIndex=vis,
            basePosition=[3.5, 0, 1.7],
            physicsClientId=self.client)
        p.changeDynamics(self.body, -1, restitution=0.75,
                         lateralFriction=0.6,
                         physicsClientId=self.client)

    def reset(self, pos):
        p.resetBasePositionAndOrientation(
            self.body, pos, [0,0,0,1],
            physicsClientId=self.client)
        p.resetBaseVelocity(
            self.body, [0,0,0], [0,0,0],
            physicsClientId=self.client)

    def shoot(self, from_pos, aim_offset_y=0.0, arc_boost=1.5):
        dx = RIM_X - from_pos[0]
        dy = 0 - from_pos[1] + aim_offset_y
        dz = RIM_HEIGHT + 0.1 - from_pos[2]
        dist = math.sqrt(dx*dx + dy*dy + dz*dz)
        speed = 7.5 + dist * 0.15
        vx = dx / dist * speed
        vy = dy / dist * speed
        vz = dz / dist * speed + arc_boost
        p.resetBasePositionAndOrientation(
            self.body,
            [from_pos[0]+0.2, from_pos[1], from_pos[2]+0.8],
            [0,0,0,1],
            physicsClientId=self.client)
        p.resetBaseVelocity(
            self.body, [vx, vy, vz], [0,0,0],
            physicsClientId=self.client)

# ── Score detector ───────────────────────────────────────────────────────────
class ScoreDetector:
    def __init__(self, client):
        self.client = client
        self.scores = 0
        self.attempts = 0
        self._last_vel = [0,0,0]
        self._last_bz = 10.0    # track previous Z for rim-plane crossing
        self._cooldown = 0

    def register_shot(self):
        self.attempts += 1
        self._cooldown = 90

    def step(self):
        if self._cooldown > 0:
            self._cooldown -= 1
            return None

        ball_pos, _ = p.getBasePositionAndOrientation(
            self.sim.ball.body, physicsClientId=self.client)
        ball_vel, _ = p.getBaseVelocity(
            self.sim.ball.body, physicsClientId=self.client)
        bx, by, bz = ball_pos
        vx, vy, vz = ball_vel

        rim_x, rim_y, rim_z = RIM_X, 0, RIM_HEIGHT
        # Horizontal distance from rim center (ignore Z)
        dist_xy = math.sqrt((bx - rim_x)**2 + (by - rim_y)**2)

        # SCORE: ball crosses rim plane (z=3.05) from above while inside rim radius
        # This catches fast-falling balls that skip a thin detection band
        crossed_down = (self._last_bz > rim_z) and (bz <= rim_z)
        inside_rim = dist_xy < RIM_RADIUS  # inside the hole
        going_down = vz < 0

        if crossed_down and inside_rim and going_down:
            self.scores += 1
            self._cooldown = 120
            self._last_bz = bz
            return "score"

        # MISS: ball hits ground and stops moving
        if bz < 0.3 and abs(vz) < 0.1 and abs(vx) < 0.2 and abs(vy) < 0.2:
            if self.attempts > 0:
                self._cooldown = 90
                self._last_bz = bz
                return "miss"

        self._last_vel = list(ball_vel)
        self._last_bz = bz
        return None

# ── Robot ────────────────────────────────────────────────────────────────────
class BasketballRobot:
    WALK_SPEED = 2.0
    TURN_SPEED = 2.5

    def __init__(self, client, start_pos=(0, 0, 0.8)):
        self.client = client
        self.robot = None
        self.state = "idle"
        self._shoot_phase = 0
        self._build(start_pos)

    # ── shape factories ───────────────────────────────────────────────────────
    def _mk_col_box(self, half):
        return p.createCollisionShape(p.GEOM_BOX, halfExtents=half,
                                      physicsClientId=self.client)
    def _mk_vis_box(self, half, color):
        return p.createVisualShape(p.GEOM_BOX, halfExtents=half,
                                   rgbaColor=color, physicsClientId=self.client)
    def _mk_col_cyl(self, r, h):
        return p.createCollisionShape(p.GEOM_CYLINDER, radius=r, height=h,
                                      physicsClientId=self.client)
    def _mk_vis_cyl(self, r, h, color):
        return p.createVisualShape(p.GEOM_CYLINDER, radius=r, length=h,
                                   rgbaColor=color, physicsClientId=self.client)
    def _mk_col_sph(self, r):
        return p.createCollisionShape(p.GEOM_SPHERE, radius=r,
                                      physicsClientId=self.client)
    def _mk_vis_sph(self, r, color):
        return p.createVisualShape(p.GEOM_SPHERE, radius=r,
                                   rgbaColor=color, physicsClientId=self.client)

    def _build(self, pos):
        C_BODY  = [0.1,  0.6,  0.9,  1.0]   # arc-reactor blue
        C_JOINT = [0.05, 0.85, 0.95, 1.0]   # bright cyan joints
        C_HEAD  = [0.15, 0.65, 1.0,  1.0]   # helm blue
        I = [0, 0, 0, 1]
        FIXED  = p.JOINT_FIXED
        REVOLV = p.JOINT_REVOLUTE
        AX_X, AX_Y, AX_Z = [1,0,0], [0,1,0], [0,0,1]

        # ── base: pelvis ──────────────────────────────────────────────────────
        base_col = self._mk_col_box([0.14, 0.10, 0.10])
        base_vis = self._mk_vis_box([0.14, 0.10, 0.10], C_BODY)

        # ── link table: (col, vis, mass, lpos, lorn, pfpos, pforn, jtype, jax)
        def B(h, c): return self._mk_col_box(h), self._mk_vis_box(h, c)
        def Cy(r, h, c): return self._mk_col_cyl(r, h), self._mk_vis_cyl(r, h, c)
        def S(r, c): return self._mk_col_sph(r), self._mk_vis_sph(r, c)
        LA = list(p.getQuaternionFromEuler([math.pi/2, 0, 0]))
        RA = list(p.getQuaternionFromEuler([-math.pi/2, 0, 0]))

        links = [
            # torso lower
            (*B([0.13,0.09,0.13], C_BODY),  3.0, [0,0,0.10], I, [0,0,0.10], I, FIXED, AX_Z),
            # torso upper
            (*B([0.15,0.09,0.15], C_BODY),  5.0, [0,0,0.28], I, [0,0,0.28], I, FIXED, AX_Z),
            # neck
            (*Cy(0.04,0.08,C_JOINT),        0.3, [0,0,0.47], I, [0,0,0.47], I, FIXED, AX_Z),
            # head
            (*B([0.10,0.09,0.11], C_HEAD),  1.5, [0,0,0.62], I, [0,0,0.62], I, REVOLV, AX_Y),
            # left shoulder
            (*S(0.055, C_JOINT),            0.4, [0, 0.22,0.40], I, [0, 0.22,0.40], I, REVOLV, AX_X),
            # left upper arm
            (*Cy(0.04,0.24,C_BODY),         1.2, [0, 0.34,0.40], LA, [0, 0.22,0.40], I, FIXED, AX_Z),
            # left elbow
            (*S(0.040, C_JOINT),            0.3, [0, 0.48,0.40], I, [0, 0.48,0.40], I, REVOLV, AX_X),
            # left forearm
            (*Cy(0.033,0.22,C_BODY),        0.8, [0, 0.60,0.40], LA, [0, 0.48,0.40], I, FIXED, AX_Z),
            # left hand
            (*B([0.04,0.05,0.08], C_JOINT), 0.4, [0, 0.73,0.40], I, [0, 0.72,0.40], I, REVOLV, AX_X),
            # right shoulder
            (*S(0.055, C_JOINT),            0.4, [0,-0.22,0.40], I, [0,-0.22,0.40], I, REVOLV, AX_X),
            # right upper arm
            (*Cy(0.04,0.24,C_BODY),         1.2, [0,-0.34,0.40], RA, [0,-0.22,0.40], I, FIXED, AX_Z),
            # right elbow
            (*S(0.040, C_JOINT),            0.3, [0,-0.48,0.40], I, [0,-0.48,0.40], I, REVOLV, AX_X),
            # right forearm
            (*Cy(0.033,0.22,C_BODY),        0.8, [0,-0.60,0.40], RA, [0,-0.48,0.40], I, FIXED, AX_Z),
            # right hand
            (*B([0.04,0.05,0.08], C_JOINT), 0.4, [0,-0.73,0.40], I, [0,-0.72,0.40], I, REVOLV, AX_X),
            # left hip
            (*S(0.055, C_JOINT),            0.5, [0, 0.09,-0.12], I, [0, 0.09,-0.12], I, REVOLV, AX_X),
            # left thigh
            (*Cy(0.055,0.38,C_BODY),        4.0, [0, 0.09,-0.32], I, [0, 0.09,-0.12], I, FIXED, AX_Z),
            # left knee
            (*S(0.050, C_JOINT),            0.4, [0, 0.09,-0.52], I, [0, 0.09,-0.52], I, REVOLV, AX_X),
            # left shin
            (*Cy(0.042,0.36,C_BODY),        2.0, [0, 0.09,-0.70], I, [0, 0.09,-0.52], I, FIXED, AX_Z),
            # left foot
            (*B([0.14,0.06,0.04], C_BODY),  0.8, [0.04, 0.09,-0.90], I, [0, 0.09,-0.88], I, REVOLV, AX_X),
            # right hip
            (*S(0.055, C_JOINT),            0.5, [0,-0.09,-0.12], I, [0,-0.09,-0.12], I, REVOLV, AX_X),
            # right thigh
            (*Cy(0.055,0.38,C_BODY),        4.0, [0,-0.09,-0.32], I, [0,-0.09,-0.12], I, FIXED, AX_Z),
            # right knee
            (*S(0.050, C_JOINT),            0.4, [0,-0.09,-0.52], I, [0,-0.09,-0.52], I, REVOLV, AX_X),
            # right shin
            (*Cy(0.042,0.36,C_BODY),        2.0, [0,-0.09,-0.70], I, [0,-0.09,-0.52], I, FIXED, AX_Z),
            # right foot
            (*B([0.14,0.06,0.04], C_BODY),  0.8, [0.04,-0.09,-0.90], I, [0,-0.09,-0.88], I, REVOLV, AX_X),
        ]
        n = len(links)
        self.robot = p.createMultiBody(
            baseMass=2.0,
            baseCollisionShapeIndex=base_col,
            baseVisualShapeIndex=base_vis,
            basePosition=pos,
            baseOrientation=I,
            linkMasses             = [l[2] for l in links],
            linkCollisionShapeIndices = [l[0] for l in links],
            linkVisualShapeIndices    = [l[1] for l in links],
            linkPositions          = [l[3] for l in links],
            linkOrientations       = [l[4] for l in links],
            linkInertialFramePositions   = [[0,0,0]]*n,
            linkInertialFrameOrientations= [[0,0,0,1]]*n,
            linkParentIndices      = [0]*n,
            linkJointTypes         = [l[7] for l in links],
            linkJointAxis          = [l[8] for l in links],
            physicsClientId=self.client,
        )
        p.changeDynamics(self.robot, -1, lateralFriction=1.0,
                         physicsClientId=self.client)
        # Glow accents disabled — were creating floating objects at spawn point
        # self._add_glow_accents(pos)

    def _add_glow_accents(self, pos):
        """Decorative glow spheres: chest arc-reactor, visor, shoulder & knee dots."""
        bx, by, bz = pos
        for (sp, sr, sc) in [
            ([bx, by, bz+0.28], 0.04, [0.0, 1.0, 0.9, 0.9]),   # chest
            ([bx, by+0.22, bz+0.40], 0.018, [0.0, 0.9, 1.0, 1.0]),  # L shoulder
            ([bx, by-0.22, bz+0.40], 0.018, [0.0, 0.9, 1.0, 1.0]),  # R shoulder
            ([bx, by+0.09, bz-0.52], 0.020, [0.0, 0.9, 1.0, 1.0]),  # L knee
            ([bx, by-0.09, bz-0.52], 0.020, [0.0, 0.9, 1.0, 1.0]),  # R knee
        ]:
            p.createMultiBody(
                baseMass=0,
                baseCollisionShapeIndex=p.createCollisionShape(
                    p.GEOM_SPHERE, radius=sr, physicsClientId=self.client),
                baseVisualShapeIndex=p.createVisualShape(
                    p.GEOM_SPHERE, radius=sr, rgbaColor=sc,
                    physicsClientId=self.client),
                basePosition=sp,
                physicsClientId=self.client)
        # Visor strip
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_BOX, halfExtents=[0.09, 0.012, 0.015],
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_BOX, halfExtents=[0.09, 0.012, 0.015],
                rgbaColor=[0.0, 0.85, 1.0, 0.95],
                physicsClientId=self.client),
            basePosition=[bx, by, bz+0.62],
            physicsClientId=self.client)

    def get_position(self):
        return p.getBasePositionAndOrientation(self.robot, physicsClientId=self.client)

    def face_hoop(self):
        rpos, orn = self.get_position()
        yaw = math.atan2(RIM_X - rpos[0], 0 - rpos[1])
        quat = p.getQuaternionFromEuler([0, 0, yaw])
        p.resetBasePositionAndOrientation(
            self.robot, rpos, quat, physicsClientId=self.client)
        p.resetBaseVelocity(self.robot, [0,0,0], [0,0,0], physicsClientId=self.client)

    def pose_stand(self):
        pass

    def pose_shoot_windup(self):
        pass

    def pose_celebrate(self):
        pass

    def start_shoot_animation(self):
        self._shoot_phase = 20

    def update(self):
        if self._shoot_phase > 0:
            self._shoot_phase -= 1
            return
        dt = 1/60
        rpos, orn = self.get_position()
        yaw = p.getEulerFromQuaternion(orn)[2]
        # Force upright: zero roll/pitch, keep current yaw
        upright = p.getQuaternionFromEuler([0, 0, yaw])

        # Lock all joints — prevents limb flailing
        n_joints = p.getNumJoints(self.robot, physicsClientId=self.client)
        for j in range(n_joints):
            p.resetJointState(self.robot, j, 0, physicsClientId=self.client)

        if self.state == "walk_forward":
            nx = rpos[0] + math.cos(yaw) * self.WALK_SPEED * dt
            ny = rpos[1] + math.sin(yaw) * self.WALK_SPEED * dt
            p.resetBasePositionAndOrientation(
                self.robot, [nx, ny, rpos[2]], upright, physicsClientId=self.client)
        elif self.state == "turn_left":
            new_yaw = yaw + self.TURN_SPEED * dt
            quat = p.getQuaternionFromEuler([0, 0, new_yaw])
            p.resetBasePositionAndOrientation(
                self.robot, rpos, quat, physicsClientId=self.client)
        elif self.state == "turn_right":
            new_yaw = yaw - self.TURN_SPEED * dt
            quat = p.getQuaternionFromEuler([0, 0, new_yaw])
            p.resetBasePositionAndOrientation(
                self.robot, rpos, quat, physicsClientId=self.client)
        elif self.state == "idle":
            p.resetBasePositionAndOrientation(
                self.robot, rpos, upright, physicsClientId=self.client)

# ── Main sim ─────────────────────────────────────────────────────────────────
class JARVISBasketballSim:
    def __init__(self, gui=True, speak_callback=None):
        # speak_callback accepted for relax-mode compat but ignored
        self.client = p.connect(p.GUI if gui else p.DIRECT)

        # Hide GUI panels immediately — before first frame renders
        p.configureDebugVisualizer(p.COV_ENABLE_GUI, 0, physicsClientId=self.client)
        p.configureDebugVisualizer(p.COV_ENABLE_SHADOWS, 1, physicsClientId=self.client)
        try:
            p.configureDebugVisualizer(p.COV_ENABLE_KEYBOARD_SHORTCUTS, 0, physicsClientId=self.client)
            p.configureDebugVisualizer(p.COV_ENABLE_MOUSE_PICKING, 0, physicsClientId=self.client)
        except Exception:
            pass

        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        # No plane.urdf — the navy floor box provides collision, eliminates Z-fighting
        self._build_futuristic_court()

        self.hoop = HoopBuilder(self.client)
        self.hoop.build()
        self.ball = Basketball(self.client)
        self.robot = BasketballRobot(self.client, start_pos=(0, 0, 1.0))
        self.detector = ScoreDetector(self.client)
        self.detector.sim = self
        self.auto = AutonomousPlayer(self)

        self._running = True
        self._manual = False
        self._score_text = None
        self._mode_text = None
        self._title_text = None

        # Anti-echo cooldown
        self._last_command_time = 0
        self._command_cooldown = 1.0

        # HUD: title top-center, score top-left, mode top-right
        self._title_text = p.addUserDebugText(
            "JARVIS SHOOTING HOOPS",
            [2, 0, 6.5],
            textColorRGB=[0, 0.8, 1], textSize=3,
            physicsClientId=self.client)
        self._score_text = p.addUserDebugText(
            "SCORE: 0 / 0  (0%)",
            [-5, 0, 5.5],
            textColorRGB=[1,1,0], textSize=2,
            physicsClientId=self.client)
        self._mode_text = p.addUserDebugText(
            "AUTO", [7, 0, 5.5],
            textColorRGB=[0.5,1,0.5], textSize=1.5,
            physicsClientId=self.client)

    # ── Futuristic court visuals ──────────────────────────────────────────────
    def _build_futuristic_court(self):
        C = self.client
        def box(pos, half, color, orn=None):
            col = p.createCollisionShape(p.GEOM_BOX, halfExtents=half, physicsClientId=C)
            vis = p.createVisualShape(p.GEOM_BOX, halfExtents=half, rgbaColor=color, physicsClientId=C)
            p.createMultiBody(0, col, vis, pos, orn or [0,0,0,1], physicsClientId=C)
        def cyl(pos, r, h, color):
            col = p.createCollisionShape(p.GEOM_CYLINDER, radius=r, height=h, physicsClientId=C)
            vis = p.createVisualShape(p.GEOM_CYLINDER, radius=r, length=h, rgbaColor=color, physicsClientId=C)
            p.createMultiBody(0, col, vis, pos, physicsClientId=C)
        def dot(pos, r, color):
            col = p.createCollisionShape(p.GEOM_SPHERE, radius=r, physicsClientId=C)
            vis = p.createVisualShape(p.GEOM_SPHERE, radius=r, rgbaColor=color, physicsClientId=C)
            p.createMultiBody(0, col, vis, pos, physicsClientId=C)
        def circle_dots(cx, cy, z, radius, n=40, dr=0.04, color=None):
            color = color or [0.0, 0.85, 1.0, 1.0]
            for i in range(n):
                a = 2 * math.pi * i / n
                dot([cx + radius*math.cos(a), cy + radius*math.sin(a), z], dr, color)
        def arc_dots(cx, cy, z, radius, a0, a1, n=36, dr=0.04, color=None):
            color = color or [0.4, 0.0, 1.0, 1.0]
            for i in range(n):
                a = a0 + (a1 - a0) * i / max(n-1, 1)
                dot([cx + radius*math.cos(a), cy + radius*math.sin(a), z], dr, color)

        # Z-layer plan (no plane.urdf — this floor box IS the collision surface):
        #   Floor box centre = 0.0, half-height = 0.10  → top surface at z = 0.10
        #   Grid lines sit at z = 0.11  (1 cm above floor top)
        #   Court markings sit at z = 0.13  (3 cm above floor top)
        #   Each layer is separated by > 5× its own half-height → no Z-fighting.
        FLOOR_TOP = 0.10
        ZG = FLOOR_TOP + 0.01   # grid layer
        Z  = FLOOR_TOP + 0.03   # markings layer

        C_LINE  = [0.0, 0.85, 1.0, 1.0]   # electric cyan
        C_ARC   = [0.4, 0.0,  1.0, 1.0]   # neon violet
        C_KEY   = [0.0, 1.0,  0.6, 0.7]   # holographic teal
        C_PYLON = [0.0, 0.9,  1.0, 0.85]

        # ── Court floor (thick — top surface at FLOOR_TOP, provides collision) ─
        box([RIM_X/2, 0, 0.0], [RIM_X/2 + 0.5, 4.6, FLOOR_TOP],
            [0.04, 0.06, 0.12, 1.0])

        # ── Sideline / baseline glow edges ───────────────────────────────────
        for sy in [-4.57, 4.57]:
            box([RIM_X/2, sy, Z], [RIM_X/2 + 0.5, 0.03, 0.005], C_LINE)
        box([-0.03, 0, Z], [0.03, 4.57, 0.005], C_LINE)
        box([RIM_X + 0.5, 0, Z], [0.03, 4.57, 0.005], C_LINE)

        # ── Center line ───────────────────────────────────────────────────────
        box([0, 0, Z], [0.03, 4.57, 0.005], C_LINE)

        # ── Center circles ────────────────────────────────────────────────────
        # circle_dots(0, 0, Z, 1.8, n=48, color=C_LINE)
        # circle_dots(0, 0, Z, 0.6, n=20, color=C_LINE)

        # ── Key / lane ────────────────────────────────────────────────────────
        bx = RIM_X + 0.5     # baseline
        lx = RIM_X - 4.5     # free-throw line
        hw = 0.03
        for ys in [-2.44, 2.44]:
            box([(bx+lx)/2, ys, Z], [abs(bx-lx)/2, hw, 0.005], C_KEY)
        box([lx, 0, Z], [hw, 2.44, 0.005], C_KEY)
        # Free-throw semicircle (disabled)
        # arc_dots(lx, 0, Z, 1.8, math.pi/2, 3*math.pi/2, n=24, color=C_KEY)

        # ── Three-point arc ───────────────────────────────────────────────────
        cx3 = RIM_X + 0.5
        for ys in [-4.27, 4.27]:
            box([cx3 - 3.0, ys, Z], [2.0, hw, 0.005], C_ARC)
        arc_dots(cx3, 0, Z, 6.75,
                 math.pi - math.asin(min(4.27/6.75, 1.0)),
                 math.pi + math.asin(min(4.27/6.75, 1.0)),
                 n=52, color=C_ARC)

        # ── Holographic grid (own layer, below markings) ──────────────────────
        grid_color = [0.0, 0.5, 0.8, 0.10]
        step = 1.5
        for i in range(-5, 8):
            box([i*step, 0, ZG], [0.012, 4.57, 0.004], grid_color)
        for j in range(-4, 5):
            box([RIM_X/2, j*step, ZG], [RIM_X/2+0.5, 0.012, 0.004], grid_color)

        # ── Corner glow pylons ────────────────────────────────────────────────
        for cx in [-0.3, RIM_X + 0.8]:
            for cy in [-4.8, 4.8]:
                cyl([cx, cy, 0.25], 0.035, 0.5, C_PYLON)
                dot([cx, cy, 0.52], 0.06, [0.0, 1.0, 0.9, 0.9])

    def start(self):
        # Idle start — wait for command
        self.robot.pose_stand()
        self.robot.state = "idle"

    def stop(self):
        self._running = False
        p.disconnect(self.client)

    def command(self, cmd: str) -> str:
        import re
        cmd = cmd.lower().strip()
        cmd = re.sub(r"[^a-z0-9]", " ", cmd)
        cmd = re.sub(r"\s+", " ", cmd).strip()
        # Convert spoken digits to words so "3 point" matches "three point"
        _num2word = {"0":"zero","1":"one","2":"two","3":"three","4":"four",
                     "5":"five","6":"six","7":"seven","8":"eight","9":"nine"}
        words = cmd.split()
        cmd = " ".join(_num2word.get(w, w) for w in words)
        if not cmd:
            return ""

        # Cooldown
        now = time.time()
        if now - self._last_command_time < self._command_cooldown:
            return "cooldown"
        self._last_command_time = now

        # Idempotent mode check
        target_mode = None
        if any(w in cmd for w in ["practice", "practise", "drill"]):
            target_mode = "practice"
        elif any(w in cmd for w in ["free throw", "from the line", "free throw line", "free troll", "troll"]):
            target_mode = "free throw"
        elif any(w in cmd for w in ["layup", "lay up", "drive"]):
            target_mode = "layup"
        elif any(w in cmd for w in ["three point", "three", "3 point", "downtown", "from deep"]):
            target_mode = "3 point"
        elif any(w in cmd for w in ["auto", "resume", "play on your own"]):
            target_mode = "auto"

        if target_mode and not self._manual and self.auto.mode == target_mode and self.auto._enabled:
            speak(f"Already in {target_mode} mode.")
            return "ok"

        if target_mode == "practice":
            self.auto.enable("practice")
            self._manual = False
            speak("Practice mode.")
            return "ok"
        if target_mode == "free throw":
            self.auto.enable("free throw")
            self._manual = False
            speak("Free throw mode.")
            return "ok"
        if target_mode == "layup":
            self.auto.enable("layup")
            self._manual = False
            speak("Layup mode.")
            return "ok"
        if target_mode == "3 point":
            self.auto.enable("3 point")
            self._manual = False
            speak("Three point mode.")
            return "ok"
        if target_mode == "auto":
            self.auto.enable(self.auto.mode if self.auto.mode != "idle" else "auto")
            self._manual = False
            speak("Autonomous mode.")
            return "ok"
        if any(w in cmd for w in ["manual", "my turn", "let me play"]):
            self._manual = True
            self.auto.disable()
            speak("Manual mode.")
            return "ok"
        if any(w in cmd for w in ["shoot", "shoe", "take a shot", "fire"]):
            self._do_interrupt_shoot()
            return "ok"
        if any(w in cmd for w in ["score", "points", "how many"]):
            s, a = self.detector.scores, self.detector.attempts
            pct = s / max(1, a) * 100
            speak(f"{s} for {a} — {pct:.0f}%.")
            return "ok"
        if any(w in cmd for w in ["shot chart", "hot spots"]):
            self.auto.report_hot_spots()
            return "ok"
        if any(w in cmd for w in ["status", "where are you"]):
            rpos, _ = self.robot.get_position()
            dist = math.sqrt((RIM_X-rpos[0])**2 + rpos[1]**2)
            speak(f"{dist:.1f}m from hoop. Score: {self.detector.scores}/{self.detector.attempts}.")
            return "ok"
        if any(w in cmd for w in ["reset ball", "new ball", "reset"]):
            rpos, _ = self.robot.get_position()
            self.ball.reset([rpos[0]-0.8, rpos[1], 0.5])
            speak("Ball reset.")
            return "ok"
        if any(w in cmd for w in ["face hoop", "turn around", "face basket"]):
            self.robot.face_hoop()
            self.robot.state = "idle"
            speak("Facing hoop.")
            return "ok"
        if any(w in cmd for w in ["quit", "stop", "done", "exit", "close window", "close"]):
            speak("Game over.")
            self._running = False
            return "quit"
        return "unknown"

    def _do_interrupt_shoot(self):
        self.auto.disable()
        self._manual = False
        rc = self.robot
        rc.face_hoop()
        rc.state = "idle"
        time.sleep(0.3)
        speak("Shooting!")
        rc.start_shoot_animation()
        rpos, _ = rc.get_position()
        self.ball.shoot(rpos)
        self.detector.register_shot()
        time.sleep(2.0)
        if self.auto._enabled:
            self.auto.state = "pick_spot"

    def step(self, dt=1/60):
        p.stepSimulation(physicsClientId=self.client)

        if self._manual:
            keys = p.getKeyboardEvents(physicsClientId=self.client)
            if ord('w') in keys and keys[ord('w')] & p.KEY_IS_DOWN:
                self.robot.state = "walk_forward"
            elif ord('s') in keys and keys[ord('s')] & p.KEY_IS_DOWN:
                self.robot.state = "walk_backward"
            elif ord('a') in keys and keys[ord('a')] & p.KEY_IS_DOWN:
                self.robot.state = "turn_left"
            elif ord('d') in keys and keys[ord('d')] & p.KEY_IS_DOWN:
                self.robot.state = "turn_right"
            else:
                self.robot.state = "idle"
            if ord(' ') in keys and keys[ord(' ')] & p.KEY_WAS_TRIGGERED:
                self._do_interrupt_shoot()
            if ord('q') in keys and keys[ord('q')] & p.KEY_WAS_TRIGGERED:
                self._running = False

        self.robot.update()
        if not self._manual:
            self.auto.step(dt)

        result = self.detector.step()
        if result:
            self.auto.notify_result(result)
            if result == "score":
                speak(random.choice(SCORE_CALLOUTS))
            else:
                speak(random.choice(MISS_CALLOUTS))

        self._update_hud()
        self._update_camera()

    def _update_camera(self):
        """Over-the-shoulder camera: sits just behind and above JARVIS,
        always pointing toward the rim — like a third-person shooter."""
        rpos, orn = self.robot.get_position()
        px, py, pz = rpos

        # Direction JARVIS is facing (his yaw)
        robot_yaw = p.getEulerFromQuaternion(orn)[2]

        # If the robot has no meaningful yaw yet, point toward the hoop
        dx = RIM_X - px
        dy = 0.0 - py
        hoop_yaw = math.atan2(dy, dx)

        # Blend: prefer robot facing direction but snap to hoop when very close
        dist_to_hoop = math.sqrt(dx*dx + dy*dy)
        t = max(0.0, min(1.0, (dist_to_hoop - 1.0) / 4.0))
        yaw = robot_yaw * t + hoop_yaw * (1.0 - t)

        # Camera sits BEHIND the player (opposite of where he's facing)
        # and slightly above his shoulder height
        cam_yaw_deg   = math.degrees(yaw) + 180   # behind = flip 180°
        cam_pitch_deg = -18                        # slight downward look — eye level feel
        cam_distance  = 3.2                        # tight — over the shoulder

        # Target: player's upper-body / head height so the rim is in frame
        shoulder_z = pz + 0.45
        target = [px, py, shoulder_z]

        p.resetDebugVisualizerCamera(
            cameraDistance=cam_distance,
            cameraYaw=cam_yaw_deg,
            cameraPitch=cam_pitch_deg,
            cameraTargetPosition=target,
            physicsClientId=self.client,
        )

    def _update_hud(self):
        """HUD follows player — always visible from any camera angle."""
        rpos, _ = self.robot.get_position()
        px, py, pz = rpos

        s, a = self.detector.scores, self.detector.attempts
        pct = s / max(1, a) * 100

        # Mode: right of player
        mode_str = "MANUAL" if self._manual else f"AUTO — {self.auto.mode.upper()} — {self.auto.state}"
        p.addUserDebugText(
            mode_str, [px + 3.0, py, pz + 3.5],
            textColorRGB=[0.5, 1, 0.5] if not self._manual else [1, 0.6, 0.2],
            textSize=1.5,
            replaceItemUniqueId=self._mode_text,
            physicsClientId=self.client,
        )
        # Score: directly below mode text so it's always visible
        p.addUserDebugText(
            f"SCORE: {s} / {a}  ({pct:.0f}%)",
            [px + 3.0, py, pz + 2.7],
            textColorRGB=[1,1,0], textSize=2,
            replaceItemUniqueId=self._score_text,
            physicsClientId=self.client,
        )
        # Title: centered above player
        p.addUserDebugText(
            "JARVIS SHOOTING HOOPS",
            [px, py, pz + 4.5],
            textColorRGB=[0, 0.8, 1], textSize=3,
            replaceItemUniqueId=self._title_text,
            physicsClientId=self.client,
        )

# ── Relax mode runner ────────────────────────────────────────────────────────
def run_relax_mode(display_dir: Path, cmd_file: Path, state_file: Path):
    sim = JARVISBasketballSim(gui=True)
    sim.start()
    state = {
        "activity": "basketball", "mode": "idle", "state": "idle",
        "scores": 0, "attempts": 0, "percentage": 0, "gameOver": False,
    }
    state_file.write_text(json.dumps(state), encoding="utf-8")
    last_cmd = ""
    try:
        while sim._running:
            sim.step()
            if cmd_file.exists():
                try:
                    cmd = cmd_file.read_text(encoding="utf-8").strip()
                    if cmd and cmd != last_cmd:
                        last_cmd = cmd
                        result = sim.command(cmd)
                        if result == "quit":
                            break
                except Exception:
                    pass
            s, a = sim.detector.scores, sim.detector.attempts
            state = {
                "activity": "basketball",
                "mode": sim.auto.mode if not sim._manual else "manual",
                "state": sim.auto.state if not sim._manual else "manual",
                "scores": s, "attempts": a,
                "percentage": round(s / max(1, a) * 100),
                "gameOver": False,
            }
            try:
                state_file.write_text(json.dumps(state), encoding="utf-8")
            except Exception:
                pass
            time.sleep(1/60)
    except KeyboardInterrupt:
        pass
    finally:
        state = {
            "activity": "basketball", "mode": "done", "state": "done",
            "scores": sim.detector.scores, "attempts": sim.detector.attempts,
            "percentage": round(sim.detector.scores / max(1, sim.detector.attempts) * 100),
            "gameOver": True,
        }
        try:
            state_file.write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass
        sim.stop()

# ── Entry point ──────────────────────────────────────────────────────────────
def main():
    print("=" * 60)
    print("  JARVIS Shooting Hoops — Autonomous Player")
    print("=" * 60)
    print("\nCommands: practice / free throw / layup / auto")
    print("          shoot / manual / score / shot chart / quit")
    sim = JARVISBasketballSim(gui=True)
    sim.start()
    try:
        while True:
            sim.step()
            try:
                user_input = input("Command: ").strip()
            except EOFError:
                break
            if user_input:
                result = sim.command(user_input)
                if result == "quit":
                    break
            time.sleep(1/60)
    except KeyboardInterrupt:
        pass
    finally:
        sim.stop()

if __name__ == "__main__":
    if len(sys.argv) >= 4:
        display_dir = Path(sys.argv[1])
        cmd_file = Path(sys.argv[2])
        state_file = Path(sys.argv[3])
        run_relax_mode(display_dir, cmd_file, state_file)
    else:
        main()
