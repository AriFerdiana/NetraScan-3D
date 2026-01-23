import cv2
import cv2.aruco as aruco

# --- Konfigurasi Papan ---
aruco_dict = aruco.getPredefinedDictionary(aruco.DICT_6X6_250)

# 5x7 kotak. Kotak=4cm (0.04m), Marker=2cm (0.02m)
# Total fisik papan nanti = 20cm x 28cm (Pas di A4)
board = aruco.CharucoBoard((5, 7), 0.04, 0.02, aruco_dict)

# --- Generate Gambar Ukuran A4 (300 DPI) ---
# A4 portrait @ 300 DPI itu sekitar 2480 x 3508 pixel
width_pixel = 2480
height_pixel = 3508

# Margin (dalam pixel) agar tidak terlalu mepet pinggir kertas
margin_pixel = 100 

# generateImage akan menyesuaikan papan agar muat dalam resolusi ini
# sambil mempertahankan rasio aspek papannya.
img = board.generateImage((width_pixel, height_pixel), marginSize=margin_pixel)

# Simpan
cv2.imwrite("charuco_board_A4_300dpi.png", img)
print("Gambar 'charuco_board_A4_300dpi.png' siap dicetak di kertas A4!")