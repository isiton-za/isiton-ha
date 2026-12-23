"""Constants for the IsItOn? integration."""
from datetime import timedelta

DOMAIN = "isiton"
VERSION = "0.1.1"

BASE_URL = "https://isiton.co.za"
API_URL = f"{BASE_URL}/api"
INGEST_URL = f"{BASE_URL}/ingest/ha"
MANAGE_URL = f"{BASE_URL}/me"

# config entry data
CONF_TOKEN = "token"
CONF_EMAIL = "email"
# options: the grid sensors chosen by the owner (only these are ever read)
CONF_V1 = "grid_voltage_l1"
CONF_V2 = "grid_voltage_l2"
CONF_V3 = "grid_voltage_l3"
CONF_HZ = "grid_frequency"
CONF_GRID = "grid_status"
SENSOR_KEYS = (CONF_V1, CONF_V2, CONF_V3, CONF_HZ, CONF_GRID)

PUSH_INTERVAL = timedelta(minutes=5)       # regular reading
CHANGE_MIN_GAP = timedelta(seconds=30)     # an on/off change is sent at once, at most every 30 s
STALE_AFTER = timedelta(minutes=15)        # a sensor not reported for this long is not used
BUFFER_MAX = 288                           # readings kept while offline (24 h at 5 min); server accepts 2 days
SEND_BATCH = 10                            # oldest-first per cycle (server allows 12 a minute)
STATUS_WAITING = timedelta(minutes=1)      # while waiting for the owner to confirm
STATUS_SHARING = timedelta(minutes=10)
AREA_INTERVAL = timedelta(minutes=5)

# what IsItOn calls the connection
STATES = ["waiting_for_email", "waiting_for_street", "sharing", "paused", "stopped", "expired",
          "service_paused", "unknown", "error"]
WAITING = ("waiting_for_email", "waiting_for_street")
