import os
import time
import requests
import cv2

ESP32_URL = "http://10.130.146.101"
OUTPUT_DIR = "delay_test_results"

def test_delays():
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    print("[*] Membuka kamera...")
    
    # Deteksi Kamera
    cap = None
    for i in [1, 0, 2, 3]:
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if cap.isOpened():
            print(f"[CAMERA] ✅ Ditemukan di Index {i}")
            break
        cap.release()
            
    if cap is None or not cap.isOpened():
        print("[!] Gagal membuka USB Kamera.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    # Biarkan kamera stabil dulu
    print("[*] Menyesuaikan Auto-Exposure awal (2 detik)...")
    for _ in range(60):
        cap.grab()
    time.sleep(2)

    # Kita akan tes seberapa cepat laser "nyala sempurna" di kamera
    # Mulai dari 0 detik (Instan) hingga 0.5 detik (500 ms)
    delays_to_test = [0.0, 0.05, 0.1, 0.2, 0.3, 0.5] 

    for d in delays_to_test:
        print(f"\n--- Tes Delay: {d} detik ({int(d*1000)} ms) ---")
        
        # 1. Pastikan laser mati
        requests.post(f"{ESP32_URL}/api/laser/off", timeout=2)
        
        # Bersihkan sisa frame lama dari memori komputer
        t_end = time.time() + 0.5
        while time.time() < t_end:
            cap.grab()
            
        print(" -> Menyalakan Laser...")
        # 2. Nyalakan laser
        requests.post(f"{ESP32_URL}/api/laser/on", timeout=2)
        
        # 3. Tunggu sesuai test delay
        time.sleep(d)
        
        # 4. Ambil frame SECEPAT MUNGKIN setelah jeda selesai
        ret, frame = cap.read()
        
        print(" -> Menyimpan gambar...")
        if ret:
            filename = os.path.join(OUTPUT_DIR, f"test_delay_{int(d*1000)}ms.jpg")
            cv2.imwrite(filename, frame)
            print(f"    Tersimpan: {filename}")
        
        # 5. Matikan lagi laser
        requests.post(f"{ESP32_URL}/api/laser/off", timeout=2)
        time.sleep(0.5)

    cap.release()
    print("\n[*] Selesai!")
    print("[*] Silakan buka folder 'delay_test_results' di Explorer Anda.")
    print("[*] Lihat fotonya satu per satu untuk membuktikan di milidetik (ms) ke berapa cahaya lasernya baru terekam paling terang!")

if __name__ == "__main__":
    test_delays()
