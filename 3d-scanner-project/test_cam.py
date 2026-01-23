import cv2
import time

def list_ports():
    """
    Test koneksi kamera dari index 0 sampai 3.
    """
    print("🔍 SEDANG MENCARI KAMERA (Scanning Index 0 - 3)...")
    print("==================================================")

    available_ports = []

    for index in range(7):
        print(f"\n🎥 Testing Index [{index}]...")
        
        # Coba buka kamera. 
        # cv2.CAP_DSHOW sangat penting di Windows agar kamera eksternal cepat terdeteksi
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        
        if cap.isOpened():
            ret, frame = cap.read()
            if ret:
                print(f"   ✅ BERHASIL! Kamera terdeteksi di Index {index}")
                print(f"   Resolution: {cap.get(cv2.CAP_PROP_FRAME_WIDTH)}x{cap.get(cv2.CAP_PROP_FRAME_HEIGHT)}")
                available_ports.append(index)
                
                # Tampilkan jendela preview sebentar
                cv2.imshow(f"PREVIEW Camera Index {index} (Tekan Q untuk lanjut)", frame)
                
                print("   Tekan tombol 'q' di keyboard pada jendela kamera untuk lanjut scan...")
                while True:
                    ret_loop, frame_loop = cap.read()
                    if not ret_loop: break
                    
                    cv2.imshow(f"PREVIEW Camera Index {index} (Tekan Q untuk lanjut)", frame_loop)
                    if cv2.waitKey(1) & 0xFF == ord('q'):
                        break
                
                cv2.destroyAllWindows()
            else:
                print("   ⚠️ Terbuka tapi layar hitam (Mungkin sedang dipakai aplikasi lain?)")
        else:
            print("   ❌ Tidak ada kamera di index ini.")
        
        cap.release()

    print("\n==================================================")
    print("KESIMPULAN:")
    if available_ports:
        print(f"Gunakan salah satu angka ini di app.py: {available_ports}")
    else:
        print("TIDAK ADA KAMERA YANG BISA DIBUKA. Cek kabel USB!")

if __name__ == '__main__':
    list_ports()