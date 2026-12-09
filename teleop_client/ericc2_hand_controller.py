import json
import math
import os
import socket
import urllib.request
import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

UDP_IP = "172.28.149.236"
UDP_PORT = 5005
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand_landmarker.task")
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"

if not os.path.exists(MODEL_PATH):
    print("Downloading hand_landmarker.task model (~7.5 MB)...")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    print("Model downloaded.")

base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
options = vision.HandLandmarkerOptions(
    base_options=base_options,
    running_mode=vision.RunningMode.IMAGE,
    num_hands=1,
    min_hand_detection_confidence=0.6,
    min_hand_presence_confidence=0.6,
    min_tracking_confidence=0.6,
)
detector = vision.HandLandmarker.create_from_options(options)

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
]

LIMITS = [
    (-2.3562, 2.3562),  # joint_1
    (-1.5708, 0.7505),  # joint_2
    (-1.5708, 0.7854),  # joint_3
    (-1.5708, 1.5708),  # joint_4
    (-3.1416, 3.1416),  # joint_5
]

smoothed_joints = [0.0, 0.35, 0.25, 0.55, 0.0]
ALPHA = 0.25


def map_range(val, in_min, in_max, out_min, out_max):
    val = max(in_min, min(in_max, val))
    return out_min + (val - in_min) * (out_max - out_min) / (in_max - in_min)


def draw_hand(frame, landmarks):
    h, w, _ = frame.shape
    pts = [(int(lm.x * w), int(lm.y * h)) for lm in landmarks]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], (0, 220, 255), 2)
    for x, y in pts:
        cv2.circle(frame, (x, y), 4, (255, 80, 0), -1)


cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
if not cap.isOpened():
    cap = cv2.VideoCapture(0)

# Capture at 640x480 (4:3) so it fits cleanly beside Gazebo without stretching
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

WINDOW_NAME = "ERICC 2 - OpenCV Hand Controller"
cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_AUTOSIZE)

print("Webcam opened! Press [R] to reset pose/cube, [Q] to quit.")

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        break

    frame = cv2.flip(frame, 1)
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = detector.detect(mp_image)

    grasp = 0
    status = "NO HAND (HOLDING POSE)"
    status_color = (0, 200, 255)

    if result.hand_landmarks:
        lm = result.hand_landmarks[0]
        draw_hand(frame, lm)

        pinch_dist = math.hypot(lm[4].x - lm[8].x, lm[4].y - lm[8].y)
        grasp = 1 if pinch_dist < 0.05 else 0
        status = "GRASPING (PINCH)" if grasp else "TRACKING ACTIVE"
        status_color = (0, 140, 255) if grasp else (0, 230, 80)

        cx = 0.5 * (lm[0].x + lm[9].x)
        cy = 0.5 * (lm[0].y + lm[9].y)
        hand_size = math.hypot(lm[9].x - lm[0].x, lm[9].y - lm[0].y)
        tip_dist = math.hypot(lm[12].x - lm[0].x, lm[12].y - lm[0].y)
        pitch_ratio = tip_dist / max(hand_size, 1e-4)
        roll_rad = math.atan2(lm[17].y - lm[5].y, lm[17].x - lm[5].x)

        targets = [
            map_range(cx, 0.15, 0.85, 1.4, -1.4),           # J1: Base Yaw
            map_range(cy, 0.15, 0.85, -0.6, 0.72),          # J2: Shoulder Pitch
            map_range(hand_size, 0.10, 0.30, -0.4, 0.75),   # J3: Elbow Pitch
            map_range(pitch_ratio, 1.1, 2.1, 1.2, -0.5),    # J4: Wrist Pitch
            max(-3.14, min(3.14, roll_rad * 1.5)),          # J5: Camera Roll
        ]

        for i in range(5):
            lo, hi = LIMITS[i]
            clamped = max(lo, min(hi, targets[i]))
            smoothed_joints[i] = (1.0 - ALPHA) * smoothed_joints[i] + ALPHA * clamped

        payload = {"joints": [round(j, 4) for j in smoothed_joints], "grasp": grasp}
        sock.sendto(json.dumps(payload).encode("utf-8"), (UDP_IP, UDP_PORT))

    # Compact semi-transparent HUD (330x116 px)
    hud_overlay = frame.copy()
    cv2.rectangle(hud_overlay, (10, 10), (340, 126), (20, 20, 25), -1)
    cv2.addWeighted(hud_overlay, 0.55, frame, 0.45, 0, frame)

    deg = [math.degrees(j) for j in smoothed_joints]
    cv2.putText(frame, f"STATUS: {status}", (18, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.46, status_color, 1, cv2.LINE_AA)
    cv2.putText(frame, f"J1 Base: {deg[0]:+6.1f} deg | J2 Shld: {deg[1]:+6.1f} deg", (18, 54), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (235, 235, 235), 1, cv2.LINE_AA)
    cv2.putText(frame, f"J3 Elbw: {deg[2]:+6.1f} deg | J4 Wrst: {deg[3]:+6.1f} deg", (18, 76), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (235, 235, 235), 1, cv2.LINE_AA)
    cv2.putText(frame, f"J5 Cam Roll: {deg[4]:+6.1f} deg", (18, 98), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (100, 210, 255), 1, cv2.LINE_AA)
    cv2.putText(frame, "Pinch: Grasp/Lock | [R]: Reset | [Q]: Quit", (18, 118), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (180, 180, 180), 1, cv2.LINE_AA)

    cv2.imshow(WINDOW_NAME, frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("r"):
        smoothed_joints = [0.0, 0.35, 0.25, 0.55, 0.0]
        sock.sendto(json.dumps({"joints": smoothed_joints, "grasp": 0, "reset": True}).encode("utf-8"), (UDP_IP, UDP_PORT))
    elif key == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()[cite: 1]