"""
J.A.R.V.I.S. Basketball Court Simulation
PyBullet — Full humanoid robot on a futuristic NBA court
G:/Python Projects/J.A.R.V.I.S/jarvis_basketball.py
"""

import pybullet as p
import pybullet_data
import math
import time
import numpy as np


# ─────────────────────────────────────────────
#  COLOUR PALETTE  (futuristic lab / holographic)
# ─────────────────────────────────────────────
C_COURT_FLOOR   = [0.04, 0.06, 0.12, 1.0]   # deep navy
C_COURT_LINES   = [0.0,  0.85, 1.0,  1.0]   # electric cyan
C_THREE_ARC     = [0.4,  0.0,  1.0,  1.0]   # neon violet
C_KEY           = [0.0,  1.0,  0.6,  0.7]   # holographic teal
C_POLE          = [0.55, 0.65, 0.75, 1.0]   # brushed titanium
C_BOARD         = [0.15, 0.75, 1.0,  0.35]  # glass blue
C_HOOP          = [0.0,  0.9,  1.0,  1.0]   # neon cyan ring
C_BALL          = [0.0,  0.8,  1.0,  1.0]   # holographic ball
C_ROBOT_BODY    = [0.1,  0.6,  0.9,  1.0]   # arc-reactor blue
C_ROBOT_JOINT   = [0.05, 0.85, 0.95, 1.0]   # bright joint cyan
C_ROBOT_HEAD    = [0.15, 0.65, 1.0,  1.0]   # helm blue


# ─────────────────────────────────────────────
#  SCENE INIT
# ─────────────────────────────────────────────
def init_scene():
    p.connect(p.GUI)
    p.setAdditionalSearchPath(pybullet_data.getDataPath())
    p.setGravity(0, 0, -9.8)
    p.setRealTimeSimulation(1)
    p.resetDebugVisualizerCamera(
        cameraDistance=14,
        cameraYaw=30,
        cameraPitch=-22,
        cameraTargetPosition=[0, 0, 1.5]
    )
    # Dark background — lab aesthetic
    p.configureDebugVisualizer(p.COV_ENABLE_RGB_BUFFER_PREVIEW, 0)
    p.configureDebugVisualizer(p.COV_ENABLE_SHADOWS, 1)
    p.configureDebugVisualizer(p.COV_ENABLE_MOUSE_PICKING, 0)
    p.configureDebugVisualizer(p.COV_ENABLE_GUI, 0)


# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────
def make_box(pos, half, color, mass=0, orn=None):
    col = p.createCollisionShape(p.GEOM_BOX, halfExtents=half)
    vis = p.createVisualShape(p.GEOM_BOX, halfExtents=half, rgbaColor=color)
    orn = orn or [0, 0, 0, 1]
    return p.createMultiBody(mass, col, vis, pos, orn)


def make_cyl(pos, radius, height, color, mass=0, orn=None):
    col = p.createCollisionShape(p.GEOM_CYLINDER, radius=radius, height=height)
    vis = p.createVisualShape(p.GEOM_CYLINDER, radius=radius, length=height,
                              rgbaColor=color)
    orn = orn or [0, 0, 0, 1]
    return p.createMultiBody(mass, col, vis, pos, orn)


def make_sphere(pos, radius, color, mass=0):
    col = p.createCollisionShape(p.GEOM_SPHERE, radius=radius)
    vis = p.createVisualShape(p.GEOM_SPHERE, radius=radius, rgbaColor=color)
    return p.createMultiBody(mass, col, vis, pos)


def circle_dots(cx, cy, z, radius, n=40, dot_r=0.04, color=None):
    """Ring of spheres to approximate a circle outline."""
    color = color or C_COURT_LINES
    for i in range(n):
        a = 2 * math.pi * i / n
        x = cx + radius * math.cos(a)
        y = cy + radius * math.sin(a)
        make_sphere([x, y, z], dot_r, color)


def arc_dots(cx, cy, z, radius, a_start, a_end, n=36, dot_r=0.04, color=None):
    """Partial arc of spheres."""
    color = color or C_THREE_ARC
    for i in range(n):
        a = a_start + (a_end - a_start) * i / (n - 1)
        x = cx + radius * math.cos(a)
        y = cy + radius * math.sin(a)
        make_sphere([x, y, z], dot_r, color)


# ─────────────────────────────────────────────
#  COURT  (NBA: 28.65m × 15.24m)
# ─────────────────────────────────────────────
class BasketballCourt:
    def __init__(self):
        self._build()

    def _build(self):
        # --- Floor ---
        make_box([0, 0, -0.08], [14.325, 7.62, 0.08], C_COURT_FLOOR)

        # Subtle glow edge strips
        for side in [-1, 1]:
            make_box([0, side * 7.62, -0.01], [14.325, 0.04, 0.01], C_COURT_LINES)
            make_box([side * 14.325, 0, -0.01], [0.04, 7.62, 0.01], C_COURT_LINES)

        # --- Center line ---
        make_box([0, 0, 0.001], [0.03, 7.62, 0.001], C_COURT_LINES)

        # --- Center circles ---
        circle_dots(0, 0, 0.005, 1.8, n=48, color=C_COURT_LINES)
        circle_dots(0, 0, 0.005, 0.6, n=20, color=C_COURT_LINES)

        # --- Both ends ---
        for side, yaw_deg in [(-1, 0), (1, 180)]:
            self._build_key(side)
            self._build_three_arc(side)

        # --- Free-throw semicircles ---
        for side in [-1, 1]:
            base_x = side * 8.325
            if side == -1:
                arc_dots(base_x, 0, 0.005, 1.8, math.pi/2, 3*math.pi/2,
                         n=24, color=C_KEY)
            else:
                arc_dots(base_x, 0, 0.005, 1.8, -math.pi/2, math.pi/2,
                         n=24, color=C_KEY)

    def _build_key(self, side):
        bx = side * 13.325  # baseline x
        lx = side * 11.125  # lane/free-throw line x
        hw = 0.03           # line half-width

        # Lane side lines
        for y_sign in [-1, 1]:
            make_box([(bx + lx) / 2, y_sign * 2.44, 0.001],
                     [abs(bx - lx) / 2, hw, 0.001], C_KEY)
        # Free-throw line
        make_box([lx, 0, 0.001], [hw, 2.44, 0.001], C_KEY)
        # Baseline extension
        make_box([bx, 0, 0.001], [hw, 2.44, 0.001], C_COURT_LINES)

    def _build_three_arc(self, side):
        # Corner lines (straight sections each side)
        corner_x = side * 13.325
        for y_sign in [-1, 1]:
            # Straight corner segment
            make_box([corner_x - side * 3.0, y_sign * 6.6, 0.001],
                     [3.0, 0.03, 0.001], C_THREE_ARC)

        # Arc portion (only outside the corners)
        cx = side * 13.325
        if side == -1:
            arc_dots(cx, 0, 0.005, 6.75,
                     math.pi - math.asin(6.6/6.75),
                     math.pi + math.asin(6.6/6.75),
                     n=48, color=C_THREE_ARC)
        else:
            arc_dots(cx, 0, 0.005, 6.75,
                     -math.asin(6.6/6.75),
                     math.asin(6.6/6.75),
                     n=48, color=C_THREE_ARC)


# ─────────────────────────────────────────────
#  HOOP ASSEMBLY
# ─────────────────────────────────────────────
class Hoop:
    def __init__(self, x_pos, facing=1):
        """
        x_pos  : base of pole on the floor
        facing : +1 = pole is at negative-x end, hoop extends toward +x
                 -1 = opposite
        """
        self.x = x_pos
        self.facing = facing
        self._build()

    def _build(self):
        f = self.facing
        x = self.x

        # ── Pole ──────────────────────────────
        make_cyl([x, 0, 1.6], 0.06, 3.2, C_POLE)

        # Glow ring around pole base
        make_cyl([x, 0, 0.04], 0.12, 0.08, C_HOOP)

        # ── Support arm (horizontal) ──────────
        arm_len = 1.2
        arm_cx = x + f * (arm_len / 2)
        make_box([arm_cx, 0, 3.0], [arm_len / 2, 0.04, 0.04], C_POLE)

        # ── Backboard ─────────────────────────
        board_x = x + f * 1.35
        make_box([board_x, 0, 3.12], [0.04, 0.915, 0.535], C_BOARD)

        # Shooter's square on board
        sq_x = board_x + f * 0.045
        for sy in [-0.225, 0.225]:
            make_box([sq_x, sy, 3.15], [0.005, 0.01, 0.225], C_HOOP)
        for sz in [2.925, 3.375]:
            make_box([sq_x, 0, sz], [0.005, 0.225, 0.01], C_HOOP)

        # ── Hoop ring (polygon of capsules) ───
        hoop_x = x + f * 1.575
        hoop_z = 3.05
        hoop_r = 0.225
        n_seg = 16
        for i in range(n_seg):
            a1 = 2 * math.pi * i / n_seg
            a2 = 2 * math.pi * (i + 1) / n_seg
            mx = hoop_x + hoop_r * math.cos((a1 + a2) / 2)
            my = hoop_r * math.sin((a1 + a2) / 2)
            seg_len = 2 * hoop_r * math.sin(math.pi / n_seg)
            ang = (a1 + a2) / 2 + math.pi / 2
            orn = p.getQuaternionFromEuler([0, 0, ang])
            make_box([mx, my, hoop_z], [seg_len / 2, 0.012, 0.012], C_HOOP,
                     orn=list(orn))

        # ── Net (hanging cylinders) ───────────
        net_color = [0.0, 0.7, 0.9, 0.4]
        net_rings = 6
        for r in range(1, net_rings + 1):
            frac = r / net_rings
            radius = hoop_r * (1 - frac * 0.5)
            drop = 0.06 * r
            circle_dots(hoop_x, 0, hoop_z - drop, radius,
                        n=12, dot_r=0.015, color=net_color)

        # ── Glow halo under hoop ──────────────
        make_cyl([hoop_x, 0, hoop_z - 0.02], hoop_r + 0.05, 0.01,
                 [0.0, 0.9, 1.0, 0.15])


# ─────────────────────────────────────────────
#  BASKETBALL
# ─────────────────────────────────────────────
class Basketball:
    def __init__(self, pos=None):
        pos = pos or [0, 0, 4.0]
        self.body = make_sphere(pos, 0.12, C_BALL, mass=0.623)
        p.changeDynamics(self.body, -1,
                         restitution=0.76,
                         lateralFriction=0.6,
                         rollingFriction=0.005,
                         linearDamping=0.02,
                         angularDamping=0.02)

    def shoot(self, velocity):
        """velocity: [vx, vy, vz] — e.g. shoot([8, 0, 7])"""
        p.resetBaseVelocity(self.body, velocity, [0, 0, 0])

    def reset(self, pos=None):
        pos = pos or [0, 0, 4.0]
        p.resetBasePositionAndOrientation(
            self.body, pos, [0, 0, 0, 1])
        p.resetBaseVelocity(self.body, [0, 0, 0], [0, 0, 0])


# ─────────────────────────────────────────────
#  J.A.R.V.I.S. HUMANOID ROBOT
# ─────────────────────────────────────────────
class JarvisRobot:
    """
    Procedurally built humanoid using PyBullet multi-body links.
    Segments (all dimensions in metres):
      Head, neck, torso (upper + lower), pelvis
      Upper arms, forearms, hands (both sides)
      Thighs, shins, feet (both sides)
    All connected with revolute joints so you can animate them later.
    """

    def __init__(self, base_pos=None, base_orn=None):
        base_pos = base_pos or [2.0, 0.0, 0.0]
        base_orn = base_orn or p.getQuaternionFromEuler([0, 0, math.pi])
        self.body = self._build(base_pos, base_orn)
        self._add_glow_accents(base_pos)

    # ── Geometry helpers ──────────────────────
    def _box_shape(self, half, color):
        col = p.createCollisionShape(p.GEOM_BOX, halfExtents=half)
        vis = p.createVisualShape(p.GEOM_BOX, halfExtents=half, rgbaColor=color)
        return col, vis

    def _cyl_shape(self, r, h, color):
        col = p.createCollisionShape(p.GEOM_CYLINDER, radius=r, height=h)
        vis = p.createVisualShape(p.GEOM_CYLINDER, radius=r, length=h, rgbaColor=color)
        return col, vis

    def _sph_shape(self, r, color):
        col = p.createCollisionShape(p.GEOM_SPHERE, radius=r)
        vis = p.createVisualShape(p.GEOM_SPHERE, radius=r, rgbaColor=color)
        return col, vis

    def _build(self, base_pos, base_orn):
        # ── Base shape: pelvis ────────────────
        base_col, base_vis = self._box_shape([0.14, 0.1, 0.1], C_ROBOT_BODY)

        # ── Link definitions ──────────────────
        #  Each entry: (col, vis, mass, link_pos, link_orn, parent_frame_pos,
        #               parent_frame_orn, joint_type, joint_axis)
        FIXED  = p.JOINT_FIXED
        REVOLV = p.JOINT_REVOLUTE
        AX_X   = [1, 0, 0]
        AX_Y   = [0, 1, 0]
        AX_Z   = [0, 0, 1]
        I      = [0, 0, 0, 1]

        def box(h, c): return self._box_shape(h, c)
        def cyl(r, l, c): return self._cyl_shape(r, l, c)
        def sph(r, c): return self._sph_shape(r, c)

        links = []

        # ── Torso lower ───────────────────────
        c, v = box([0.13, 0.09, 0.13], C_ROBOT_BODY)
        links.append((c, v, 3.0,
                      [0, 0, 0.1], I,
                      [0, 0, 0.1], I,
                      FIXED, AX_Z))

        # ── Torso upper ───────────────────────
        c, v = box([0.15, 0.09, 0.15], C_ROBOT_BODY)
        links.append((c, v, 5.0,
                      [0, 0, 0.28], I,
                      [0, 0, 0.28], I,
                      FIXED, AX_Z))

        # ── Neck ─────────────────────────────
        c, v = cyl(0.04, 0.08, C_ROBOT_JOINT)
        links.append((c, v, 0.3,
                      [0, 0, 0.47], I,
                      [0, 0, 0.47], I,
                      FIXED, AX_Z))

        # ── Head ─────────────────────────────
        c, v = box([0.1, 0.09, 0.11], C_ROBOT_HEAD)
        links.append((c, v, 1.5,
                      [0, 0, 0.62], I,
                      [0, 0, 0.62], I,
                      REVOLV, AX_Y))

        # ── LEFT shoulder joint ───────────────
        c, v = sph(0.055, C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, 0.22, 0.40], I,
                      [0, 0.22, 0.40], I,
                      REVOLV, AX_X))

        # ── LEFT upper arm ────────────────────
        c, v = cyl(0.04, 0.24, C_ROBOT_BODY)
        lorn = list(p.getQuaternionFromEuler([math.pi/2, 0, 0]))
        links.append((c, v, 1.2,
                      [0, 0.34, 0.40], lorn,
                      [0, 0.22, 0.40], I,
                      FIXED, AX_Z))

        # ── LEFT elbow joint ──────────────────
        c, v = sph(0.04, C_ROBOT_JOINT)
        links.append((c, v, 0.3,
                      [0, 0.48, 0.40], I,
                      [0, 0.48, 0.40], I,
                      REVOLV, AX_X))

        # ── LEFT forearm ──────────────────────
        c, v = cyl(0.033, 0.22, C_ROBOT_BODY)
        links.append((c, v, 0.8,
                      [0, 0.60, 0.40], lorn,
                      [0, 0.48, 0.40], I,
                      FIXED, AX_Z))

        # ── LEFT hand ────────────────────────
        c, v = box([0.04, 0.05, 0.08], C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, 0.73, 0.40], I,
                      [0, 0.72, 0.40], I,
                      REVOLV, AX_X))

        # ── RIGHT shoulder joint ──────────────
        c, v = sph(0.055, C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, -0.22, 0.40], I,
                      [0, -0.22, 0.40], I,
                      REVOLV, AX_X))

        # ── RIGHT upper arm ───────────────────
        c, v = cyl(0.04, 0.24, C_ROBOT_BODY)
        rorn = list(p.getQuaternionFromEuler([-math.pi/2, 0, 0]))
        links.append((c, v, 1.2,
                      [0, -0.34, 0.40], rorn,
                      [0, -0.22, 0.40], I,
                      FIXED, AX_Z))

        # ── RIGHT elbow joint ─────────────────
        c, v = sph(0.04, C_ROBOT_JOINT)
        links.append((c, v, 0.3,
                      [0, -0.48, 0.40], I,
                      [0, -0.48, 0.40], I,
                      REVOLV, AX_X))

        # ── RIGHT forearm ─────────────────────
        c, v = cyl(0.033, 0.22, C_ROBOT_BODY)
        links.append((c, v, 0.8,
                      [0, -0.60, 0.40], rorn,
                      [0, -0.48, 0.40], I,
                      FIXED, AX_Z))

        # ── RIGHT hand ────────────────────────
        c, v = box([0.04, 0.05, 0.08], C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, -0.73, 0.40], I,
                      [0, -0.72, 0.40], I,
                      REVOLV, AX_X))

        # ── LEFT hip joint ────────────────────
        c, v = sph(0.055, C_ROBOT_JOINT)
        links.append((c, v, 0.5,
                      [0, 0.09, -0.12], I,
                      [0, 0.09, -0.12], I,
                      REVOLV, AX_X))

        # ── LEFT thigh ───────────────────────
        c, v = cyl(0.055, 0.38, C_ROBOT_BODY)
        links.append((c, v, 4.0,
                      [0, 0.09, -0.32], I,
                      [0, 0.09, -0.12], I,
                      FIXED, AX_Z))

        # ── LEFT knee joint ───────────────────
        c, v = sph(0.05, C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, 0.09, -0.52], I,
                      [0, 0.09, -0.52], I,
                      REVOLV, AX_X))

        # ── LEFT shin ────────────────────────
        c, v = cyl(0.042, 0.36, C_ROBOT_BODY)
        links.append((c, v, 2.0,
                      [0, 0.09, -0.70], I,
                      [0, 0.09, -0.52], I,
                      FIXED, AX_Z))

        # ── LEFT foot ────────────────────────
        c, v = box([0.14, 0.06, 0.04], C_ROBOT_BODY)
        links.append((c, v, 0.8,
                      [0.04, 0.09, -0.90], I,
                      [0, 0.09, -0.88], I,
                      REVOLV, AX_X))

        # ── RIGHT hip joint ───────────────────
        c, v = sph(0.055, C_ROBOT_JOINT)
        links.append((c, v, 0.5,
                      [0, -0.09, -0.12], I,
                      [0, -0.09, -0.12], I,
                      REVOLV, AX_X))

        # ── RIGHT thigh ──────────────────────
        c, v = cyl(0.055, 0.38, C_ROBOT_BODY)
        links.append((c, v, 4.0,
                      [0, -0.09, -0.32], I,
                      [0, -0.09, -0.12], I,
                      FIXED, AX_Z))

        # ── RIGHT knee joint ──────────────────
        c, v = sph(0.05, C_ROBOT_JOINT)
        links.append((c, v, 0.4,
                      [0, -0.09, -0.52], I,
                      [0, -0.09, -0.52], I,
                      REVOLV, AX_X))

        # ── RIGHT shin ───────────────────────
        c, v = cyl(0.042, 0.36, C_ROBOT_BODY)
        links.append((c, v, 2.0,
                      [0, -0.09, -0.70], I,
                      [0, -0.09, -0.52], I,
                      FIXED, AX_Z))

        # ── RIGHT foot ───────────────────────
        c, v = box([0.14, 0.06, 0.04], C_ROBOT_BODY)
        links.append((c, v, 0.8,
                      [0.04, -0.09, -0.90], I,
                      [0, -0.09, -0.88], I,
                      REVOLV, AX_X))

        # ── Assemble ─────────────────────────
        n = len(links)
        link_masses        = [l[2] for l in links]
        link_col_shapes    = [l[0] for l in links]
        link_vis_shapes    = [l[1] for l in links]
        link_positions     = [l[3] for l in links]
        link_orientations  = [l[4] for l in links]
        link_inertial_pos  = [[0,0,0]] * n
        link_inertial_orn  = [[0,0,0,1]] * n
        parent_indices     = [0] * n          # all children of base
        parent_frame_pos   = [l[5] for l in links]
        parent_frame_orn   = [l[6] for l in links]
        joint_types        = [l[7] for l in links]
        joint_axes         = [l[8] for l in links]

        body = p.createMultiBody(
            baseMass=2.0,
            baseCollisionShapeIndex=base_col,
            baseVisualShapeIndex=base_vis,
            basePosition=base_pos,
            baseOrientation=base_orn,
            linkMasses=link_masses,
            linkCollisionShapeIndices=link_col_shapes,
            linkVisualShapeIndices=link_vis_shapes,
            linkPositions=link_positions,
            linkOrientations=link_orientations,
            linkInertialFramePositions=link_inertial_pos,
            linkInertialFrameOrientations=link_inertial_orn,
            linkParentIndices=parent_indices,
            linkJointTypes=joint_types,
            linkJointAxis=joint_axes,
        )
        return body

    def _add_glow_accents(self, base_pos):
        """Extra decorative glow spheres on chest and visor."""
        bx, by, bz = base_pos
        # Arc-reactor chest glow
        make_sphere([bx, by, bz + 0.28], 0.04, [0.0, 1.0, 0.9, 0.9])
        # Visor strip
        make_box([bx, by, bz + 0.62], [0.09, 0.012, 0.015],
                 [0.0, 0.85, 1.0, 0.95])
        # Shoulder glow dots
        for ys in [0.22, -0.22]:
            make_sphere([bx, by + ys, bz + 0.40], 0.018, C_HOOP)
        # Knee glow dots
        for ys in [0.09, -0.09]:
            make_sphere([bx, by + ys, bz - 0.52], 0.02, C_HOOP)

    def raise_arms(self):
        """Rotate both arms upward (shoot pose) — call once."""
        n_joints = p.getNumJoints(self.body)
        for j in range(n_joints):
            info = p.getJointInfo(self.body, j)
            if info[2] == p.JOINT_REVOLUTE:
                p.resetJointState(self.body, j, 0)

    def set_joint(self, joint_index, angle_rad):
        p.resetJointState(self.body, joint_index, angle_rad)


# ─────────────────────────────────────────────
#  AMBIENT DECORATIONS  (lab floor grid)
# ─────────────────────────────────────────────
def add_lab_grid():
    grid_color = [0.0, 0.5, 0.8, 0.12]
    step = 2.0
    for i in range(-7, 8):
        # Longitudinal
        make_box([i * step, 0, -0.075], [0.015, 7.62, 0.005], grid_color)
        # Lateral
        make_box([0, i * step, -0.075], [14.325, 0.015, 0.005], grid_color)

    # Corner glow pylons
    for cx in [-13.5, 13.5]:
        for cy in [-7.0, 7.0]:
            make_cyl([cx, cy, 0.3], 0.04, 0.6, [0.0, 0.9, 1.0, 0.8])
            make_sphere([cx, cy, 0.62], 0.07, [0.0, 1.0, 0.9, 0.9])


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────
def main():
    init_scene()

    print("[JARVIS] Initialising lab environment...")
    add_lab_grid()

    print("[JARVIS] Building court...")
    court = BasketballCourt()

    print("[JARVIS] Installing hoops...")
    hoop_left  = Hoop(-13.8, facing= 1)
    hoop_right = Hoop( 13.8, facing=-1)

    print("[JARVIS] Spawning basketball...")
    ball = Basketball(pos=[0, 0, 5.0])

    print("[JARVIS] Assembling humanoid chassis...")
    jarvis = JarvisRobot(base_pos=[2.5, 0.0, 0.92])

    print("[JARVIS] Online. Standing by.")
    print()
    print("  Controls:")
    print("   SPACE  — shoot ball toward right hoop")
    print("   R      — reset ball to center")
    print("   A      — raise JARVIS arms")
    print("   Q      — quit")
    print()

    # ── Simple key polling loop ────────────────
    keys_prev = {}
    while True:
        keys = p.getKeyboardEvents()

        def pressed(k):
            return k in keys and keys[k] & p.KEY_WAS_TRIGGERED

        if pressed(ord('q')):
            break

        if pressed(ord(' ')):
            pos, _ = p.getBasePositionAndOrientation(ball.body)
            # Shoot toward right hoop from current ball position
            dx = 13.575 - pos[0]
            dz = 3.05 - pos[2] + 1.5   # loft
            t  = math.sqrt(2 * abs(dx) / 8) if dx != 0 else 1
            vx = dx / max(t, 0.5)
            vz = dz / max(t, 0.5) + 0.5 * 9.8 * t
            ball.shoot([vx, 0, vz])
            print(f"[JARVIS] Shot fired: vx={vx:.1f} vz={vz:.1f}")

        if pressed(ord('r')):
            ball.reset([0, 0, 5.0])
            print("[JARVIS] Ball reset.")

        if pressed(ord('a')):
            jarvis.raise_arms()
            print("[JARVIS] Arms raised.")

        p.stepSimulation()
        time.sleep(1. / 240.)

    p.disconnect()
    print("[JARVIS] Simulation terminated.")


if __name__ == "__main__":
    main()
