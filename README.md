# SkynovaX — Adaptive Building Façade for Gulf Climates

**BSIC 2026 (Bahrain) · 2nd place, Junior division**

SkynovaX is a building skin designed for hot, humid places like Bahrain. It is meant to keep buildings cooler, pull drinking water out of the air, and capture CO₂.
This repo has two parts, and they are kept apart on purpose:

- **A working prototype.** An ESP32 with two DHT22 sensors, a Python logger and a live dashboard. It tests the dew-collection idea on a 1:350 tabletop model, using real recorded data.
- **An engineering model.** A five-layer material design and step-by-step calculations for a full-size 50-storey tower in Bahrain. These are theory and have not been built.

[![Live Dashboard](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://skynovax.streamlit.app)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/PK99-math/SkynovaX-Adaptive-Facade/blob/main/notebooks/SkynovaX_Bahrain_Simulator.ipynb)

<!--
  DEMO VIDEO: On github.com, open this README, click the pencil (Edit), then drag your
  17-second .mp4 onto the line below. GitHub uploads it and puts in a link like
  https://github.com/user-attachments/assets/... — keep that link on its own line and it
  shows as a video player. Free accounts can upload videos up to 10 MB.
-->
**▶ 17-second demo:**



https://github.com/user-attachments/assets/7d1e0e31-0ede-42f9-bb78-2922d0c0f8c3


---

## Built vs. modeled — read this first

| Part | Status | Evidence |
|---|---|---|
| ESP32 + 2× DHT22 sensor rig (GPIO 4 outside air, GPIO 5 cooled surface) | ✅ **Built and tested** | Real data in `software/SkynovaX_Baseline.csv`, test videos |
| Serial logger (`SkynovaX_Logger.py`) | ✅ **Built and tested** | Finds the ESP32 port, checks values, saves time-stamped rows |
| Live dashboard (`SkynovaX_Dashboard.py`) | ✅ **Built and tested** | Sensor health, alerts, history charts, dew-point logic |
| 1:350 tabletop model of the tower | ✅ **Built** (held by teammate) | Photos / video |
| Five material layers (coating, mesh, PCM, CO₂ capture, CO₂ storage) | 📐 **Modeled only** | Design documents in `docs/engineering/` |
| Whole-building numbers (GWh, tonnes CO₂, m³ water, payback) | 📐 **Calculated, not measured** | `docs/engineering/00_Calculations_Step_by_Step.pdf` |

No layer material has been made or tested yet. The prototype measures temperature and humidity only. It does not measure water collected, energy saved or CO₂ captured.

---

## Try it in your browser (no setup)

| | What you can do |
|---|---|
| **[Live Dashboard](https://skynovax.streamlit.app)** | Replay the real recorded ESP32 data through the same dashboard used at the competition. |
| **[Bahrain Simulator (Colab)](https://colab.research.google.com/github/PK99-math/SkynovaX-Adaptive-Facade/blob/main/notebooks/SkynovaX_Bahrain_Simulator.ipynb)** | Plot the real sensor data, then move sliders (temperature, humidity, sunlight, façade area) to see the modeled water, energy, CO₂ and money results. |

---

## Repo layout

```
SkynovaX-Adaptive-Facade/
├── README.md
├── software/                         ← the working system (keep these files together)
│   ├── SkynovaX_Dashboard.py         Streamlit + HTML/JS dashboard
│   ├── SkynovaX_Logger.py            ESP32 serial → CSV logger
│   ├── SkynovaX_Baseline.csv         real recorded sensor data (2,592 rows)
│   ├── requirements.txt
│   ├── Setup_SkynovaX.bat            Windows: install libraries
│   └── Start_SkynovaX.bat            Windows: start logger + dashboard
├── firmware/
│   └── skynovax_esp32_dht22/
│       └── skynovax_esp32_dht22.ino  ESP32 sketch (DHT22 ×2 → CSV over serial)
├── notebooks/
│   └── SkynovaX_Bahrain_Simulator.ipynb
├── docs/engineering/                 design documents (PDF; Word originals in source/)
│   ├── 00_Calculations_Step_by_Step.pdf
│   ├── 01_Nano_Ceramic_Coating.pdf
│   ├── 02_Fog_Dew_Harvesting_Mesh.pdf
│   ├── 03_PCM_Thermal_Buffer.pdf
│   ├── 04_Carbon_Capture_Layer.pdf
│   ├── 05_CO2_Storage_Layer.pdf
│   ├── 05b_CO2_Storage_Manual.pdf
│   └── 06_Graphene_Sensing_Control_Layer.pdf
└── media/                            photos, screenshots, videos
```

The logger and dashboard look for `SkynovaX_Baseline.csv` **in the same folder as themselves**, so keep everything in `software/` together.

---

## 1. The working prototype

### How the data flows

```mermaid
flowchart LR
    A["DHT22 #1 · GPIO 4<br/>outside air"] --> C["ESP32<br/>CSV over USB serial<br/>115200 baud"]
    B["DHT22 #2 · GPIO 5<br/>cooled surface"] --> C
    C --> D["SkynovaX_Logger.py<br/>finds port · checks ranges · adds time"]
    D --> E[("SkynovaX_Baseline.csv")]
    E --> F["SkynovaX_Dashboard.py<br/>health · alerts · dew logic · charts"]
```

Each serial line from the ESP32 is: `ext_temp,ext_rh,int_temp,int_rh` (for example `30.5,60.0,30.7,59.5`).
The logger drops any line that is not exactly four numbers inside the DHT22's range (−40 to 80 °C, 0 to 100 % RH).

### Dew-collection logic

Water forms on a surface when the surface is colder than the dew point of the air around it. The dashboard works out the dew point of the outside air with the Magnus formula:

```
γ   = ln(RH / 100) + a·T / (b + T)
T_dp = b·γ / (a − γ)              a = 17.62, b = 243.12 °C
gap  = T_surface − T_dp
```

- `gap > 0` → **STANDBY** (surface too warm, no water forms)
- `gap ≤ 0` → **ACTIVE** (surface at or below dew point, water can form)

The dashboard also raises an alert when inside and outside temperatures differ by more than 2 °C. It checks for stale or invalid data as well.

The dashboard has two data modes:
- **Live hardware** reads the CSV while the logger is writing it. Use it with the ESP32 plugged in.
- **Recorded telemetry replay** plays the saved CSV back as if it were live. You can set the speed, scrub through it, or jump to key moments (closest approach to the dew point, the first >2 °C alert). It starts on its own when no fresh data is coming in, so the online version works with no hardware.

### What the recorded data shows

`SkynovaX_Baseline.csv`: **2,592 readings** in two sessions, about one every 2.5 s.

| | Session 1 | Session 2 |
|---|---|---|
| Time (2026) | 11 Nov, 22:14–23:45 | 12 Nov, 18:08–19:30 |
| Rows | 1,930 | 662 |

- Outside air: 26.5–31.3 °C, 55.6–78.4 % RH. Surface sensor: 26.5–30.8 °C, 56.1–68.1 % RH.
- On 12 Nov at 19:21, a humidity spike on the outside sensor (up to **78.4 % RH**) pulled the surface-minus-dew-point gap down from 7.8 °C to **+3.4 °C** within 30 seconds. That is the lowest gap in the whole file.
- The **>2 °C temperature-difference alert** fired on 48 readings between 19:24 and 19:28 on 12 Nov (largest difference 2.2 °C).
- Dew mode stays **STANDBY** for every row in this file. The switch to **ACTIVE** is shown in the demo video but was not saved in this CSV.

**Limits to keep in mind:** a DHT22 is accurate to about ±0.5 °C and ±2–5 % RH. A 2.2 °C difference is real but small, and gaps within about 1 °C of zero are inside the sensor error. Sensor "health" on the dashboard is worked out from the data. It is not an electrical test.

---

## 2. The engineering model (theory)

### The tower

| | Full size | Tabletop model (1:350) |
|---|---|---|
| Height | 50 floors × 3.5 m = 175 m | 50 cm |
| Footprint | 142.9 m × 142.9 m | 40.8 cm × 40.8 cm |
| Façade area | 100,000 m² (50,000 panels of 2 m²) | 0.82 m² |

### The five layers

| # | Layer | Main materials | Job | Key modeled result |
|---|---|---|---|---|
| 1 | Nano-ceramic coating | TEOS/MTES hybrid sol-gel, FAS, SRI 80–90 | Reflect sunlight | Reflects 64.6–72.0 % of sunlight; peak wall surface 29.5–33.3 °C cooler than a dark wall |
| 2 | Fog / dew harvesting mesh | 316L stainless steel + TiO₂, 350 µm pores, 35–45° tilt | Collect water | 412 L/m² per year from dew alone |
| 3 | PCM thermal buffer | Shape-stabilised paraffin + expanded graphite, melts at 24–26 °C | Soak up heat in the day | 60–100 MWh daily storage; cuts afternoon peak by 3.3–5.6 MW |
| 4 | Direct air capture tiles | ZIF-8 and UiO-66-NH₂ MOFs on activated carbon | Capture CO₂ from air | 0.09 mmol/g × 550 g/tile × 2 cycles/day → 79.5 t CO₂/year |
| 5 | CO₂ storage | Ca(OH)₂ / MgO carbonate microcapsules + amine polymer foam | Lock CO₂ in solid form | 133.9 t Ca(OH)₂ or 72.8 t MgO per year; 12.6× spare capacity |

A sixth **graphene-oxide / MXene sensing and control layer** is also designed (doc 06). The ESP32 + DHT22 rig is a simple, real stand-in for it.

### Whole-building results for Bahrain (per year, modeled)

| Result | Range |
|---|---|
| Electricity saved | **21.1–32.0 GWh** |
| CO₂ avoided | **19,106–28,980 t** |
| Money saved | **US$ 1.88–2.81 million** (≈ BHD 0.71–1.06 million) |
| Water from dew mode | **41,201 m³** |
| Coating payback | **4.7–8.4 months** |

**Where the CO₂ number comes from:** more than 99 % of it is power-plant CO₂ avoided because the air conditioning uses less electricity. Direct air capture (layer 4) adds 79.5 t, which is about 0.4 % of the total.

**Main assumptions** (full working and sources in doc 00):
- AC efficiency (COP) = 3.0 (an assumption, not a measurement)
- Building uses 164 kWh per m² of floor each year, and 60 % of that is cooling
- The coating cuts the cooling load by 20–30 % (a figure from the coating design document, not tested)
- Bahrain grid: 0.902 kg CO₂ per kWh; electricity price 32 fils/kWh; 1 US$ = 0.376 BHD
- Radiative cooling of 98 W/m²; humid season 14 April – 29 November (230 nights, 2,639 night hours)

### Known differences between documents

These are listed so readers can trust the numbers they use:
- The fog-mesh document (02) still gives 150 W/m² cooling and 2.4 L/hr per module. The calculations (00) use the corrected values of **98 W/m²** and **2.8 L/hr**.
- The carbon-capture document (04) describes a cycle of about 120 minutes. The calculations use **2 cycles per day**, which is the lower, more careful figure.
- The storage documents (05) are sized for 1,000 t CO₂ per year. Capture is 79.5 t, so storage has a large margin.
- The dashboard's Magnus constants (17.62 / 243.12) are slightly different from doc 00 (17.625 / 243.04). On this dataset the dew points differ by less than 0.01 °C.

---

## Run it yourself

**Windows (with the ESP32 plugged in)**
1. Install Python 3.11 or newer and tick "Add to PATH".
2. Upload `firmware/skynovax_esp32_dht22/skynovax_esp32_dht22.ino` to the ESP32 with the Arduino IDE.
3. Double-click `software/Setup_SkynovaX.bat` once.
4. Double-click `software/Start_SkynovaX.bat`. The dashboard opens at `http://localhost:8501`.

**Mac / Linux**
```bash
pip install -r software/requirements.txt
python software/SkynovaX_Logger.py            # with the ESP32 connected
streamlit run software/SkynovaX_Dashboard.py  # in a second terminal
```

When the logger runs, it adds new rows to the end of `SkynovaX_Baseline.csv`.

---

## Team

- **Pratham Sumeet Khopkar**: ESP32 firmware, logger and dashboard software, engineering calculations, report and presentation
- **Akshat Suresh Kumar**: design and build of the 1:350 tabletop model

Demo video featured on my LinkedIn: https://www.linkedin.com/in/pratham-khopkar-915722405/
