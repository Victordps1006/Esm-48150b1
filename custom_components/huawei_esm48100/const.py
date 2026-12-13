"""Constants for the Huawei ESM-48100 integration."""

from homeassistant.const import Platform

DOMAIN = "huawei_esm48100"
PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
]

CONF_CONNECTION_TYPE = "connection_type"
CONF_SERIAL_PORT = "serial_port"
CONF_BAUDRATE = "baudrate"
CONF_PARITY = "parity"
CONF_STOPBITS = "stopbits"
CONF_SLAVE_ADDRESSES = "slave_addresses"
CONF_RESPONSE_TIMEOUT = "response_timeout"
CONF_CONNECT_TIMEOUT = "connect_timeout"
CONF_ENABLE_CONTROLS = "enable_control_entities"
CONF_SCAN_ADDRESSES = "scan_addresses"
CONF_SCAN_ROUNDS = "scan_rounds"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_KEEPALIVE_INTERVAL = "keepalive_interval"
CONF_FULL_VOLTAGE = "full_voltage"
CONF_MODULE_CAPACITY = "module_capacity_kwh"

CONNECTION_SERIAL = "serial"
CONNECTION_TCP = "tcp"

DEFAULT_BAUDRATE = 9600
DEFAULT_PARITY = "N"
DEFAULT_STOPBITS = 1
DEFAULT_TCP_PORT = 5020
DEFAULT_RESPONSE_TIMEOUT = 3.0
DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_SLAVE_ADDRESSES = "0xD6"
DEFAULT_UPDATE_INTERVAL = 30
DEFAULT_ENABLE_CONTROLS = False
DEFAULT_RECOVERY_TIMEOUT = 60.0
DEFAULT_KEEPALIVE_INTERVAL = 10.0
DEFAULT_SCAN_ROUNDS = 14
DEFAULT_SCAN_RESPONSE_TIMEOUT = 0.3

# Casa Driebes additions
DEFAULT_FULL_VOLTAGE = 53.0
DEFAULT_MODULE_CAPACITY = 7.2
FULL_DELAY_SECONDS = 600
MODULE_FULL_CURRENT_A = 0.5
BANK_FULL_CURRENT_A = 2.0
# A module only counts as full with its highest cell at or above this.
# Real ESM-48150B1: cells stop at 3.50-3.54 V; 3.30 V in mid range.
CELL_FULL_VOLTAGE = 3.45
# A learned offset above this is treated as a misdetection.
MAX_SOC_OFFSET = 40
LIFETIME_READ_EVERY = 20
INITIAL_RETRY_DELAY = 2.0
REGISTER_MODULE_MODE = 0x000E
REGISTER_LIFETIME_WH = 0x0342
MODULE_MODES = {
    0: "hibernating",
    1: "low_power",
    2: "charge",
    3: "discharge",
    4: "standby",
}
STORAGE_VERSION = 1
