/*
  SkynovaX - ESP32 + 2x DHT22 sensor sketch
  ------------------------------------------
  Reads two DHT22 sensors and sends one CSV line over USB serial:

      ext_temp,ext_rh,int_temp,int_rh        e.g.  30.5,60.0,30.7,59.5

  This is exactly what software/SkynovaX_Logger.py expects: four numbers,
  115200 baud, one line per reading. The logger adds the timestamp.

  Wiring (3.3 V logic)
    DHT22 #1  EXTERNAL / outside air   -> data on GPIO 4
    DHT22 #2  INTERNAL / cooled surface -> data on GPIO 5
    Both:  VCC -> 3V3,  GND -> GND
    Bare 4-pin DHT22: add a 10 kΩ pull-up from DATA to 3V3.
    3-pin breakout boards usually have the pull-up built in.

  Note: GPIO 5 is a boot "strapping" pin on the ESP32. It must be HIGH at boot,
  which the DHT22's pull-up already does, so this wiring is fine. If the board
  ever fails to boot, unplug the internal sensor's data wire, reset, then reconnect.

  Libraries (Arduino IDE -> Tools -> Manage Libraries):
    - "DHT sensor library" by Adafruit
    - "Adafruit Unified Sensor" by Adafruit (installed with it)
  Board: Tools -> Board -> ESP32 Arduino -> "ESP32 Dev Module"

  This sketch was rewritten for the public repo to match the logger's format
  and the pins used in the BSIC 2026 prototype.
*/

#include <DHT.h>

// ---- Settings --------------------------------------------------------------
const uint8_t  EXTERNAL_PIN     = 4;      // outside air sensor
const uint8_t  INTERNAL_PIN     = 5;      // cooled-surface sensor
const uint32_t BAUD_RATE        = 115200; // must match BAUD_RATE in the logger
const uint32_t READ_INTERVAL_MS = 2500;   // DHT22 needs at least 2 s between reads
const bool     REPORT_ERRORS    = true;   // print "ERR,..." lines when a read fails
// ----------------------------------------------------------------------------

DHT externalSensor(EXTERNAL_PIN, DHT22);
DHT internalSensor(INTERNAL_PIN, DHT22);

uint32_t lastReadMs = 0;

// The same plausibility limits the logger and dashboard use.
bool isValid(float tempC, float rh) {
  return !isnan(tempC) && !isnan(rh) &&
         tempC >= -40.0 && tempC <= 80.0 &&
         rh >= 0.0 && rh <= 100.0;
}

void setup() {
  Serial.begin(BAUD_RATE);
  externalSensor.begin();
  internalSensor.begin();
  delay(2000);  // let both sensors settle after power-up
  // No start-up banner on purpose: the logger only wants data lines.
}

void loop() {
  uint32_t now = millis();
  if (now - lastReadMs < READ_INTERVAL_MS) {
    return;
  }
  lastReadMs = now;

  float extTemp = externalSensor.readTemperature();  // °C
  float extRh   = externalSensor.readHumidity();     // %
  float intTemp = internalSensor.readTemperature();
  float intRh   = internalSensor.readHumidity();

  bool extOk = isValid(extTemp, extRh);
  bool intOk = isValid(intTemp, intRh);

  if (extOk && intOk) {
    // One decimal place, comma-separated, newline at the end.
    Serial.print(extTemp, 1); Serial.print(',');
    Serial.print(extRh, 1);   Serial.print(',');
    Serial.print(intTemp, 1); Serial.print(',');
    Serial.println(intRh, 1);
  } else if (REPORT_ERRORS) {
    // The logger rejects this line (not 4 numbers) and prints it as
    // "Invalid sensor data", which makes wiring problems easy to spot.
    Serial.print("ERR,");
    if (!extOk) Serial.print("external(GPIO4) ");
    if (!intOk) Serial.print("internal(GPIO5)");
    Serial.println();
  }
}
