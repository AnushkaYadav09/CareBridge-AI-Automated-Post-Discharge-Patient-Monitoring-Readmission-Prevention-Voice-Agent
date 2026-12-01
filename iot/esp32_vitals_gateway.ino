/*
 * CareBridge AI — ESP32 IoT Vitals Gateway Prototype
 * Sensors: HX711 (Weight), MAX30102 (SpO2 / Pulse), DS18B20 (Temperature)
 * Posts JSON to /api/iot/readings with X-Device-Key header.
 */

#include <WiFi.h>
#include <HTTPClient.h>

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* BACKEND_URL = "http://YOUR_SERVER_IP:8003/api/iot/readings";
const char* DEVICE_KEY = "carebridge-esp32-dev-key";
const char* PATIENT_ID = "pat-sharma";

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected.");
}

void loop() {
  // Replace with real sensor driver reads (HX711, MAX30102, DS18B20)
  float weightKg = 72.4;
  float tempC = 37.1;
  int spo2 = 96;
  int pulseBpm = 78;

  // Local sanity range check before transmission
  if (weightKg > 0 && weightKg <= 350 && tempC >= 30.0 && tempC <= 45.0 && spo2 >= 50 && spo2 <= 100) {
    HTTPClient http;
    http.begin(BACKEND_URL);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", DEVICE_KEY);

    String payload = "{\"patient_id\":\"" + String(PATIENT_ID) +
                     "\",\"weight_kg\":" + String(weightKg, 1) +
                     ",\"temperature_c\":" + String(tempC, 1) +
                     ",\"spo2\":" + String(spo2) +
                     ",\"pulse_bpm\":" + String(pulseBpm) + "}";

    int statusCode = http.POST(payload);
    Serial.printf("POST /api/iot/readings -> %d\n", statusCode);
    http.end();
  }

  delay(60000);
}
