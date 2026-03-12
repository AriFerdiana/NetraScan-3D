import RPi.GPIO as GPIO
import time

# PIN yang kita gunakan
RELAY_PIN = 17

GPIO.setmode(GPIO.BCM)
GPIO.setup(RELAY_PIN, GPIO.OUT)

print("--- RELAY TEST START ---")
print(f"Menggunakan GPIO {RELAY_PIN} (Pin Fisik 11)")
print("Relay harus berbunyi 'KLIK' setiap 2 detik.")
print("Tekan Ctrl+C untuk berhenti.")

try:
    while True:
        print("Relay ON (Signal HIGH)...")
        GPIO.output(RELAY_PIN, GPIO.HIGH)
        time.sleep(2)
        
        print("Relay OFF (Signal LOW)...")
        GPIO.output(RELAY_PIN, GPIO.LOW)
        time.sleep(2)
except KeyboardInterrupt:
    print("Test berhenti.")
finally:
    GPIO.cleanup()
