"""Constants for the Spora integration."""

DOMAIN = "spora"
VERSION = "0.8.5"

# The integration is a public client: this id is all it presents when linking.
CLIENT_ID = "spora-home-assistant"

# Where Spora is. A `spora:` section in configuration.yaml may name other
# addresses, for testing: then all three, and only https outside the local network.
CONF_CONNECTOR_URL = "connector_url"
CONF_AUTHORIZE_URL = "authorize_url"
CONF_TOKEN_URL = "token_url"
URL_KEYS = (CONF_CONNECTOR_URL, CONF_AUTHORIZE_URL, CONF_TOKEN_URL)
# The Spora app, for the links out of Home Assistant ("Visit", and after linking).
# Optional in that section.
CONF_APP_URL = "app_url"
SPORA_URLS = {
    CONF_CONNECTOR_URL: "https://ha.sporanetwork.ai",
    CONF_AUTHORIZE_URL: "https://link.sporanetwork.ai/oauth/ha/authorize",
    CONF_TOKEN_URL: "https://link.sporanetwork.ai/oauth/ha/token",
}
SPORA_APP_URL = "https://app.sporanetwork.ai"

# How often things happen (seconds).
# Readings go out in one bundle at most once a minute, and only when a followed
# sensor changed.
FLUSH_SECONDS = 60
# A fixed check-in, never a faster pace set by Spora right after linking: the
# first readings may take up to five minutes after the first choice, and
# nothing can get stuck on a fast pace.
HEARTBEAT_SECONDS = 300
REDESCRIBE_DELAY_SECONDS = 60

DESCRIBE_PAGE_SIZE = 200
# The most sensors a description holds (Spora's ceiling per home).
DESCRIBE_MAX_SENSORS = 2000
STATES_BATCH_SIZE = 500
HISTORY_BATCH_SIZE = 500
HISTORY_DAYS = 90
QUEUE_MAX = 5000
# Linked, but no sensor chosen for this long: a notice in Home Assistant's
# Repairs sends the member to the Spora app. It goes away by itself.
NO_SENSORS_NOTICE_SECONDS = 900
ISSUE_NO_SENSORS = "no_sensors_followed"
# Spora's "update required" and "update recommended":
# fixed codes, shown with the integration's own sentences, never text from Spora.
ISSUE_UPDATE_REQUIRED = "update_required"
ISSUE_UPDATE_RECOMMENDED = "update_recommended"
NOTICE_UPDATE_RECOMMENDED = "update_recommended"
REQUEST_TIMEOUT_SECONDS = 20
# "Slow down, try again in N": what Spora asks, between a minute and an hour.
SLOW_DOWN_MIN_SECONDS = 60
SLOW_DOWN_MAX_SECONDS = 3600
# The followed sensors listed on the "Followed sensors" entry.
FOLLOWED_LIST_MAX = 100
