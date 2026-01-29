import cv2
import cv2.aruco as aruco
import numpy as np
import glob
import os
import config  # Memanggil file config.py

def run_calibration_stage1(folder_name="foto_kalibrasi"):
    print(f"--- MEMULAI TAHAP 1: KALIBRASI KAMERA ---")
    
    # 1. Cek Folder & File
    if not os.path.exists(folder_name):
        print(f"❌ Folder '{folder_name}' tidak ditemukan.")
        return

    # Cari gambar jpg/png
    images = []
    for ext in ['*.jpg', '*.jpeg', '*.png']:
        images.extend(glob.glob(os.path.join(folder_name, ext)))
    
    if not images:
        print(f"❌ Tidak ada foto di folder '{folder_name}'.")
        print("👉 Silakan ambil 20-25 foto papan ChArUco dan masukkan ke folder tersebut.")
        return

    print(f"📂 Memproses {len(images)} foto...")

    # 2. Setup Board
    board = aruco.CharucoBoard(config.BOARD_SIZE, config.SQUARE_LENGTH, 
                               config.MARKER_LENGTH, config.ARUCO_DICT)

    all_corners = []
    all_ids = []
    img_size = None
    valid_count = 0

    # 3. Deteksi Loop
    for fname in images:
        img = cv2.imread(fname)
        if img is None: continue

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        if img_size is None:
            img_size = gray.shape[::-1]

        # Deteksi Marker
        corners, ids, _ = aruco.detectMarkers(gray, config.ARUCO_DICT)

        if len(corners) > 0:
            # Interpolasi ChArUco
            ret, charuco_corners, charuco_ids = aruco.interpolateCornersCharuco(
                corners, ids, gray, board
            )
            
            # Validasi: Minimal 6 sudut terdeteksi
            if charuco_corners is not None and len(charuco_corners) > 6:
                all_corners.append(charuco_corners)
                all_ids.append(charuco_ids)
                valid_count += 1
                print(f"  [OK] {os.path.basename(fname)} - {len(charuco_corners)} sudut")
            else:
                print(f"  [SKIP] {os.path.basename(fname)} - Sudut tidak terbaca")
        else:
            print(f"  [SKIP] {os.path.basename(fname)} - Marker tidak ditemukan")

    # 4. Kalkulasi Matematika
    if valid_count > 10:
        print(f"\n⏳ Menghitung parameter kamera dari {valid_count} foto...")
        try:
            # Fungsi Inti Kalibrasi
            rms, mtx, dist, rvecs, tvecs = aruco.calibrateCameraCharuco(
                all_corners, all_ids, board, img_size, None, None
            )

            print("\n" + "="*40)
            print(f"✅ HASIL TAHAP 1")
            print(f"🎯 Reprojection Error: {rms:.4f}")
            print("="*40)

            if rms < 1.0:
                print("👍 BAGUS! Kamera sudah terkalibrasi dengan presisi.")
                # Simpan hasil untuk Tahap selanjutnya
                np.savez("data_kamera.npz", mtx=mtx, dist=dist)
                print("💾 File 'data_kamera.npz' berhasil disimpan.")
                print("👉 Anda siap lanjut ke TAHAP 2 (Setup & Scanning).")
            else:
                print("⚠️ ERROR MASIH TINGGI (> 1.0)")
                print("Saran Perbaikan:")
                print("1. Pastikan papan benar-benar datar (tempel di kaca/kardus).")
                print("2. Ambil foto ulang dengan sudut yang lebih miring/ekstrem.")
                print("3. Pastikan cahaya terang dan foto tidak blur.")

        except Exception as e:
            print(f"❌ Error perhitungan: {e}")
    else:
        print(f"\n❌ Data kurang! Hanya {valid_count} foto valid. Butuh minimal 15.")

if __name__ == "__main__":
    run_calibration_stage1()