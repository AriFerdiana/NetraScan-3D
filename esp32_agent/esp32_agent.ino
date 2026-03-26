#include <WiFi.h>
#include <WebServer.h>

// ================= PENGATURAN WIFI =================
const char* ssid = "ROG Phone 8";
const char* password = "12345678";

WebServer server(80);

// ================= PENGATURAN PIN =================
// Sesuaikan dengan pin yang Anda gunakan di ESP32
const int PIN_LASER = 4;
const int PIN_STEP = 12;
const int PIN_DIR = 14;
const int PIN_EN = 27;

void setup() {
  Serial.begin(115200);
  
  pinMode(PIN_LASER, OUTPUT);
  pinMode(PIN_STEP, OUTPUT);
  pinMode(PIN_DIR, OUTPUT);
  pinMode(PIN_EN, OUTPUT);
  
  // Posisi awal
  digitalWrite(PIN_LASER, LOW);
  digitalWrite(PIN_EN, LOW); // Aktif rendah (LOW untuk menyalakan/mengunci motor terus-menerus)
  digitalWrite(PIN_STEP, LOW);
  
  // Koneksi WiFi
  WiFi.begin(ssid, password);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  
  Serial.println("\nWiFi connected!");
  Serial.print("IP Address untuk dimasukkan ke piscanner_server.py: ");
  Serial.println(WiFi.localIP());
  
  // Endpoint API Server
  server.on("/api/laser/on", HTTP_POST, handleLaserOn);
  server.on("/api/laser/off", HTTP_POST, handleLaserOff);
  server.on("/api/motor/move", HTTP_POST, handleMotorMove);
  server.on("/api/status", HTTP_GET, handleStatus);
  
  server.begin();
  Serial.println("HTTP Server berjalan...");
}

void loop() {
  server.handleClient();
}

// ================= HANDLER =================

void handleLaserOn() {
  digitalWrite(PIN_LASER, HIGH);
  server.send(200, "application/json", "{\"success\": true, \"state\": \"ON\"}");
}

void handleLaserOff() {
  digitalWrite(PIN_LASER, LOW);
  server.send(200, "application/json", "{\"success\": true, \"state\": \"OFF\"}");
}

void handleMotorMove() {
  if (server.hasArg("plain")) {
    String body = server.arg("plain");
    int steps = 0;
    
    // Parsing JSON Sederhana untuk mencari nilai "steps": 18
    int index = body.indexOf("\"steps\"");
    if (index > 0) {
      int colon = body.indexOf(":", index);
      int endObj = body.indexOf("}", colon);
      if (colon > 0 && endObj > 0) {
        steps = body.substring(colon + 1, endObj).toInt();
      }
    }
    
    if (steps == 0) {
      server.send(400, "application/json", "{\"success\": false, \"error\": \"No steps provided\"}");
      return;
    }
    
    // Nyalakan Coil Motor
    digitalWrite(PIN_EN, LOW);
    
    // Arah putar
    if (steps > 0) {
      digitalWrite(PIN_DIR, HIGH);
    } else {
      digitalWrite(PIN_DIR, LOW);
      steps = -steps;
    }
    
    // Gerakkan motor
    for (int i = 0; i < steps; i++) {
      digitalWrite(PIN_STEP, HIGH);
      delayMicroseconds(2500);  // Kecepatan putar
      digitalWrite(PIN_STEP, LOW);
      delayMicroseconds(2500);
    }
    
    // Jangan matikan Coil (PIN_EN) agar motor tetap menahan posisi mejanya (Holding Torque)
    
    server.send(200, "application/json", "{\"success\": true}");
  } else {
    server.send(400, "application/json", "{\"success\": false, \"error\": \"Empty body\"}");
  }
}

void handleStatus() {
  // Samakan angka turntable_steps_per_rev dengan gigi rasio motor Anda
  server.send(200, "application/json", "{\"status\": \"Ready\", \"turntable_steps_per_rev\": 9142}");
}
