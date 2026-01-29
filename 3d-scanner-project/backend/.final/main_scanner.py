import cv2
import numpy as np
import config
from point_cloud_manager import PointCloudManager
import os

# --- FUNGSI MATEMATIKA UTAMA ---
def get_laser_mask(frame):
    """Deteksi piksel laser dengan metode Channel Difference"""
    b, g, r = cv2.split(frame)
    diff = r.astype(float) - (g.astype(float) + b.astype(float)) / 2.0
    diff[diff < 0] = 0
    diff = diff.astype(np.uint8)
    _, mask = cv2.threshold(diff, config.LASER_THRESHOLD, 255, cv2.THRESH_BINARY)
    # Sedikit blur untuk mengurangi noise bintik-bintik
    mask = cv2.GaussianBlur(mask, (3, 3), 0)
    return mask

def intersect_ray_plane(ray_origin, ray_vector, plane_equation):
    """
    Menghitung titik temu garis pandang kamera (Ray) dengan bidang laser (Plane).
    Plane Equation: ax + by + cz + d = 0
    Normal (n) = [a, b, c]
    """
    normal = plane_equation[:3]
    d = plane_equation[3]
    
    # Rumus: t = -(normal . origin + d) / (normal . ray_vector)
    denom = np.dot(normal, ray_vector)
    
    # Cegah pembagian dengan nol (jika garis sejajar bidang)
    if abs(denom) < 1e-6:
        return None
        
    t = -(np.dot(normal, ray_origin) + d) / denom
    
    # Jika t < 0, berarti perpotongan ada di BELAKANG kamera (salah)
    if t < 0:
        return None
        
    # Titik temu = Origin + t * Vector
    point = ray_origin + t * ray_vector
    return point

def main():
    # 1. LOAD DATA KALIBRASI
    print("--- MEMUAT DATA KALIBRASI ---")
    try:
        cam_data = np.load("data_kamera.npz")
        mtx = cam_data["mtx"]
        dist = cam_data["dist"]
        print("✅ Data Kamera: OK")
        
        laser_data = np.load("data_laser.npz")
        plane_eq = laser_data["plane"]
        print(f"✅ Data Laser: OK (Plane: {plane_eq})")
        
    except Exception as e:
        print(f"❌ ERROR: Data kalibrasi tidak lengkap! ({e})")
        print("Pastikan Anda sudah menjalankan Tahap 1 dan Tahap 2.")
        return

    # 2. SETUP
    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(3, config.FRAME_WIDTH)
    cap.set(4, config.FRAME_HEIGHT)
    
    # Manager untuk simpan file PLY/OBJ
    pc_manager = PointCloudManager(folder="hasil_scan")
    
    accumulated_points = []
    scanning = False
    
    print("\n=== SIAP SCANNING ===")
    print("---------------------")
    print("Tekan [S] (Tahan) : Rekam data (sambil putar objek/gerakkan laser)")
    print("Tekan [C]         : Hapus data sementara")
    print("Tekan [W]         : SIMPAN hasil ke file (.ply/.obj)")
    print("Tekan [Q]         : Keluar")

    while True:
        ret, frame = cap.read()
        if not ret: break
        
        # A. Deteksi Laser
        mask = get_laser_mask(frame)
        
        # B. Tampilan Visual (Kamera + Masker Hijau)
        display = frame.copy()
        # Warnai piksel laser dengan hijau terang
        display[mask > 0] = [0, 255, 0]
        
        # C. Proses Scanning (Jika tombol S ditekan)
        if scanning:
            # Ambil koordinat piksel laser (hanya yang paling terang per baris)
            # Ini teknik 'Peak Detection' sederhana
            h, w = mask.shape
            new_points = []
            
            # Kita scan baris per baris (bisa di-skip biar cepat, misal step=2)
            for y in range(0, h, 2):
                row = mask[y, :]
                if np.max(row) > 0:
                    x = np.argmax(row) # Posisi x paling terang
                    
                    # 1. Undistort Pixel (Koreksi Lensa)
                    # Mengubah (x,y) piksel menjadi koordinat ternormalisasi
                    src_pt = np.array([[[x, y]]], dtype=np.float32)
                    undistorted = cv2.undistortPoints(src_pt, mtx, dist, P=mtx)
                    u, v = undistorted[0][0]
                    
                    # 2. Buat Ray Vector (Garis Pandang dari Kamera)
                    # Vector dari (0,0,0) menuju piksel di image plane
                    ray_x = (u - mtx[0,2]) / mtx[0,0]
                    ray_y = (v - mtx[1,2]) / mtx[1,1]
                    ray_vec = np.array([ray_x, ray_y, 1.0])
                    # Normalize vector
                    ray_vec = ray_vec / np.linalg.norm(ray_vec)
                    
                    # 3. Hitung Titik 3D (Intersection)
                    point_3d = intersect_ray_plane(np.array([0,0,0]), ray_vec, plane_eq)
                    
                    if point_3d is not None:
                        # Filter jarak ekstrim (misal noise di kejauhan > 2 meter)
                        if point_3d[2] < 2000: 
                            new_points.append(point_3d)
            
            # Masukkan ke penampungan data
            accumulated_points.extend(new_points)
            cv2.putText(display, "RECORDING...", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0,0,255), 2)

        # Info jumlah titik
        cv2.putText(display, f"Points: {len(accumulated_points)}", (20, 90), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,255,0), 2)

        cv2.imshow("3D Scanner", display)
        
        # D. Kontrol Keyboard
        key = cv2.waitKey(1)
        
        if key == ord('s') or key == ord('S'):
            scanning = True
        else:
            scanning = False
            
        if key == ord('c') or key == ord('C'):
            accumulated_points = []
            print("Data dibersihkan.")
            
        elif key == ord('w') or key == ord('W'):
            if len(accumulated_points) > 0:
                print("⏳ Memfilter noise & menyimpan...")
                # Filter noise (statistik)
                filtered = pc_manager.filter_point_cloud(accumulated_points, method='statistical')
                # Simpan
                name = pc_manager.save_scan(filtered)
                if name:
                    pc_manager.export_to_obj(name)
            else:
                print("⚠️ Belum ada data titik untuk disimpan!")
                
        elif key == ord('q') or key == ord('Q'):
            break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()