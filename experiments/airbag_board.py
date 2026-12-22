"""Demo board: airbag control unit as an unrouted KiCad project (routing test only).

Block structure of a real unit: 12 V input with reverse protection, boost
converter and energy reserve capacitor, buck regulator 3.3 V, MCU (LQFP-48),
4-loop squib driver (SO-28) on SPI, safing line, accelerometer, CAN
transceiver, watchdog, crash LED, connectors.  Pin assignments are invented,
values are placeholders: NOT a safety design and not for real use.
Placement is by hand.  70 x 50 mm.  Four layers: signals outside, GND plane on
In1, 3.3 V plane on In2; two layers: GND plane on the back.
"""
import argparse
import os

from kicad_project import Design, qfp, so, two, write_board, write_schematic

C0603, C0805, ELKO = two(1.5, 0.75, 0.9), two(2, 1, 1.5), two(8, 3, 3)
SMA, IND, XTAL = two(4, 1.75, 2), two(5, 2, 4), two(4, 1.75, 2)
SOT23, SOT6 = {"1": (-1, -1, 1, .6), "2": (-1, 1, 1, .6), "3": (1, 0, 1, .6)}, so(6, 1, 2.5, 1, .6)
SO8, SO28, QFP48 = so(8, 1.25, 5.5, 1.5, .6), so(28, 1.25, 9.5, 1.75, .6), qfp(48, .5, 8.5, 1.5, .3)
CON = lambda n: {str(i + 1): ((i - (n - 1) / 2) * 2.5, 0, 1.75, 1.75) for i in range(n)}
# GPIOs are assigned in the order in which the other chips need them
mcu = {1: "V33", 2: "OSC1", 3: "OSC2", 4: "NRST", 5: "GND", 6: "V33", 7: "WDI", 8: "VSENSE",
       17: "ACC_INT", 18: "ACC_MOSI", 19: "ACC_MISO", 20: "ACC_SCK", 21: "ACC_CS", 23: "GND", 24: "V33",
       26: "FIRE_EN", 27: "SAFE_EN", 28: "SQ_MOSI", 29: "SQ_MISO", 30: "SQ_SCK", 31: "SQ_CS", 35: "GND", 36: "V33",
       37: "LED_K", 42: "CAN_RX", 43: "CAN_TX", 44: "CAN_STB", 47: "GND", 48: "V33"}
squib = ["SQ_CS", "SQ_SCK", "SQ_MISO", "SQ_MOSI", "SAFE_EN", "FIRE_EN", "V33", "GND", None, None, None, "VER", "VER", "GND",
         "GND", "SQ4M", "SQ4P", "GND", "SQ3M", "SQ3P", "VER", "VER", "SQ2M", "SQ2P", "GND", "SQ1M", "SQ1P", "GND"]
# ref: (footprint, value, nets by pin, x, y, angle)
PARTS = {
    "J1": (CON(4), "Fahrzeug", ["VBAT", "CANH", "CANL", "GND"], 12, 4, 0),
    "J2": (CON(8), "Zuendkreise", ["SQ4M", "SQ4P", "SQ3M", "SQ3P", "SQ2M", "SQ2P", "SQ1M", "SQ1P"], 66, 26, 90),
    "D1": (SMA, "Verpolschutz", ["VIN", "VBAT"], 5, 11, 90),
    "C1": (C0805, "10u", ["VIN", "GND"], 9, 15, 0),
    "L1": (IND, "47u", ["VIN", "SW1"], 6, 21, 0),
    "U5": (SOT6, "Boost 25V", ["SW1", "GND", "FB1", "VIN", "VIN", None], 6, 27, 0),
    "D2": (SMA, "Schottky", ["VER", "SW1"], 7, 32, 180),
    "R1": (C0603, "200k", ["VER", "FB1"], 12, 27, 90),
    "R2": (C0603, "10k", ["FB1", "GND"], 14.5, 23, 90),
    "C2": (ELKO, "2200u", ["VER", "GND"], 10, 44, 0),
    "U4": (SOT6, "Buck 3V3", ["VER", "GND", "VER", "V33", "SW2", None], 20, 38, 0),
    "L2": (IND, "22u", ["SW2", "V33"], 27, 43, 0),
    "C3": (C0805, "22u", ["V33", "GND"], 34, 43, 0),
    "R3": (C0603, "100k", ["VER", "VSENSE"], 20, 31, 90),
    "R4": (C0603, "10k", ["VSENSE", "GND"], 20, 27, 90),
    "U1": (QFP48, "MCU", [mcu.get(i + 1) for i in range(48)], 33, 25, 0),
    "Y1": (XTAL, "16 MHz", ["OSC1", "OSC2"], 22, 20, 90),
    "C4": (C0603, "12p", ["OSC1", "GND"], 18, 17, 180),
    "C5": (C0603, "12p", ["OSC2", "GND"], 18, 22.5, 180),
    "C6": (C0603, "100n", ["V33", "GND"], 25.5, 16, 180),
    "C7": (C0603, "100n", ["V33", "GND"], 40.5, 16.5, 0),
    "C8": (C0603, "100n", ["V33", "GND"], 40, 34, 0),
    "U2": (SO28, "4x Zuendtreiber", squib, 52, 27, 0),
    "C9": (C0805, "1u", ["VER", "GND"], 47, 40, 0),
    "C10": (C0603, "100n", ["V33", "GND"], 44, 11, 0),
    "U3": (SO8, "CAN", ["CAN_TX", "GND", "V33", "CAN_RX", None, "CANL", "CANH", "CAN_STB"], 30, 9, 90),
    "R5": (C0603, "120", ["CANH", "CANL"], 22, 7, 90),
    "U6": (so(8, .75, 3, 1, .4), "Accel", ["ACC_CS", "ACC_SCK", "ACC_MISO", "ACC_MOSI", "ACC_INT", "GND", "GND", "V33"], 29, 36, 90),
    "U7": (SOT23, "Watchdog", ["WDI", "GND", "NRST"], 26, 30.5, 90),
    "R6": (C0603, "10k", ["NRST", "V33"], 22, 34, 90),
    "D3": (C0805, "LED", ["LED_A", "LED_K"], 58, 5, 0),
    "R7": (C0603, "1k", ["V33", "LED_A"], 52, 5, 0),
}
PARTS["U6"] = (*PARTS["U6"][:3], 40, 40, 0)
PARTS["C9"] = (*PARTS["C9"][:3], 50, 39, 0)


KIND = {"C0603": C0603, "C0805": C0805, "ELKO_8": ELKO, "SMA": SMA, "IND_5": IND, "XTAL_4": XTAL, "SOT23": SOT23, "SOT23-6": SOT6,
        "SO-8": SO8, "SO-28": SO28, "LQFP-48": QFP48, "CON_4": CON(4), "CON_8": CON(8), "LGA_8": so(8, .75, 3, 1, .4)}
PINS = {
    "U1": {i + 1: n or f"GPIO{i + 1}" for i, n in enumerate(PARTS["U1"][2])},
    "U2": dict(enumerate(["CS", "SCK", "MISO", "MOSI", "SAFE", "FIRE", "VDD", "GND", "NC1", "NC2", "NC3", "VER", "VER", "GND", "GND",
                          "SQ4-", "SQ4+", "GND", "SQ3-", "SQ3+", "VER", "VER", "SQ2-", "SQ2+", "GND", "SQ1-", "SQ1+", "GND"], 1)),
    "U3": dict(enumerate(["TXD", "GND", "VCC", "RXD", "NC", "CANL", "CANH", "STB"], 1)),
    "U4": dict(enumerate(["VIN", "GND", "EN", "FB", "SW", "NC"], 1)),
    "U5": dict(enumerate(["SW", "GND", "FB", "EN", "VIN", "NC"], 1)),
    "U6": dict(enumerate(["CS", "SCK", "MISO", "MOSI", "INT", "GND", "GND", "VDD"], 1)),
    "U7": dict(enumerate(["WDI", "GND", "RESET"], 1)),
    "J1": dict(enumerate(["VBAT", "CANH", "CANL", "GND"], 1)),
    "J2": dict(enumerate(["SQ4-", "SQ4+", "SQ3-", "SQ3+", "SQ2-", "SQ2+", "SQ1-", "SQ1+"], 1)),
}
GROUPS = [("Eingang, Verpolschutz, Boost 25 V, Energiereserve", 12, 12, 176, 88), ("Buck 3,3 V", 12, 104, 176, 60),
          ("Mikrocontroller, Quarz, Watchdog", 192, 12, 116, 152), ("CAN", 312, 12, 96, 70), ("Beschleunigungssensor", 312, 86, 96, 78),
          ("Zuendkreise", 12, 168, 280, 116), ("Crash-LED", 312, 168, 96, 56)]
POS = {"J1": (42, 44), "D1": (72, 30), "C1": (78, 48), "L1": (108, 30), "U5": (114, 56), "D2": (145, 30), "R1": (150, 50), "R2": (150, 66),
       "C2": (150, 81), "U4": (45, 130), "L2": (85, 120), "C3": (120, 120), "R3": (120, 136), "R4": (120, 150),
       "U1": (250, 68), "Y1": (214, 126), "C4": (214, 140), "C5": (214, 154), "C6": (252, 126), "C7": (252, 140), "C8": (252, 154),
       "U7": (288, 130), "R6": (288, 154), "U3": (360, 36), "R5": (340, 66), "C10": (380, 66), "U6": (360, 116),
       "U2": (100, 222), "J2": (200, 215), "C9": (250, 215), "D3": (380, 195), "R7": (340, 195)}
SYMBOLS = {"U1": "MCU_LQFP48", "U2": "Squib_Driver", "U3": "CAN_Transceiver", "U4": "Buck", "U5": "Boost", "U6": "Accelerometer",
           "U7": "Watchdog", "J1": "Conn_4", "J2": "Conn_8"}
DESIGN = Design("airbag", "Airbag-Steuergeraet (Routing-Beispiel)", "Kein Sicherheitsentwurf, Pinbelegung erfunden", (70, 50), 4,
                {4: [("GND", "In1.Cu"), ("V33", "In2.Cu")], 2: [("GND", "B.Cu")]}, KIND, PARTS, PINS, SYMBOLS,
                {"GND", "V33", "VER", "VIN"},
                {"Zuendung": ((0.5, 0.2, 0.8, 0.4), ["SQ[1-4]*", "VER"]), "Power": ((0.5, 0.2, 0.8, 0.4), ["VBAT", "VIN", "SW?"])},
                GROUPS, POS, (24, 94), polarized=("C2",), leds=("D3",))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="project folder")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    write_board(DESIGN, a.out + "/airbag_ungeroutet")
    write_board(DESIGN, a.out + "/airbag_2lagen_ungeroutet", 2)
    write_schematic(DESIGN, a.out + "/airbag.kicad_sch")
    print(len(DESIGN.nets), "nets,", len(PARTS), "parts")
