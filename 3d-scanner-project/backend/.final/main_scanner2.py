import cv2
import numpy as np
import open3d as o3d
import config
from point_cloud_manager import PointCloudManager

# --- FUNGSI MATEMATIKA (Sama seperti sebelumnya) ---
def get_laser_mask(frame):
    b, g, r = cv2.split(frame)
    diff = r.astype(float) - (g.astype(float) + b.astype(float)) / 2.0
    diff[diff < 0] = 0
    diff = diff.astype(np.uint8)
    _, mask = cv2.threshold(diff, config.LASER_THRESHOLD, 255, cv2.THRESH_BINARY)
    return mask

def intersect_ray_plane(ray_origin, ray_vector, plane_equation):
    normal = plane_equation[:3]
    d = plane_equation[3]
    denom = np.dot(normal, ray_vector)
    if abs(denom) < 1e-6: return None
    t = -(np.dot(normal, ray_origin) + d) / denom
    if t < 0: return None
    return ray_origin + t * ray_vector

def main():
    # 1. LOAD DATA KALIBRASI
    print("--- MEMUAT DATA KALIBRASI ---")
    try:
        cam_data = np.load("data_kamera.npz")
        mtx = cam_data["mtx"]
        dist = cam_data["dist"]
        laser_data = np.load("data_laser.npz")
        plane_eq = laser_data["plane"]
        print("✅ Data Kalibrasi Lengkap.")
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return

    # 2. SETUP KAMERA
    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(3, config.FRAME_WIDTH)
    cap.set(4, config.FRAME_HEIGHT)
    
    # 3. SETUP OPEN3D VISUALIZER (Real-time View)
    print("Membuka Jendela 3D...")
    vis = o3d.visualization.Visualizer()
    vis.create_window(window_name="Real-time 3D Scan Result", width=800, height=600)
    
    # Buat objek Point Cloud kosong
    pcd = o3d.geometry.PointCloud()
    vis.add_geometry(pcd)
    
    # Tambahkan koordinat asal (sumbu XYZ kecil) biar tidak bingung arah
    axis = o3d.geometry.TriangleMesh.create_coordinate_frame(size=100, origin=[0, 0, 0])
    vis.add_geometry(axis)

    # Manager penyimpanan
    pc_manager = PointCloudManager(folder="hasil_scan")
    
    # Variabel Data
    all_points = []
    scanning = False
    
    print("\n=== KONTROL ===")
    print("[S] (Tahan) : SCANNING (Rekam Titik)")
    print("[C]         : CLEAR (Hapus Titik)")
    print("[W]         : SAVE (Simpan ke File)")
    print("[Q]         : KELUAR")

    while True:
        ret, frame = cap.read()
        if not ret: break
        
        # A. Deteksi Laser
        mask = get_laser_mask(frame)
        
        # B. Tampilan Kamera (OpenCV)
        display = frame.copy()
        display[mask > 0] = [0, 255, 0] # Hijau di area laser
        
        # C. Proses Scanning
        if scanning:
            new_batch = []
            h, w = mask.shape
            
            # Scan baris (step 2 biar ringan)
            for y in range(0, h, 2):
                row = mask[y, :]
                if np.max(row) > 0:
                    x = np.argmax(row)
                    
                    # 1. Undistort
                    src_pt = np.array([[[x, y]]], dtype=np.float32)
                    undistorted = cv2.undistortPoints(src_pt, mtx, dist, P=mtx)
                    u, v = undistorted[0][0]
                    
                    # 2. Ray Vector
                    ray_x = (u - mtx[0,2]) / mtx[0,0]
                    ray_y = (v - mtx[1,2]) / mtx[1,1]
                    ray_vec = np.array([ray_x, ray_y, 1.0])
                    ray_vec = ray_vec / np.linalg.norm(ray_vec)
                    
                    # 3. Intersection
                    pt3d = intersect_ray_plane(np.array([0,0,0]), ray_vec, plane_eq)
                    
                    if pt3d is not None:
                        # Filter jarak ekstrem (> 1 meter dibuang)
                        if pt3d[2] < 1000:
                            new_batch.append(pt3d)
            
            if new_batch:
                # Masukkan ke list utama
                all_points.extend(new_batch)
                
                # --- UPDATE TAMPILAN 3D ---
                # Open3D butuh array numpy (N, 3)
                # Tips: Kita update visualizer setiap frame scanning
                
                # Konversi list ke numpy array
                np_points = np.array(all_points, dtype=np.float64)
                
                # Update geometri
                pcd.points = o3d.utility.Vector3dVector(np_points)
                
                # Beri warna gradasi berdasarkan kedalaman (Z) agar terlihat keren
                # Normalisasi Z untuk warna (misal range 0 - 500mm)
                if len(np_points) > 0:
                    z_vals = np_points[:, 2]
                    colors = np.zeros((len(np_points), 3))
                    colors[:, 0] = np.clip(z_vals / 500, 0, 1) # Merah makin jauh
                    colors[:, 2] = np.clip(1 - z_vals / 500, 0, 1) # Biru makin dekat
                    pcd.colors = o3d.utility.Vector3dVector(colors)

                vis.update_geometry(pcd)
                
                # Agar visualizer tidak 'hang', kita harus poll events
                vis.poll_events()
                vis.update_renderer()

            cv2.putText(display, f"SCANNING: {len(all_points)} pts", (20, 50), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0,0,255), 2)
        else:
            # Tetap update visualizer walau tidak scanning (biar bisa diputar mouse)
            vis.poll_events()
            vis.update_renderer()
            cv2.putText(display, "READY (Hold S)", (20, 50), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)

        # Tampilkan Jendela Kamera
        cv2.imshow("Kamera Scanner", display)
        
        # Kontrol
        key = cv2.waitKey(1)
        if key == ord('s') or key == ord('S'):
            scanning = True
        else:
            scanning = False
            
        if key == ord('c'):
            all_points = []
            pcd.points = o3d.utility.Vector3dVector([]) # Kosongkan visualizer
            vis.update_geometry(pcd)
            print("Visualisasi dibersihkan.")
            
        elif key == ord('w'):
            if len(all_points) > 0:
                print("Menyimpan...")
                fname = pc_manager.save_scan(all_points)
                if fname: pc_manager.export_to_obj(fname)
            else:
                print("Data kosong!")
                
        elif key == ord('q'):
            break

    # Bersih-bersih
    cap.release()
    cv2.destroyAllWindows()
    vis.destroy_window()

if __name__ == "__main__":
    main()