"""
===============================================================
  PiScanner Agent — Raspberry Pi Zero Hardware Controller
  Proper AccelStepper-style trapezoidal motion profile
===============================================================
"""

import time
import threading
import math
import cv2
from flask import Flask, Response, jsonify, request

try:
    import RPi.GPIO as GPIO
    PI_AVAILABLE = True
except ImportError:
    PI_AVAILABLE = False
    print("⚠️  RPi.GPIO not found — running in SIMULATION mode")

app = Flask(__name__)

# ================= PIN CONFIG (BCM) =================
DIR_PIN   = 14
STEP_PIN  = 15
EN_PIN    = 18
RELAY_PIN = 17

# ================= MOTOR CONFIG =================
MICROSTEPS    = 8
FULL_STEPS    = 200
STEPS_PER_REV = FULL_STEPS * MICROSTEPS  # 1600
GEAR_RATIO    = 20.0 / 7.0
# Jika 4571 steps hanya 180 derajat, kemungkinan Microstepping adalah 16 atau Gear Ratio berbeda.
# Kita set default ke 9142 (4571 * 2) untuk menguji 360 derajat.
TURNTABLE_STEPS_PER_REV = 9142 

# ================= SPEED PROFILES =================
# Diturunkan dari ESP32 — tapi di-cap agar realistis untuk Pi Zero + Python
# Pi Zero dengan Python GPIO max ~1500-2000 steps/s
SPEED_PROFILES = [
    {"name": "Scan Fast",   "speed": 1500.0, "accel": 800.0},
    {"name": "Scan Medium", "speed": 1000.0, "accel": 500.0},
    {"name": "Scan Slow",   "speed":  600.0, "accel": 300.0},
    {"name": "Jog Fast",    "speed": 1200.0, "accel": 600.0},
    {"name": "Jog Slow",    "speed":  800.0, "accel": 400.0},
    {"name": "Homing",      "speed":  400.0, "accel": 200.0},
]
DEFAULT_PROFILE = 1

# ================= STATE =================
motor_enabled       = False
is_moving           = False
current_position    = 0
current_profile_idx = DEFAULT_PROFILE
camera_buffer       = None
camera_preview      = None  # Pre-encoded bytes for stream
camera_running      = False
camera_lock         = threading.Lock()


# ================= GPIO SETUP =================
def setup_gpio():
    if not PI_AVAILABLE:
        return
    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)
    for pin in [DIR_PIN, STEP_PIN, EN_PIN, RELAY_PIN]:
        GPIO.setup(pin, GPIO.OUT)
    GPIO.output(EN_PIN, GPIO.HIGH)    # Disable motor
    GPIO.output(RELAY_PIN, GPIO.LOW)  # Relay OFF -> Laser ON


# ================= RELAY =================
def relay_on():
    """Relay ON (HIGH) -> NC disconnect -> Laser OFF"""
    if PI_AVAILABLE:
        GPIO.output(RELAY_PIN, GPIO.HIGH)

def relay_off():
    """Relay OFF (LOW) -> NC connect -> Laser ON"""
    if PI_AVAILABLE:
        GPIO.output(RELAY_PIN, GPIO.LOW)


# ================= ACCELSTEPPER-STYLE MOTOR =================
def move_motor(steps):
    """
    Trapezoidal motion profile — sama seperti AccelStepper di ESP32.
    
    Algoritma David Austin:
      c0 = 0.676 * sqrt(2.0 / accel)
      cn = cn-1 - (2 * cn-1) / (4*n + 1)
    
    Ini menghasilkan ramp-up dan ramp-down yang sangat halus.
    """
    global current_position, is_moving

    if steps == 0:
        return

    profile = SPEED_PROFILES[current_profile_idx]
    max_speed = profile["speed"]
    accel     = profile["accel"]

    direction = 1 if steps > 0 else -1
    total_steps = abs(steps)

    # Enable motor
    if PI_AVAILABLE:
        GPIO.output(EN_PIN, GPIO.LOW)
        GPIO.output(DIR_PIN, GPIO.LOW if direction > 0 else GPIO.HIGH)
        time.sleep(0.001)  # DIR setup time

    is_moving = True

    # --- Pre-compute trapezoidal profile ---
    # Minimum delay (at max speed)
    min_delay = 1.0 / max_speed

    # Initial delay (first step) — David Austin formula
    # c0 = 0.676 * sqrt(2/accel)
    c0 = 0.676 * math.sqrt(2.0 / accel)

    # How many steps to reach max_speed?
    # v = a * t, and after n steps: v = sqrt(2 * a * n)
    # So n = v^2 / (2*a)
    accel_steps = int((max_speed * max_speed) / (2.0 * accel))

    # If total distance is too short to fully accelerate+decelerate,
    # the apex speed will be lower than max_speed
    if accel_steps > total_steps // 2:
        accel_steps = total_steps // 2

    decel_start = total_steps - accel_steps

    # Current step interval
    step_delay = c0
    accel_step_n = 0  # step counter for acceleration formula

    for i in range(total_steps):
        if not is_moving:
            break

        # --- Execute one step pulse ---
        if PI_AVAILABLE:
            GPIO.output(STEP_PIN, GPIO.HIGH)
            time.sleep(step_delay * 0.5)
            GPIO.output(STEP_PIN, GPIO.LOW)
            time.sleep(step_delay * 0.5)
        else:
            time.sleep(step_delay)

        current_position += direction

        # --- Update step_delay using AccelStepper formula ---
        if i < accel_steps:
            # Accelerating: cn = cn-1 - (2*cn-1) / (4*n + 1)
            accel_step_n += 1
            step_delay = step_delay - (2.0 * step_delay) / (4.0 * accel_step_n + 1.0)
            if step_delay < min_delay:
                step_delay = min_delay

        elif i >= decel_start:
            # Decelerating: reverse of acceleration
            accel_step_n -= 1
            if accel_step_n < 1:
                accel_step_n = 1
            step_delay = step_delay + (2.0 * step_delay) / (4.0 * accel_step_n + 1.0)

        # else: constant speed — step_delay stays the same

    is_moving = False


# ================= CAMERA =================
def start_camera():
    global camera_buffer, camera_running
    print("[CAMERA] Initializing...")
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 15)

    if not cap.isOpened():
        print("[CAMERA] ❌ Failed to open!")
        return

    camera_running = True
    print("[CAMERA] ✅ Running")
    while camera_running:
        ret, frame = cap.read()
        if ret:
            # Pre-encode for stream to save CPU in the request handler
            _, jpeg_preview = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 40])
            with camera_lock:
                camera_buffer = frame.copy()
                camera_preview = jpeg_preview.tobytes()
        time.sleep(0.01)
    cap.release()


# ================= VIDEO STREAM =================
@app.route('/video_feed')
def video_feed():
    def gen():
        while True:
            with camera_lock:
                if camera_preview is None:
                    time.sleep(0.1)
                    continue
                frame_bytes = camera_preview
            
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n'
                   + frame_bytes + b'\r\n')
            time.sleep(0.05)
    return Response(gen(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


# ================= API ENDPOINTS =================
@app.route('/api/status')
def api_status():
    return jsonify({
        "success": True,
        "current_position": current_position,
        "is_moving": is_moving,
        "camera_active": camera_buffer is not None,
        "motor_enabled": motor_enabled,
        "speed_profile": SPEED_PROFILES[current_profile_idx]["name"],
        "turntable_steps_per_rev": TURNTABLE_STEPS_PER_REV
    })


@app.route('/api/motor/move', methods=['POST'])
def api_move():
    global current_profile_idx
    data = request.json
    steps   = data.get('steps', 0)
    profile = data.get('profile', current_profile_idx)
    current_profile_idx = profile
    threading.Thread(target=move_motor, args=(steps,), daemon=True).start()
    return jsonify({"success": True})


@app.route('/api/relay/<state>', methods=['POST'])
def api_relay(state):
    if state == 'on':
        relay_on()   # Laser OFF
    else:
        relay_off()  # Laser ON
    return jsonify({"success": True})


@app.route('/api/camera/capture')
def api_capture():
    with camera_lock:
        if camera_buffer is None:
            return jsonify({"success": False, "error": "No frame"}), 500
        ret, jpeg = cv2.imencode('.jpg', camera_buffer,
                                 [cv2.IMWRITE_JPEG_QUALITY, 95])
    if ret:
        return Response(jpeg.tobytes(), mimetype='image/jpeg')
    return jsonify({"success": False}), 500

@app.route('/api/config/rotation', methods=['POST'])
def api_config_rotation():
    global TURNTABLE_STEPS_PER_REV
    data = request.json
    steps = data.get('steps_per_rev', TURNTABLE_STEPS_PER_REV)
    TURNTABLE_STEPS_PER_REV = int(steps)
    return jsonify({"success": True, "new_steps": TURNTABLE_STEPS_PER_REV})

# ================= MAIN =================
if __name__ == "__main__":
    setup_gpio()

    # Camera thread
    cam_thread = threading.Thread(target=start_camera, daemon=True)
    cam_thread.start()

    print("=" * 50)
    print("  PISCANNER AGENT v2.0")
    print("  AccelStepper-style smooth motion")
    print("  Listening on 0.0.0.0:5000")
    print("=" * 50)

    app.run(host='0.0.0.0', port=5000, debug=False)
