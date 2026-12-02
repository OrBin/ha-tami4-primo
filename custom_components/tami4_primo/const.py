from datetime import timedelta

DOMAIN = "tami4_primo"

CONF_FIRMWARE = "firmware"
CONF_CONNECTIVITY_FIRMWARE = "connectivity_firmware"

CONF_POLL_INTERVAL = "poll_interval"
DEFAULT_POLL_MINUTES = 5
MIN_POLL_MINUTES = 1
MAX_POLL_MINUTES = 60
BOILING_UPDATE_INTERVAL = timedelta(seconds=30)
# Also catches a daylight saving change within an hour.
CLOCK_SYNC_INTERVAL = timedelta(hours=1)

# The bar keeps its pairing window open for about two minutes.
PAIRING_WINDOW_SECONDS = 120
