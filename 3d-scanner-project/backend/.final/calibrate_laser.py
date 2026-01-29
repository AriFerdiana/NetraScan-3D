import cv2
import cv2.aruco as aruco
import numpy as np
import config
import os

# Load Kalibrasi Kamera Tahap 1
try:
    calib_data = np.load("data_kamera.npz")
    mtx = calib_data["mtx"]
    dist = calib_data["dist"]
    print("✅ Data kalibrasi kamera dimuat.")
except:
    print("❌ ERROR: File 'data_kamera.npz' tidak ada. Jalankan Tahap 1 dulu!")
    exit()

def get_laser_mask(frame):
    """Mendeteksi piksel laser (Metode Channel Difference)"""
    b, g, r = cv2.split(frame)
    diff = r.astype(float) - (g.astype(float) + b.astype(float)) / 2.0
    diff[diff < 0] = 0
    diff = diff.astype(np.uint8)
    _, mask = cv2.threshold(diff, config.LASER_THRESHOLD, 255, cv2.THRESH_BINARY)
    return mask

def ray_plane_intersection(ray_origin, ray_vector, plane_point, plane_normal):
    """Menghitung titik temu antara garis pandang kamera (ray) dan papan catur (plane)"""
    # Rumus intersep garis dan bidang
    denom = np.dot(ray_vector, plane_normal)
    if abs(denom) < 1e-6: return None # Garis sejajar bidang
    t = np.dot(plane_point - ray_origin, plane_normal) / denom
    return ray_origin + t * ray_vector

def calibrate_laser_plane():
    print("--- TAHAP 2: KALIBRASI BIDANG LASER ---")
    print("1. Pegang papan ChArUco.")
    print("2. Biarkan garis laser menimpa papan (harus terlihat di kamera).")
    print("3. Tekan 'C' untuk menangkap sampel (ambil 5-10 posisi berbeda).")
    print("   (Maju, mundur, miringkan papan agar laser memotong berbagai area).")
    print("4. Tekan 'Q' setelah selesai.")

    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(3, config.FRAME_WIDTH)
    cap.set(4, config.FRAME_HEIGHT)

    board = aruco.CharucoBoard(config.BOARD_SIZE, config.SQUARE_LENGTH, 
                               config.MARKER_LENGTH, config.ARUCO_DICT)

    laser_points_3d = [] # Kita akan mengumpulkan titik 3D laser di sini

    while True:
        ret, frame = cap.read()
        if not ret: break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        display = frame.copy()

        # 1. Deteksi Pose Papan (Kita butuh tahu posisi papan di 3D)
        corners, ids, _ = aruco.detectMarkers(gray, config.ARUCO_DICT)
        
        pose_found = False
        rvec, tvec = None, None

        if len(corners) > 0:
            ret_interp, charuco_corners, charuco_ids = aruco.interpolateCornersCharuco(
                corners, ids, gray, board
            )
            if charuco_corners is not None and len(charuco_corners) > 4:
                # Hitung pose papan (rvec, tvec)
                valid, rvec, tvec = aruco.estimatePoseCharucoBoard(
                    charuco_corners, charuco_ids, board, mtx, dist, None, None
                )
                if valid:
                    pose_found = True
                    # Gambar sumbu koordinat papan agar user tahu pose terdeteksi
                    cv2.drawFrameAxes(display, mtx, dist, rvec, tvec, 0.1)

        # 2. Deteksi Laser
        laser_mask = get_laser_mask(frame)
        
        # Tampilkan mask laser (Hijau) di layar
        display[laser_mask > 0] = [0, 255, 0]

        cv2.putText(display, f"Sampel 3D: {len(laser_points_3d)} titik", (20, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

        cv2.imshow("Kalibrasi Laser", display)
        key = cv2.waitKey(1)

        # 3. Logika Pengambilan Sampel
        if key == ord('c') or key == ord('C'):
            if pose_found:
                print("📸 Menghitung titik laser pada papan...")
                
                # Konversi Pose Papan ke Matriks Rotasi & Titik Bidang
                R_board, _ = cv2.Rodrigues(rvec)
                # Normal papan selalu sumbu Z (0,0,1) dalam koordinat lokalnya
                board_normal_cam = R_board @ np.array([0, 0, 1]) 
                board_point_cam = tvec.flatten()

                # Loop setiap piksel laser
                y_idxs, x_idxs = np.where(laser_mask > 0)
                
                # Agar cepat, ambil step (misal tiap 5 piksel)
                new_points = []
                for i in range(0, len(x_idxs), 5):
                    u, v = x_idxs[i], y_idxs[i]
                    
                    # Buat Ray dari Kamera
                    # Ubah pixel (u,v) ke normalized coordinates
                    uv_norm = cv2.undistortPoints(np.array([[[u, v]]], dtype=np.float32), mtx, dist, P=mtx)
                    u_n, v_n = uv_norm[0][0]
                    
                    # Vektor ray (dlm koordinat kamera)
                    ray_vector = np.array([(u_n - mtx[0,2])/mtx[0,0], (v_n - mtx[1,2])/mtx[1,1], 1.0])
                    ray_vector = ray_vector / np.linalg.norm(ray_vector) # Normalize
                    
                    # Cari titik potong ray dengan papan
                    p3d = ray_plane_intersection(np.array([0,0,0]), ray_vector, board_point_cam, board_normal_cam)
                    
                    if p3d is not None:
                        new_points.append(p3d)
                
                laser_points_3d.extend(new_points)
                print(f"   -> Dapat {len(new_points)} titik baru.")
            else:
                print("⚠️ Papan tidak terdeteksi! Pastikan garis biru/merah/hijau muncul di papan.")

        elif key == ord('q') or key == ord('Q'):
            break

    cap.release()
    cv2.destroyAllWindows()

 # 4. Fitting Plane (Optimized for Memory)
    if len(laser_points_3d) > 50:
        print("\n⏳ Menghitung persamaan bidang rata-rata...")
        points = np.array(laser_points_3d)
        
        # --- PERBAIKAN MEMORY ERROR DI SINI ---
        # Hitung Centroid
        centroid = np.mean(points, axis=0)
        
        # Geser titik ke pusat (Centering)
        centered = points - centroid
        
        # Hitung Covariance Matrix (Hanya berukuran 3x3, sangat ringan)
        # Rumus: (X^T * X)
        cov_matrix = np.dot(centered.T, centered)
        
        # Lakukan SVD pada matrix 3x3 (Bukan pada 200rb titik)
        u, s, vh = np.linalg.svd(cov_matrix)
        
        # Vektor normal adalah baris terakhir dari V transpose (eigenvector terkecil)
        normal = vh[2, :] 
        
        # Normalisasi vektor normal (agar panjangnya = 1)
        normal = normal / np.linalg.norm(normal)
        # --------------------------------------
        
        # Persamaan bidang: ax + by + cz + d = 0
        # d = -dot(normal, centroid)
        d = -np.dot(normal, centroid)
        
        plane_equation = np.array([normal[0], normal[1], normal[2], d])
        
        print(f"✅ Plane Equation: {plane_equation}")
        np.savez("data_laser.npz", plane=plane_equation)
        print("💾 Disimpan ke 'data_laser.npz'")
        print("👉 Siap lanjut ke TAHAP 3 (Scanning Objek!)")
    else:
        print("❌ Data titik terlalu sedikit. Kalibrasi batal.")

if __name__ == "__main__":
    calibrate_laser_plane()