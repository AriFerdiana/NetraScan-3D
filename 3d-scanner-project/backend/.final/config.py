import cv2
import cv2.aruco as aruco

# --- PENGATURAN PAPAN CHARUCO ---
# Ganti angka ini sesuai hasil pengukuran penggaris Anda (dalam meter)
SQUARE_LENGTH = 0.039  # 4 cm
MARKER_LENGTH = 0.019  # 2 cm

# Dictionary ArUco (Harus sama dengan yang di-generate)
ARUCO_DICT = aruco.getPredefinedDictionary(aruco.DICT_6X6_250)
BOARD_SIZE = (5, 7) # Jumlah kotak (lebar x tinggi)

# --- PENGATURAN KAMERA ---
CAMERA_INDEX = 0  # 0 untuk webcam laptop, 1 untuk USB webcam eksternal
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720

# --- PENGATURAN LASER (CHANNEL DIFFERENCE) ---
# Ambang batas deteksi laser (0-255)
# Naikkan jika lampu ruangan terlalu terang
LASER_THRESHOLD = 30

