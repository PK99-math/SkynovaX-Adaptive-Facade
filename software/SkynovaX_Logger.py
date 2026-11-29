
import serial
import serial.tools.list_ports
import csv
import time
import math
from pathlib import Path

BAUD_RATE = 115200
FILE = Path(__file__).with_name("SkynovaX_Baseline.csv")

HEADERS = [
    "Timestamp",
    "External Temperature",
    "External Humidity",
    "Internal Temperature",
    "Internal Humidity"
]

DEVICE_KEYWORDS = [
    "CH340",
    "CP210",
    "SILICON LABS",
    "USB SERIAL",
    "ESP32",
    "ESPRESSIF",
    "FTDI"
]


def find_esp32():
    ports = list(serial.tools.list_ports.comports())

    if not ports:
        return None

    candidates = []

    for port in ports:
        description = (
            (port.description or "") + " " +
            (port.manufacturer or "") + " " +
            (port.hwid or "")
        ).upper()

        if any(word in description for word in DEVICE_KEYWORDS):
            candidates.append(port)

    # If there is only one serial device, try it.
    if not candidates and len(ports) == 1:
        candidates = ports

    # Avoid guessing when multiple devices are present.
    if len(candidates) == 1:
        return candidates[0].device

    if len(candidates) > 1:
        print("Multiple possible ESP32 devices found:")
        for port in candidates:
            print(port.device, "-", port.description)
        print("Please disconnect other serial devices.")
        return None

    return None


def valid_readings(values):
    if len(values) != 4:
        return None

    try:
        readings = [float(value) for value in values]

        if not all(math.isfinite(value) for value in readings):
            return None

        ext_temp, ext_humidity, int_temp, int_humidity = readings

        if not (-40 <= ext_temp <= 80):
            return None

        if not (0 <= ext_humidity <= 100):
            return None

        if not (-40 <= int_temp <= 80):
            return None

        if not (0 <= int_humidity <= 100):
            return None

        return readings

    except ValueError:
        return None


def prepare_csv():
    if not FILE.exists() or FILE.stat().st_size == 0:
        with open(FILE, "w", newline="") as csvfile:
            csv.writer(csvfile).writerow(HEADERS)


def main():
    print("===================================")
    print("       SKYNOVAX SENSOR LOGGER")
    print("===================================")

    prepare_csv()

    while True:
        esp32 = None

        try:
            port = find_esp32()

            if port is None:
                print("ESP32 not found. Checking again in 5 seconds...")
                time.sleep(5)
                continue

            print("ESP32 detected on:", port)
            print("Connecting...")

            esp32 = serial.Serial(
                port,
                BAUD_RATE,
                timeout=3
            )

            time.sleep(2)
            print("ESP32 connected. Logging sensor data.")

            with open(FILE, "a", newline="") as csvfile:
                writer = csv.writer(csvfile)

                while True:
                    line = esp32.readline().decode(
                        "utf-8",
                        errors="replace"
                    ).strip()

                    if not line:
                        continue

                    values = line.split(",")
                    readings = valid_readings(values)

                    if readings is None:
                        print("Invalid sensor data:", line)
                        continue

                    timestamp = time.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )

                    writer.writerow([timestamp] + readings)
                    csvfile.flush()

                    print("Saved:", timestamp, readings)

        except serial.SerialException as error:
            print("Serial connection lost:", error)

        except KeyboardInterrupt:
            print("\nSkynovaX logger stopped.")
            break

        except OSError as error:
            print("File or system error:", error)
            time.sleep(5)

        finally:
            if esp32 is not None and esp32.is_open:
                esp32.close()

        print("Attempting reconnection in 5 seconds...")
        time.sleep(5)


if __name__ == "__main__":
    main()
