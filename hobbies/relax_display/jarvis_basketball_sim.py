#!/usr/bin/env python
"""
JARVIS Basketball Simulation v3 — Relax Mode Integration
============================================================
PyBullet 3D basketball with autonomous player + voice command support.
When launched from relax mode, reads commands from a file instead of stdin.
Writes game state to JSON for the wrapper HTML.

COMMANDS (via command file or stdin):
  practice     — works every spot on the court in order
  free throw   — stays at the line and grinds it
  layup        — drives to the basket repeatedly
  auto         — smart weighted random (default)
  shoot        — fires immediately from wherever he is
  manual       — you take full control (walk/turn/shoot via keyboard)
  auto/resume  — hands back to JARVIS autonomous
  score        — reads out score and percentage
  shot chart   — reads out makes/attempts by spot
  status       — position, mode, state
  reset ball   — resets ball to player's position
  face hoop    — turns player to face basket
  quit/stop    — exit

VOICE TRIGGERS (relaxed matching):
  "practice" / "work on shots" / "drill"
  "free throw" / "free throw line" / "from the line"
  "layup" / "drive" / "drive to basket"
  "auto" / "resume" / "play on your own"
  "shoot" / "take a shot" / "fire"
  "manual" / "my turn" / "let me play"
  "score" / "how many points" / "what's the score"
  "shot chart" / "hot spots" / "where do you shoot best"
  "status" / "where are you" / "what are you doing"
  "reset ball" / "new ball" / "reset"
  "face hoop" / "turn around" / "face basket"
  "quit" / "stop" / "done" / "that's enough"
============================================================
"""

import pybullet as p
import pybullet_data
import threading
import time
import math
import random
import queue
import json
import sys
from pathlib import Path

# ══════════════════════════════════════════════════════════════════════════════
#  SPEECH
# ══════════════════════════════════════════════════════════════════════════════

def speak(text):
    print(f"[JARVIS] {text}", flush=True)


# ══════════════════════════════════════════════════════════════════════════════
#  COURT POSITIONS
# ══════════════════════════════════════════════════════════════════════════════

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

SHOOT_CALLOUTS = [
    "Shooting!", "Three pointer!", "Going up!", "And one!",
    "From downtown!", "Let it fly!", "Money ball!",
    "Off the glass!", "Fadeaway!", "Pull up jumper!",
]
SCORE_CALLOUTS = [
    "Swish! Nothing but net!", "Buckets!", "And it's good!",
    "Get in there!", "Score! That's money!", "Yes! Two points!",
    "He hits the shot!", "That's automatic!", "Ice in the veins!",
    "Splash!", "Raining threes!",
]
MISS_CALLOUTS = [
    "Brick.", "Off the rim.", "No good.", "Clang.",
    "Almost had it.", "Missed that one.", "Airball!",
    "Rattled out.", "Left it short.", "Just off.",
    "Hit the back iron.", "Good look, bad result.",
]
CELEBRATE_CALLOUTS = [
    "Let's go!", "That's a streak!", "I'm on fire!",
    "Can't miss tonight!", "Automatic!",
]
WALK_CALLOUTS = [
    "Setting up at the {spot}.",
    "Moving to the {spot}.",
    "Taking it to the {spot} for the look.",
    "Going to the {spot}.",
    "Spotting up at the {spot}.",
]
ANNOUNCE_CALLOUTS = [
    "Taking the shot from the {spot}.",
    "{spot}, let's see it.",
    "From the {spot} — here we go.",
    "Setting up from {spot}.",
]

# ══════════════════════════════════════════════════════════════════════════════
#  AUTONOMOUS STATE MACHINE
# ══════════════════════════════════════════════════════════════════════════════

class AutonomousPlayer:
    ARRIVE_THRESHOLD = 0.4
    WATCH_TICKS      = 180
    REACT_TICKS      = 120
    RESET_TICKS      = 60

    def __init__(self, sim):
        self.sim          = sim
        self.state        = "idle"
        self.mode         = "auto"
        self._target_pos  = None
        self._target_label= ""
        self._target_diff = ""
        self._ticks       = 0
        self._spot_idx    = 0
        self._streak      = 0
        self._last_result = None
        self._spot_stats  = {}
        self._enabled     = True

    def enable(self, mode="auto"):
        self.mode     = mode
        self._enabled = True
        self.state    = "pick_spot"
        self._ticks   = 0

    def disable(self):
        self._enabled = False
        self.state    = "idle"

    def notify_result(self, result: str):
        if self.state == "watch":
            self._last_result = result
            self.state = "react"
            self._ticks = self.REACT_TICKS

    def step(self, dt: float):
        if not self._enabled:
            return

        rc  = self.sim.robot
        sim = self.sim

        if self.state == "idle":
            pass

        elif self.state == "pick_spot":
            spot = self._pick_spot()
            self._target_pos   = (spot[0], spot[1])
            self._target_label = spot[2]
            self._target_diff  = spot[3]
            msg = random.choice(WALK_CALLOUTS).format(spot=self._target_label)
            speak(msg)
            rc.state = "walk_forward"
            self.state = "walk_to_spot"

        elif self.state == "walk_to_spot":
            rpos, _ = rc.get_position()
            tx, ty  = self._target_pos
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
                self.state  = "face_hoop"
                self._ticks = 30

        elif self.state == "face_hoop":
            self._ticks -= 1
            if self._ticks <= 0:
                rc.face_hoop()
                rc.state = "idle"
                self.state  = "announce"
                self._ticks = 45

        elif self.state == "announce":
            self._ticks -= 1
            if self._ticks <= 0:
                msg = random.choice(ANNOUNCE_CALLOUTS).format(spot=self._target_label)
                speak(msg)
                self.state  = "windup"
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
            sim.ball.shoot(rpos, aim_offset_y=aim_y)
            sim.detector.register_shot()
            sl = self._target_label
            makes, attempts = self._spot_stats.get(sl, (0, 0))
            self._spot_stats[sl] = (makes, attempts + 1)
            self.state  = "watch"
            self._ticks = self.WATCH_TICKS

        elif self.state == "watch":
            self._ticks -= 1
            if self._ticks <= 0:
                self._last_result = "miss"
                self.state  = "react"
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
                        speak(random.choice(CELEBRATE_CALLOUTS))
                else:
                    self._streak = 0
                    rc.pose_stand()

            if self._ticks <= 0:
                rc.pose_stand()
                self.state  = "reset_ball"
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
            return next(s for s in COURT_SPOTS if s[2] == "free throw line")
        elif self.mode == "layup":
            return next(s for s in COURT_SPOTS if s[2] == "layup")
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
            key=lambda x: x[1][0]/max(1,x[1][1]),
            reverse=True
        ):
            pct = makes / max(1, attempts) * 100
            lines.append(f"{spot}: {makes}/{attempts} ({pct:.0f}%)")
        speak("Shot chart: " + ", ".join(lines[:4]))


# ══════════════════════════════════════════════════════════════════════════════
#  HOOP BUILDER
# ══════════════════════════════════════════════════════════════════════════════

RIM_HEIGHT = 3.05
RIM_RADIUS = 0.2286
RIM_X      = 6.0
BACKBOARD_X= RIM_X + 0.15

class HoopBuilder:
    def __init__(self, client):
        self.client  = client
        self.rim_pos = [RIM_X, 0, RIM_HEIGHT]

    def build(self):
        self._pole()
        self._backboard()
        self._rim()

    def _pole(self):
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_CYLINDER, radius=0.08, height=RIM_HEIGHT,
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_CYLINDER, radius=0.08, length=RIM_HEIGHT,
                rgbaColor=[0.3,0.3,0.3,1],
                physicsClientId=self.client),
            basePosition=[RIM_X + 0.3, 0, RIM_HEIGHT/2],
            physicsClientId=self.client)

    def _backboard(self):
        p.createMultiBody(
            baseMass=0,
            baseCollisionShapeIndex=p.createCollisionShape(
                p.GEOM_BOX, halfExtents=[0.02, 0.9, 0.6],
                physicsClientId=self.client),
            baseVisualShapeIndex=p.createVisualShape(
                p.GEOM_BOX, halfExtents=[0.02, 0.9, 0.6],
                rgbaColor=[1,1,1,0.9],
                physicsClientId=self.client),
            basePosition=[BACKBOARD_X, 0, RIM_HEIGHT+0.3],
            physicsClientId=self.client)

    def _rim(self):
        shape = p.createCollisionShape(
            p.GEOM_CYLINDER, radius=RIM_RADIUS, height=0.03,
            physicsClientId=self.client)
        vis = p.createVisualShape(
            p.GEOM_CYLINDER, radius=RIM_RADIUS, length=0.03,
            rgbaColor=[1,0.2,0.1,1],
            physicsClientId=self.client)
        p.createMultiBody(
            baseMass=0, baseCollisionShapeIndex=shape,
            baseVisualShapeIndex=vis,
            basePosition=[RIM_X, 0, RIM_HEIGHT],
            baseOrientation=p.getQuaternionFromEuler([1.57,0,0]),
            physicsClientId=self.client)


# ══════════════════════════════════════════════════════════════════════════════
#  BALL
# ══════════════════════════════════════════════════════════════════════════════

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
            rgbaColor=[1,0.5,0.1,1],
            physicsClientId=self.client)
        self.body = p.createMultiBody(
            baseMass=0.6, baseCollisionShapeIndex=shape,
            baseVisualShapeIndex=vis,
            basePosition=[3.5, 0, 1.5],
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

    def shoot(self, from_pos, aim_offset_y=0.0):
        dx = RIM_X - from_pos[0]
        dy = 0 - from_pos[1] + aim_offset_y
        dz = RIM_HEIGHT + 0.1 - from_pos[2]
        dist = math.sqrt(dx*dx + dy*dy + dz*dz)
        speed = 7.5 + dist * 0.15
        vx = dx / dist * speed
        vy = dy / dist * speed
        vz = dz / dist * speed + 1.5
        p.resetBasePositionAndOrientation(
            self.body,
            [from_pos[0]+0.2, from_pos[1], from_pos[2]+0.8],
            [0,0,0,1],
            physicsClientId=self.client)
        p.resetBaseVelocity(
            self.body, [vx, vy, vz], [0,0,0],
            physicsClientId=self.client)


# ══════════════════════════════════════════════════════════════════════════════
#  SCORE DETECTOR
# ══════════════════════════════════════════════════════════════════════════════

class ScoreDetector:
    def __init__(self, client):
        self.client   = client
        self.scores   = 0
        self.attempts = 0
        self._last_vel = [0,0,0]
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
        dist_to_rim = math.sqrt((bx-rim_x)**2 + (by-rim_y)**2 + (bz-rim_z)**2)

        if dist_to_rim < 0.35 and bz < rim_z + 0.15 and bz > rim_z - 0.15:
            if vz < 0 and self._last_vel[2] > 0:
                if abs(vx) < 0.5 and abs(vy) < 0.5:
                    self.scores += 1
                    self._cooldown = 90
                    return "score"

        if bz < 0.3 and abs(vz) < 0.1 and abs(vx) < 0.2 and abs(vy) < 0.2:
            if self.attempts > 0:
                self._cooldown = 90
                return "miss"

        self._last_vel = list(ball_vel)
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  ROBOT
# ══════════════════════════════════════════════════════════════════════════════

class BasketballRobot:
    WALK_SPEED = 2.0   # metres per second (direct position update)
    TURN_SPEED = 2.5   # radians per second

    def __init__(self, client, start_pos=(0, 0, 0.8)):
        self.client = client
        self.robot = None
        self.state = "idle"
        self._anim_timer = 0
        self._shoot_phase = 0
        self._build(start_pos)

    def _build(self, pos):
        shape = p.createCollisionShape(
            p.GEOM_CAPSULE, radius=0.25, height=0.6,
            physicsClientId=self.client)
        vis = p.createVisualShape(
            p.GEOM_CAPSULE, radius=0.25, length=0.6,
            rgbaColor=[0.2,0.5,1,1],
            physicsClientId=self.client)
        self.robot = p.createMultiBody(
            baseMass=5.0, baseCollisionShapeIndex=shape,
            baseVisualShapeIndex=vis,
            basePosition=pos,
            physicsClientId=self.client)
        p.changeDynamics(self.robot, -1, lateralFriction=1.0,
                         physicsClientId=self.client)

    def get_position(self):
        return p.getBasePositionAndOrientation(self.robot, physicsClientId=self.client)

    def face_hoop(self):
        rpos, orn = self.get_position()
        yaw = math.atan2(RIM_X - rpos[0], 0 - rpos[1])
        quat = p.getQuaternionFromEuler([0, 0, yaw])
        p.resetBasePositionAndOrientation(
            self.robot, rpos, quat, physicsClientId=self.client)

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

        dt = 1/60  # fixed timestep
        rpos, orn = self.get_position()
        yaw = p.getEulerFromQuaternion(orn)[2]

        if self.state == "walk_forward":
            # Move directly in facing direction
            nx = rpos[0] + math.cos(yaw) * self.WALK_SPEED * dt
            ny = rpos[1] + math.sin(yaw) * self.WALK_SPEED * dt
            p.resetBasePositionAndOrientation(
                self.robot, [nx, ny, rpos[2]], orn, physicsClientId=self.client)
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
            pass


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN SIM
# ══════════════════════════════════════════════════════════════════════════════

class JARVISBasketballSim:
    def __init__(self, gui=True):
        self.client = p.connect(p.GUI if gui else p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.loadURDF("plane.urdf", physicsClientId=self.client)

        self.hoop = HoopBuilder(self.client)
        self.hoop.build()
        self.ball = Basketball(self.client)
        self.robot = BasketballRobot(self.client, start_pos=(0, 0, 0.8))
        self.detector = ScoreDetector(self.client)
        self.detector.sim = self
        self.auto = AutonomousPlayer(self)

        self._running = True
        self._manual = False
        self._score_text = None
        self._mode_text = None

        # HUD
        self._score_text = p.addUserDebugText(
            "SCORE: 0 / 0  (0%)",
            [RIM_X-1.5, 0, RIM_HEIGHT+1.5],
            textColorRGB=[1,1,0], textSize=2,
            physicsClientId=self.client)
        self._mode_text = p.addUserDebugText(
            "AUTO", [-8, 0, 3],
            textColorRGB=[0.5,1,0.5], textSize=1.5,
            physicsClientId=self.client)

    def start(self):
        self.auto.enable("auto")

    def stop(self):
        self._running = False
        p.disconnect(self.client)

    def command(self, cmd: str) -> str:
        cmd = cmd.lower().strip()
        if not cmd:
            return ""

        # Voice-relaxed matching
        if any(w in cmd for w in ["practice", "drill", "work on"]):
            self.auto.enable("practice")
            self._manual = False
            speak("Practice mode. Working every spot on the court.")
            return "ok"
        if any(w in cmd for w in ["free throw", "from the line", "free throw line"]):
            self.auto.enable("free throw")
            self._manual = False
            speak("Free throw mode. Grinding from the line.")
            return "ok"
        if any(w in cmd for w in ["layup", "drive", "drive to basket"]):
            self.auto.enable("layup")
            self._manual = False
            speak("Layup mode. Driving to the basket.")
            return "ok"
        if any(w in cmd for w in ["auto", "resume", "play on your own", "your turn"]):
            self.auto.enable(self.auto.mode if self.auto.mode != "idle" else "auto")
            self._manual = False
            speak("Autonomous mode engaged.")
            return "ok"
        if any(w in cmd for w in ["manual", "my turn", "let me play", "pause"]):
            self._manual = True
            self.auto.disable()
            speak("Manual mode. Keyboard: W/S walk, A/D turn, SPACE shoot, Q quit.")
            return "ok"
        if any(w in cmd for w in ["shoot", "take a shot", "fire", "pull up"]):
            self._do_interrupt_shoot()
            return "ok"
        if any(w in cmd for w in ["score", "points", "how many", "what's the score"]):
            s, a = self.detector.scores, self.detector.attempts
            pct = s / max(1, a) * 100
            speak(f"{s} for {a} — {pct:.0f} percent from the field.")
            return "ok"
        if any(w in cmd for w in ["shot chart", "hot spots", "shoot best", "where do you shoot"]):
            self.auto.report_hot_spots()
            return "ok"
        if any(w in cmd for w in ["status", "where are you", "what are you doing"]):
            rpos, _ = self.robot.get_position()
            dist = math.sqrt((RIM_X-rpos[0])**2 + rpos[1]**2)
            mode = "manual" if self._manual else f"auto/{self.auto.mode}"
            state = self.auto.state if not self._manual else "manual"
            speak(f"{dist:.1f} metres from the hoop. Mode: {mode}. State: {state}. Score: {self.detector.scores} for {self.detector.attempts}.")
            return "ok"
        if any(w in cmd for w in ["reset ball", "new ball", "reset"]):
            rpos, _ = self.robot.get_position()
            self.ball.reset([rpos[0]-0.8, rpos[1], 0.5])
            speak("Ball reset.")
            return "ok"
        if any(w in cmd for w in ["face hoop", "turn around", "face basket"]):
            self.robot.face_hoop()
            self.robot.state = "idle"
            speak("Facing the hoop.")
            return "ok"
        if any(w in cmd for w in ["quit", "stop", "done", "enough", "exit"]):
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
        speak(random.choice(SHOOT_CALLOUTS))
        rc.start_shoot_animation()
        rpos, _ = rc.get_position()
        dist = math.sqrt((RIM_X-rpos[0])**2 + rpos[1]**2)
        diff = "easy" if dist < 3 else "medium" if dist < 5 else "hard" if dist < 7 else "legendary"
        error = {"easy": 0.03, "medium": 0.08, "hard": 0.15, "legendary": 0.25}.get(diff, 0.1)
        aim_y = random.gauss(0, error)
        self.ball.shoot(rpos, aim_offset_y=aim_y)
        self.detector.register_shot()
        time.sleep(2.0)
        if self.auto._enabled:
            self.auto.state = "pick_spot"

    def step(self, dt=1/60):
        # Physics
        p.stepSimulation(physicsClientId=self.client)

        # Manual keyboard control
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

        # Update robot animation
        self.robot.update()

        # Autonomous step
        if not self._manual:
            self.auto.step(dt)

        # Score detection
        result = self.detector.step()
        if result:
            self.auto.notify_result(result)
            if result == "score":
                speak(random.choice(SCORE_CALLOUTS))
            else:
                speak(random.choice(MISS_CALLOUTS))

        # Update HUD
        self._update_hud()

    def _update_hud(self):
        s, a = self.detector.scores, self.detector.attempts
        pct = s / max(1, a) * 100
        p.addUserDebugText(
            f"SCORE: {s} / {a}  ({pct:.0f}%)",
            [RIM_X-1.5, 0, RIM_HEIGHT+1.5],
            textColorRGB=[1,1,0], textSize=2,
            replaceItemUniqueId=self._score_text,
            physicsClientId=self.client,
        )
        mode_str = "MANUAL" if self._manual else f"AUTO — {self.auto.mode.upper()} — {self.auto.state}"
        p.addUserDebugText(
            mode_str, [-8, 0, 3],
            textColorRGB=[0.5, 1, 0.5] if not self._manual else [1, 0.6, 0.2],
            textSize=1.5,
            replaceItemUniqueId=self._mode_text,
            physicsClientId=self.client,
        )


# ══════════════════════════════════════════════════════════════════════════════
#  RELAX MODE RUNNER
# ══════════════════════════════════════════════════════════════════════════════

def run_relax_mode(display_dir: Path, cmd_file: Path, state_file: Path):
    """Run basketball sim in relax mode — reads commands from file, writes state."""
    sim = JARVISBasketballSim(gui=True)
    sim.start()

    # Write initial state
    state = {
        "activity": "basketball",
        "mode": "auto",
        "state": "pick_spot",
        "scores": 0,
        "attempts": 0,
        "percentage": 0,
        "gameOver": False,
    }
    state_file.write_text(json.dumps(state), encoding="utf-8")

    last_cmd = ""
    tick = 0

    try:
        while sim._running:
            sim.step()

            # Check for command file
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

            # Write state periodically
            tick += 1
            if tick % 30 == 0:
                s, a = sim.detector.scores, sim.detector.attempts
                pct = round(s / max(1, a) * 100)
                state = {
                    "activity": "basketball",
                    "mode": sim.auto.mode if not sim._manual else "manual",
                    "state": sim.auto.state if not sim._manual else "manual",
                    "scores": s,
                    "attempts": a,
                    "percentage": pct,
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
            "activity": "basketball",
            "mode": "done",
            "state": "done",
            "scores": sim.detector.scores,
            "attempts": sim.detector.attempts,
            "percentage": round(sim.detector.scores / max(1, sim.detector.attempts) * 100),
            "gameOver": True,
        }
        try:
            state_file.write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass
        sim.stop()


# ══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

def main():
    print("=" * 60)
    print("  JARVIS Basketball Simulation v3 — Autonomous Player")
    print("=" * 60)
    print("\nJARVIS plays on his own by default.")
    print("\nCommands:")
    print("  practice / free throw / layup / auto")
    print("  shoot / manual / resume / score / shot chart")
    print("  status / reset ball / face hoop / quit")

    sim = JARVISBasketballSim(gui=True)
    sim.start()
    time.sleep(2.0)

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
    # Check if launched from relax mode (with args)
    if len(sys.argv) >= 4:
        display_dir = Path(sys.argv[1])
        cmd_file    = Path(sys.argv[2])
        state_file  = Path(sys.argv[3])
        run_relax_mode(display_dir, cmd_file, state_file)
    else:
        main()
