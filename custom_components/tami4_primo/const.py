from datetime import timedelta

DOMAIN = "tami4_primo"

CONF_FIRMWARE = "firmware"
CONF_CONNECTIVITY_FIRMWARE = "connectivity_firmware"

UPDATE_INTERVAL = timedelta(minutes=5)
BOILING_UPDATE_INTERVAL = timedelta(seconds=30)

# The bar keeps its pairing window open for about two minutes.
PAIRING_WINDOW_SECONDS = 120
