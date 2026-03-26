import cv2
import time

def test_cameras():
    print("Mencari kamera dari index 0 sampai 5... (Tekan SPASI untuk lanjut ke index berikutnya, ESC untuk keluar)")
    available_cameras = []

    for i in range(3):
        print(f"\n=====================================")
        print(f"Menguji kamera index {i}...")
        try:
            # Coba buka kamera
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(i)

            if not cap.isOpened():
                print(f"  ❌ Index {i}: Tidak tersedia.")
            else:
                print(f"  ✅ Index {i}: Berhasil dibuka! Lihat jendela popup video.")
                print(f"  --> Tekan tombol 'SPASI' di keyboard (pastikan jendela video sedang aktif) untuk mengecek index selanjutnya.")
                print(f"  --> Tekan tombol 'ESC' untuk langsung keluar.")
                
                available_cameras.append(i)
                
                while True:
                    ret, frame = cap.read()
                    if not ret:
                        print(f"  ⚠️ Index {i}: Terjadi error saat membaca frame.")
                        break

                    # Tampilkan frame di jendela
                    cv2.imshow(f"Kamera Index {i} - Tekan SPASI untuk Lanjut", frame)

                    # Tunggu tombol ditekan
                    key = cv2.waitKey(1) & 0xFF
                    if key == 32: # SPASI
                        print("Lanjut ke index berikutnya...")
                        break
                    elif key == 27: # ESC
                        print("Dihentikan oleh user (ESC).")
                        cap.release()
                        cv2.destroyAllWindows()
                        return

                cap.release()
                cv2.destroyAllWindows()
                
        except Exception as e:
            print(f"  ❌ Index {i}: Error -> {e}")

    print("\n=======================================================")
    if available_cameras:
        print(f"🎉 Kamera yang valid terdeteksi di Index: {available_cameras}")
        print("Buka file `piscanner_agent.py` dan ganti `cv2.VideoCapture(...)`")
        print("dengan angka index yang menampilkan gambar kamera Raspberry Pi Anda!")
    else:
        print("😭 Tidak ada satupun kamera yang terdeteksi.")
    print("=======================================================\n")

if __name__ == "__main__":
    test_cameras()
