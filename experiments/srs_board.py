"""Demo board: generic SRS (restraint system) control unit on six layers.

Routing test only, made of parts from the KiCad libraries.  It has the usual
blocks of such a unit (main and independent safing controller, deployment
stages, sensors, energy reserve), but the circuit is simplified and never
simulated.  The libraries contain no airbag deployment driver or PSI5 receiver;
general-purpose switches and plain sense inputs stand in for them.  It is NOT
compatible with any vehicle, not a safety design, and must not be used in a car.

Layers: signals on F, In2, In3, B; GND plane on In1, 3.3 V plane on In4.
"""
import argparse
import os

from kicad_lib_project import Part, Project, write_board, write_schematic

R0603, C0603, C0805 = "Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
r = lambda v, a, b, x, y, w=0: Part("Device:R", v, R0603, {1: a, 2: b}, x, y, w)
c = lambda v, a, x, y, w=0, fp=C0603, b="GND": Part("Device:C", v, fp, {1: a, 2: b}, x, y, w)
V, N = "+3V3", "GND"


def low_side(k, x, y):
    n = {"GND": N, "VS": "+5V", "PRG": V, "~{RST}": "DRV_RST", "~{CS}": f"DRV_CS_{k}", "~{FAULT}": f"FAULT_{k}", "MISO": "SPI2_MISO", "SCLK": "SPI2_SCK",
         "MOSI": "SPI2_MOSI", **{f"IN{i}": N for i in range(1, 5)}, **{f"OUT{i}": f"SQ{k}{i}" for i in range(1, 5)}}
    return Part("Power_Management:TLE8104E", "TLE8104E", "", n, x, y, 0)


def high_side(k, x, y):
    return Part("Power_Management:BTS5090-1EJA", "BTS5090-1EJA", "",
                {"GND": N, "IN": f"SAFE_{k}", "DEN": V, "IS": f"IS_{k}", "OUT": f"HS_{k}", "VS": "VER"}, x, y, 0)


def can(k, x, y):
    return Part("Interface_CAN_LIN:MCP2558FD-xSN", "MCP2558FD", "", {"TXD": f"CAN{k}_TX", "RXD": f"CAN{k}_RX", "VSS": N, "VDD": "+5V", "VIO": V,
                                                                      "CANL": f"CAN{k}L", "CANH": f"CAN{k}H", "S": "CAN_S"}, x, y, 90)


def buck(v, fb, k, x, y):
    return Part(f"Regulator_Switching:LMR16006YQ{v}", f"LMR16006YQ{v}", "", {"CB": f"CB{k}", "GND": N, "FB": fb, "~{SHDN}": "VER", "VIN": "VER", "SW": f"SW{k}"}, x, y)


def micro_fit(n, value, nets, x, y, w):
    return Part(f"Connector_Generic:Conn_02x{n // 2:02d}_Top_Bottom", value, f"Connector_Molex:Molex_Micro-Fit_3.0_43045-{n:02d}12_2x{n // 2:02d}_P3.00mm_Vertical",
                {i + 1: net for i, net in enumerate(nets)}, x, y, w)


def swd(k, x, y):
    return Part("Connector_Generic:Conn_01x05", f"SWD {k}", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
                {1: V, 2: f"SWDIO{k}", 3: f"SWCLK{k}", 4: "MRST", 5: N}, x, y, 90)


MCU = {"PF0": "OSC1", "PF1": "OSC2", "PG10": "NRST", "PE4": "WDI", "PC0": "VSENSE", "PC1": "BSENSE", "PC2": "BUCK_D_S", "PC3": "BUCK_P_S", "PA0": "OCS_S",
       "PA1": "SAT1", "PA2": "SAT2", "PA3": "SAT3", "PC4": "SAT4", "PB0": "IS_A", "PB1": "IS_B",
       "PA4": "IMU_CS", "PA5": "SPI1_SCK", "PA6": "SPI1_MISO", "PA7": "SPI1_MOSI", "PC5": "IMU_INT",
       "PE11": "SPI4_CS", "PE12": "SPI4_SCK", "PE13": "SPI4_MISO", "PE14": "SPI4_MOSI",
       "PB13": "SPI2_SCK", "PB14": "SPI2_MISO", "PB15": "SPI2_MOSI", "PD8": "DRV_CS_B", "PD9": "DRV_CS_A", "PD10": "DRV_RST", "PD11": "FAULT_B", "PD12": "FAULT_A",
       "PC10": "SPI3_SCK", "PC11": "SPI3_MISO", "PC12": "SPI3_MOSI", "PD2": "EE_CS", "PD0": "CAN1_RX", "PD1": "CAN1_TX", "PB5": "CAN2_RX", "PB6": "CAN2_TX",
       "PB7": "CAN_S", "PE0": "LIN_TX", "PE1": "LIN_RX", "PD7": "WL", "PA13": "SWDIO1", "PA14": "SWCLK1", "PB8": "BOOT0",
       **dict.fromkeys(("VBAT", "VDD", "VDDA", "VREF+"), V), **dict.fromkeys(("VSS", "VSSA"), N)}
SAFE = {"PF0": "OSC3", "PF1": "OSC4", "PF2": "NRST", "PB3": "SPI4_SCK", "PB4": "SPI4_MISO", "PB5": "SPI4_MOSI", "PA15": "SPI4_CS",
        "PB12": "ACC_CS", "PB13": "ACC_SCK", "PB14": "ACC_MISO", "PB15": "ACC_MOSI", "PA8": "ACC_INT", "PC6": "SAFE_A", "PC7": "SAFE_B", "PB10": "LED_K", "PA13": "SWDIO2", "PA14": "SWCLK2",
        "VBAT": V, "VREF+": V, "VDD": V, "VSS": N}
# function each controller pin must offer in the library: net -> regular expression
FUNCTIONS = {"U1": {"OSC1": "RCC_OSC_IN", "OSC2": "RCC_OSC_OUT", **{f"SPI{k}_{s}": f"SPI{k}_{s}" for k in (1, 2, 3, 4) for s in ("SCK", "MISO", "MOSI")},
                    "CAN1_RX": "FDCAN1_RX", "CAN1_TX": "FDCAN1_TX", "CAN2_RX": "FDCAN2_RX", "CAN2_TX": "FDCAN2_TX", "LIN_TX": "USART1_TX", "LIN_RX": "USART1_RX",
                    **{n: r"ADC\d_IN\d+" for n in ("VSENSE", "BSENSE", "BUCK_D_S", "BUCK_P_S", "OCS_S", "SAT1", "SAT2", "SAT3", "SAT4", "IS_A", "IS_B")}},
             "U8": {"OSC3": "RCC_OSC_IN", "OSC4": "RCC_OSC_OUT", "SPI4_SCK": "SPI1_SCK", "SPI4_MISO": "SPI1_MISO", "SPI4_MOSI": "SPI1_MOSI", "SPI4_CS": "SPI1_NSS",
                    "ACC_SCK": "SPI2_SCK", "ACC_MISO": "SPI2_MISO", "ACC_MOSI": "SPI2_MOSI", "ACC_CS": "SPI2_NSS"}}
XTAL = "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm"
SMA = "Diode_SMD:D_SMA"
COIL = "Inductor_SMD:L_Bourns_SRN6045TA"
PARTS = {
    # supply
    "J1": micro_fit(12, "Bordnetz", ["VBAT", "CAN1H", "CAN2H", "LIN", "BUCK_D", "OCS", N, "CAN1L", "CAN2L", "WLAMP", "BUCK_P", N], 12, 8, 0),
    "D1": Part("Device:D_Schottky", "SS34", SMA, {"K": "VIN", "A": "VBAT"}, 7, 21, 0),
    "C1": c("10u", "VIN", 7, 25.5, 0, C1210),
    "L1": Part("Device:L", "22u", COIL, {1: "VIN", 2: "SW1"}, 7, 32),
    "U11": Part("Regulator_Switching:LMR64010XMF", "LMR64010", "", {"SW": "SW1", "GND": N, "FB": "FB1", "EN": "VIN", "VIN": "VIN"}, 7, 39),
    "D2": Part("Device:D_Schottky", "SS34", SMA, {"K": "VER", "A": "SW1"}, 7, 44, 180),
    "R1": r("200k", "VER", "FB1", 13.5, 38, 90), "R2": r("10k", "FB1", N, 13.5, 43, 90),
    "C2": Part("Device:C_Polarized", "2200u 35V", "Capacitor_SMD:CP_Elec_16x17.5", {1: "VER", 2: N}, 13, 56),
    "C3": Part("Device:C_Polarized", "2200u 35V", "Capacitor_SMD:CP_Elec_16x17.5", {1: "VER", 2: N}, 13, 76),
    "U12": buck("3", V, 2, 21, 37), "C30": c("100n", "CB2", 21, 33.5, 0, C0603, "SW2"), "D4": Part("Device:D_Schottky", "SS14", SMA, {"K": "SW2", "A": N}, 28, 35),
    "L2": Part("Device:L", "22u", COIL, {1: "SW2", 2: V}, 28, 41), "C4": c("22u", V, 34.5, 41, 90, C1210), "C31": c("1u", "VER", 21, 41, 0, C0805),
    "U13": buck("5", "+5V", 3, 28, 56), "C32": c("100n", "CB3", 28, 52.5, 0, C0603, "SW3"), "D5": Part("Device:D_Schottky", "SS14", SMA, {"K": "SW3", "A": N}, 28, 65),
    "L3": Part("Device:L", "33u", COIL, {1: "SW3", 2: "+5V"}, 28, 71), "C5": c("22u", "+5V", 34.5, 71, 90, C1210), "C33": c("1u", "VER", 28, 60, 0, C0805),
    "R3": r("100k", "VER", "VSENSE", 19, 28, 90), "R4": r("10k", "VSENSE", N, 21.5, 28, 90),
    "R5": r("100k", "VIN", "BSENSE", 24, 28, 90), "R6": r("22k", "BSENSE", N, 26.5, 28, 90),
    # main controller
    "U1": Part("MCU_ST_STM32G4:STM32G474VETx", "STM32G474VET6", "", MCU, 58, 36),
    "Y1": Part("Device:Crystal_GND24", "24 MHz", XTAL, {1: "OSC1", 2: N, 3: "OSC2", 4: N}, 41.5, 33, 90),
    "C6": c("12p", "OSC1", 37.5, 31, 180), "C7": c("12p", "OSC2", 37.5, 35, 180),
    "U14": Part("Power_Supervisor:TPS3823-xxDBV", "TPS3823-33", "", {1: "RST_OUT", 2: N, 3: "MRST", 4: "WDI", 5: V}, 43, 27), "R7": r("1k", "RST_OUT", "NRST", 41.5, 38.5, 0),
    # programming: SWD per controller; its reset acts on the supervisor, whose output is push-pull
    "J5": swd(1, 84, 8), "J6": swd(2, 60, 84), "R20": r("10k", "BOOT0", N, 58, 21, 0),
    "C8": c("100n", V, 47.5, 23, 180), "C9": c("100n", V, 69.5, 25, 0), "C10": c("100n", V, 69.5, 46.5, 0), "C11": c("100n", V, 47.5, 47, 180), "C34": c("1u", V, 66, 48, 0),
    # safing controller
    "U8": Part("MCU_ST_STM32G0:STM32G0B1CBTx", "STM32G0B1CBT6", "", SAFE, 58, 62),
    "Y2": Part("Device:Crystal_GND24", "16 MHz", XTAL, {1: "OSC3", 2: N, 3: "OSC4", 4: N}, 46, 62, 90),
    "C23": c("12p", "OSC3", 42, 60, 180), "C24": c("12p", "OSC4", 42, 64, 180), "C25": c("100n", V, 50, 55.5, 180), "C26": c("1u", V, 50, 68.5, 180),
    "U6": Part("Sensor_Motion:LIS331HH", "LIS331HH", "", {"Vdd_IO": V, "Vdd": V, "GND": N, "SCL/SPC": "ACC_SCK", "SDA/SDI": "ACC_MOSI", "SA0/SDO": "ACC_MISO",
                                                           "~{CS}": "ACC_CS", "INT1": "ACC_INT"}, 69, 67),
    "C28": c("100n", V, 73.5, 67, 90),
    "D3": Part("Device:LED", "Status", "LED_SMD:LED_0805_2012Metric", {"K": "LED_K", "A": "LED_A"}, 58, 75), "R13": r("1k", V, "LED_A", 63, 75, 0),
    # sensors and memory
    "U9": Part("Sensor_Motion:LSM6DSM", "LSM6DSM", "", {"SDO/SA0": "SPI1_MISO", "SDX": N, "SCX": N, "INT1": "IMU_INT", "VDDIO": V, "VDD": V, "GND": N,
                                                        "CS": "IMU_CS", "SCL": "SPI1_SCK", "SDA": "SPI1_MOSI"}, 42, 49),
    "C21": c("100n", V, 38, 49, 90),
    "U15": Part("Memory_EEPROM:M95256-WMN6P", "M95256", "", {"~{S}": "EE_CS", "Q": "SPI3_MISO", "~{W}": V, "VSS": N, "D": "SPI3_MOSI", "C": "SPI3_SCK", "~{HOLD}": V, "VCC": V}, 76, 23),
    "C22": c("100n", V, 76, 27, 0),
    # deployment stages
    "U2": low_side("A", 85, 38), "U3": low_side("B", 85, 60), "U4": high_side("A", 97, 24), "U5": high_side("B", 97, 74),
    "J2": micro_fit(8, "Zuendkreise A", ["SQA1", "SQA2", "SQA3", "SQA4", *["HS_A"] * 4], 104, 32, 270),
    "J3": micro_fit(8, "Zuendkreise B", ["SQB1", "SQB2", "SQB3", "SQB4", *["HS_B"] * 4], 104, 54, 270),
    "C12": c("1u", "VER", 90, 24, 0, C0805), "C13": c("1u", "VER", 90, 74, 0, C0805), "C14": c("100n", "+5V", 76.5, 36, 90), "C15": c("100n", "+5V", 76.5, 58, 90),
    "R14": r("1k", "IS_A", N, 90, 21, 0), "R15": r("1k", "IS_B", N, 90, 77, 0),
    # bus interfaces, lamp, switch inputs
    "U7": can(1, 36, 8), "U10": can(2, 44, 8),
    "U16": Part("Interface_CAN_LIN:TJA1021xT", "TJA1021T", "", {"RXD": "LIN_RX", "~{SLP}": V, "~{WAKE}": "VIN", "TXD": "LIN_TX", "GND": N, "LIN": "LIN", "VBAT": "VIN"}, 52, 8, 90),
    "R8": r("120", "CAN1H", "CAN1L", 36, 2.5, 0), "R9": r("120", "CAN2H", "CAN2L", 44, 2.5, 0),
    "C16": c("100n", "+5V", 36, 14, 0), "C17": c("100n", "+5V", 44, 14, 0), "C18": c("1u", "VIN", 52, 14, 0), "C35": c("100n", V, 40, 17, 0),
    "Q1": Part("Transistor_FET:2N7002", "2N7002", "", {"G": "WL", "S": N, "D": "WLAMP"}, 30, 21),
    "R10": r("10k", "BUCK_D", "BUCK_D_S", 20, 22, 90), "R11": r("10k", "BUCK_P", "BUCK_P_S", 22.5, 22, 90), "R12": r("10k", "OCS", "OCS_S", 25, 22, 90),
    # satellite sensors: supply and current sense
    "J4": micro_fit(8, "Satelliten", ["SAT1", "SAT2", "SAT3", "SAT4", *["+5V"] * 4], 66, 8, 0),
    "R16": r("100", "SAT1", N, 62, 17, 90), "R17": r("100", "SAT2", N, 65, 17, 90), "R18": r("100", "SAT3", N, 68, 17, 90), "R19": r("100", "SAT4", N, 71, 17, 90),
}
GROUPS = [
    ("Bordnetz, Verpolschutz, Boost 25 V, Energiereserve", ["J1", "D1", "C1", "L1", "U11", "D2", "R1", "R2", "C2", "C3", "R3", "R4", "R5", "R6"]),
    ("Wandler 3,3 V und 5 V", ["U12", "C30", "D4", "L2", "C4", "C31", "U13", "C32", "D5", "L3", "C5", "C33"]),
    ("CAN-FD, LIN", ["U7", "U10", "U16", "R8", "R9", "C16", "C17", "C18", "C35"]),
    ("Hauptcontroller, Quarz, Watchdog", ["U1", "Y1", "C6", "C7", "U14", "R7", "C8", "C9", "C10", "C11", "C34", "J5", "R20"]),
    ("IMU, Crash-Speicher", ["U9", "C21", "U15", "C22"]),
    ("Sicherungscontroller mit eigenem Sensor", ["U8", "Y2", "C23", "C24", "C25", "C26", "U6", "C28", "D3", "R13", "J6"]),
    ("Gurtschloss, Sitzbelegung, Warnlampe", ["R10", "R11", "R12", "Q1"]),
    ("Zuendkreise A", ["U2", "U4", "J2", "C12", "C14", "R14"]),
    ("Zuendkreise B", ["U3", "U5", "J3", "C13", "C15", "R15"]),
    ("Satellitensensoren", ["J4", "R16", "R17", "R18", "R19"]),
]
DESIGN = Project("srs", "SRS-Steuergeraet, generisch (Routing-Beispiel)", "Nicht fahrzeugkompatibel, kein Sicherheitsentwurf, nicht simuliert",
                 (112, 88), 6, [("GND", "In1.Cu"), ("+3V3", "In4.Cu")], PARTS, GROUPS, ("GND", "+3V3", "+5V", "VER", "VIN"),
                 {"Zuendung": ((0.5, 0.2, 0.8, 0.4), ["SQ[AB][1-4]", "HS_[AB]", "VER"]), "Power": ((0.5, 0.2, 0.8, 0.4), ["VBAT", "VIN", "SW[123]"]),
                  "V5": ((0.4, 0.2, 0.6, 0.3), ["+5V"])})

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="project folder")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    write_schematic(DESIGN, a.out)
    write_board(DESIGN, a.out, "srs_ungeroutet")
    print(len({n for p in PARTS.values() for n in p.nets.values()}), "nets,", len(PARTS), "parts")
