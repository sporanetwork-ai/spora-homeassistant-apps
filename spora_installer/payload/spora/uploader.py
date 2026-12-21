"""What runs while the integration is set up: describe, follow, send, stay in touch."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
    issue_registry as ir,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import (
    SporaApi,
    SporaApiError,
    SporaAuthError,
    SporaKeyStillRefused,
    SporaRefused,
    SporaSlowDown,
    SporaUpdateRequired,
)
from .const import (
    DOMAIN,
    FLUSH_SECONDS,
    FOLLOWED_LIST_MAX,
    HEARTBEAT_SECONDS,
    HISTORY_BATCH_SIZE,
    HISTORY_DAYS,
    ISSUE_NO_SENSORS,
    ISSUE_UPDATE_RECOMMENDED,
    ISSUE_UPDATE_REQUIRED,
    NO_SENSORS_NOTICE_SECONDS,
    NOTICE_UPDATE_RECOMMENDED,
    QUEUE_MAX,
    REDESCRIBE_DELAY_SECONDS,
    STATES_BATCH_SIZE,
    VERSION,
)
from .describe import async_build_description
from .logic import (
    HISTORY_UNIT_BY_CLASS,
    HISTORY_UNITS,
    StateQueue,
    area_for,
    area_ids,
    diff_selection,
    fingerprint,
    history_rows,
    is_v1_kind,
    pages,
    reported_last_sent,
    state_item,
)

_LOGGER = logging.getLogger(__name__)

# Whose changes are on/off states (the rest are measured values or totals).
ONOFF_DOMAINS = frozenset({"binary_sensor", "light", "switch"})

REGISTRY_EVENTS = (
    "entity_registry_updated",
    "device_registry_updated",
    "area_registry_updated",
    "floor_registry_updated",
)


class SporaUploader:
    """Keeps Spora up to date about this home. Read-only: it never controls anything."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SporaApi) -> None:
        self.hass = hass
        self.entry = entry
        self.api = api
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._history_sent: set[str] = set()
        # What Spora asked to follow (fingerprints), and what that is here: each
        # one found in this Home Assistant's own records, never taken from Spora.
        self._wanted: set[str] = set()
        self._selection: dict[str, str] = {}  # entity_id -> fingerprint
        self._ignored_logged: set[str] = set()
        self._selection_version: int | None = None
        # Past values owed after a failure that may pass next time (by fingerprint).
        self._history_owed: set[str] = set()
        self._described = False
        self._queue = StateQueue(QUEUE_MAX)
        self._unsub_states: CALLBACK_TYPE | None = None
        self._unsub_redescribe: CALLBACK_TYPE | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self.last_error: str | None = None
        # Spora refused the key: nothing is sent until the member links again
        # (re-linking reloads the entry, which starts a fresh uploader).
        self.refused = False
        # What the status entities show. Kept from the exchanges that happen
        # anyway: showing it never makes a call to Spora.
        self.app_url: str | None = None  # the Spora app, for the "Visit" link
        self.connected: bool | None = None  # None until the first exchange
        self.last_sent: datetime | None = None  # moves at most every five minutes
        self.waiting = 0  # readings still queued after the last send attempt
        self._status_listeners: list[CALLBACK_TYPE] = []
        self._status_shown: tuple[Any, ...] | None = None
        # Since when Spora is linked here but follows nothing (kept across restarts).
        self._empty_since: datetime | None = None
        self._refreshing = False
        self._flushing = False  # one bundle at a time: two would send, then drop, the same items
        # One description at a time: Spora replaces its catalogue with each one, and
        # two interleaved runs would each leave it half done. A change that arrives
        # while one is on its way is described once that one has ended.
        self._describing = False
        self._describe_again = False
        self._stopped = False
        # What Spora's answers mean (api.py): it needs a newer integration (bundles,
        # past values, descriptions and the selection stop; the check-in goes
        # on), or asks to wait (every call waits). Nothing is dropped by either.
        self._update_required = False
        self._wait_until: datetime | None = None
        # The last description was refused for good: it is not tried at the
        # check-ins, only at the next change, restart or "describe again".
        self._describe_refused = False
        # What the Connection entry shows besides on/off (fixed codes) and how
        # many messages Spora refused for good since the start.
        self.problem: str | None = None
        self.refused_messages = 0

    # ——— lifecycle ———

    async def async_start(self) -> None:
        stored = await self._store.async_load() or {}
        self._history_sent = set(stored.get("history_sent", []))
        self._empty_since = dt_util.parse_datetime(stored["empty_since"]) if stored.get("empty_since") else None
        self._unsubs.append(
            async_track_time_interval(self.hass, self._async_flush, timedelta(seconds=FLUSH_SECONDS))
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._async_heartbeat, timedelta(seconds=HEARTBEAT_SECONDS))
        )
        for event_type in REGISTRY_EVENTS:
            self._unsubs.append(self.hass.bus.async_listen(event_type, self._registry_changed))
        # Never hold up Home Assistant's start: the first exchange waits for it.
        self._unsubs.append(async_at_started(self.hass, self._async_first_sync))

    async def async_stop(self) -> None:
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        if self._unsub_redescribe:
            self._unsub_redescribe()
            self._unsub_redescribe = None

    # ——— status (for the entities; no call to Spora) ———

    @property
    def followed(self) -> int:
        """How many entities Spora follows in this home."""
        return len(self._selection)

    @property
    def followed_entities(self) -> list[str]:
        """The entities Spora follows, for the "Followed sensors" entry (the first ones)."""
        return sorted(self._selection)[:FOLLOWED_LIST_MAX]

    @callback
    def async_add_status_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call `listener` when a shown value changes. Returns the way to stop."""
        self._status_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._status_listeners:
                self._status_listeners.remove(listener)

        return _remove

    @callback
    def _status(self, *, ok: bool | None = None, sent: bool = False) -> None:
        """Note how an exchange went and tell the entities if something they show changed."""
        if ok is not None:
            self.connected = ok
        if sent:
            self.last_sent = reported_last_sent(self.last_sent, dt_util.utcnow())
        self.waiting = len(self._queue) if self.connected is False else 0
        shown = (self.connected, self.last_sent, tuple(sorted(self._selection)), self.waiting, self.problem,
                 self.refused_messages)
        if shown == self._status_shown:
            return
        self._status_shown = shown
        for listener in list(self._status_listeners):
            listener()

    # ——— a reminder when nothing is followed (local; no call to Spora) ———

    def _stored(self) -> dict[str, Any]:
        return {
            "history_sent": sorted(self._history_sent),
            "empty_since": self._empty_since.isoformat() if self._empty_since else None,
        }

    @callback
    def _check_followed(self) -> None:
        """Linked but nothing chosen for a while: say so in Home Assistant's Repairs."""
        if self._selection_version is None:
            return  # Spora has not told us the selection: nothing to conclude
        if self.followed > 0:
            if self._empty_since is not None:
                self._empty_since = None
                self._store.async_delay_save(self._stored, 5)
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_NO_SENSORS)
            return
        now = dt_util.utcnow()
        if self._empty_since is None:
            self._empty_since = now
            self._store.async_delay_save(self._stored, 5)
            return
        if (now - self._empty_since).total_seconds() < NO_SENSORS_NOTICE_SECONDS:
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_NO_SENSORS,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="no_sensors_followed" if self.app_url else "no_sensors_followed_no_link",
            translation_placeholders={"app_url": self.app_url} if self.app_url else None,
            learn_more_url=self.app_url,
        )

    # ——— describe ———

    async def _async_first_sync(self, _hass: HomeAssistant) -> None:
        await self._async_listen_to_energy_setup()
        await self._async_describe()
        await self._async_heartbeat(dt_util.utcnow())

    async def _async_listen_to_energy_setup(self) -> None:
        """A change to Home Assistant's Energy page (the grid meter, solar…) is described too."""
        try:
            from homeassistant.components.energy.data import async_get_manager  # noqa: PLC0415

            manager = await async_get_manager(self.hass)
        except Exception as err:  # noqa: BLE001 - without it, the next change of another kind still describes
            _LOGGER.debug("Not listening to the energy setup: %s", err)
            return

        async def _changed() -> None:
            # Home Assistant offers no way to stop listening: after an unload this
            # listener stays behind and does nothing.
            if not self._stopped:
                self._schedule_describe()

        manager.async_listen_updates(_changed)

    async def _async_describe(self, _now: datetime | None = None) -> None:
        self._unsub_redescribe = None
        if self.refused or self._stopped:
            return
        if not self._may_send(heartbeat=False):
            self._described = False  # described again once sending may go on
            return
        if self._describing:
            self._describe_again = True
            return
        self._describing = True
        try:
            for page in await async_build_description(self.hass):
                self._note_answer(await self.api.describe(page))
            self._described = True
            self._describe_refused = False
            self._clear_problem("description_refused")
            self.last_error = None
            self._status(ok=True)
        except SporaRefused as err:
            # Refused for good: the description ends here, no further page, and
            # the check-ins do not try it again.
            self._described = True
            self._describe_refused = True
            self._refused_for_good(err, "description")
            self.problem = "description_refused"
            self._status()
        except SporaApiError as err:
            self._described = False
            self._failed(err, "Describe failed, will retry")
        finally:
            self._describing = False
        if self._describe_again:
            self._describe_again = False
            self._schedule_describe()

    @callback
    def _schedule_describe(self) -> None:
        """Describe again once things settle: one description for a burst of changes."""
        if self._unsub_redescribe:
            self._unsub_redescribe()
        self._unsub_redescribe = async_call_later(self.hass, REDESCRIBE_DELAY_SECONDS, self._async_describe)

    @callback
    def _registry_changed(self, event: Event) -> None:
        """Something was added, renamed or moved: describe again, once things settle."""
        if self._is_our_own(event):
            return  # Spora's status entities are never described: nothing to send
        self._schedule_describe()
        if event.event_type == "entity_registry_updated" and self._wanted:
            # A renamed entity id: follow it under its new name at once – found
            # here by its fingerprint, without waiting for Spora.
            self.hass.async_create_task(self._async_follow_wanted(), eager_start=False)

    def _is_our_own(self, event: Event) -> bool:
        """A registry change about Spora's own status entities or its service entry."""
        try:
            entity_id = event.data.get("entity_id")
            if entity_id:
                entry = er.async_get(self.hass).async_get(entity_id)
                return entry is not None and entry.platform == DOMAIN
            device_id = event.data.get("device_id")
            if device_id:
                device = dr.async_get(self.hass).async_get(device_id)
                return device is not None and any(i[0] == DOMAIN for i in device.identifiers)
        except Exception:  # noqa: BLE001 - when in doubt, describe again
            return False
        return False

    # ——— a new selection, from any answer ———

    @callback
    def _note_answer(self, answer: dict[str, Any], *, heartbeat: bool = False) -> None:
        """What every normal answer can say besides its own content.

        A new selection version (fetched at once), "update recommended" (a notice
        while the answers carry it), "describe your home again", and – on a
        check-in – the end of "update required". Fields it does not know are
        ignored.
        """
        if not isinstance(answer, dict):
            return
        if heartbeat and self._update_required:
            self._update_required = False
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_UPDATE_REQUIRED)
            self._clear_problem("update_required")
            _LOGGER.info("Spora accepts this integration again; sending goes on")
        notices = answer.get("notices")
        if isinstance(notices, list) and NOTICE_UPDATE_RECOMMENDED in notices:
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_UPDATE_RECOMMENDED, is_fixable=False, is_persistent=False,
                severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_UPDATE_RECOMMENDED,
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_UPDATE_RECOMMENDED)
        if answer.get("describe") is True and not self._unsub_redescribe:
            self._schedule_describe()  # at most one a minute: the timer gathers them
        version = answer.get("selectionVersion")
        if version is None or self._selection_version is None or version == self._selection_version:
            return  # nothing new, or the heartbeat has not read the selection yet
        if not self._refreshing:
            self.hass.async_create_task(self._async_refresh_selection_quietly(), eager_start=False)

    # ——— what a failure means (api.py) ———

    def _may_send(self, *, heartbeat: bool) -> bool:
        """Whether a call may go out now: not while Spora asked to wait; only the
        check-in while Spora needs a newer integration."""
        if self._wait_until is not None:
            if dt_util.utcnow() < self._wait_until:
                return False
            self._wait_until = None
            self._clear_problem("slowed_down")
        return heartbeat or not self._update_required

    def _clear_problem(self, code: str) -> None:
        if self.problem == code:
            self.problem = None

    def _failed(self, err: SporaApiError, what: str) -> None:
        """A call failed: note why, and do what the answer asks. Nothing is dropped here."""
        if isinstance(err, SporaAuthError):
            self._auth_failed()
            return
        self.last_error = str(err)
        if isinstance(err, SporaUpdateRequired):
            if not self._update_required:
                _LOGGER.warning("Spora needs a newer version of this integration; sending stops until it is updated")
            self._update_required = True
            self.problem = "update_required"
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_UPDATE_REQUIRED, is_fixable=False, is_persistent=False,
                severity=ir.IssueSeverity.ERROR, translation_key=ISSUE_UPDATE_REQUIRED,
            )
        elif isinstance(err, SporaSlowDown):
            self._wait_until = dt_util.utcnow() + timedelta(seconds=err.retry_after)
            self.problem = "slowed_down"
            _LOGGER.info("Spora asks to wait %d seconds", err.retry_after)
        elif isinstance(err, SporaKeyStillRefused):
            if self.problem != "key_refused":
                _LOGGER.warning("Spora refused this home's key after a renewal; readings are kept and sent later")
            self.problem = "key_refused"
        self._status(ok=False)
        _LOGGER.debug("%s: %s", what, err)

    def _refused_for_good(self, err: SporaRefused, what: str) -> None:
        """Spora said a message is wrong: it is dropped, counted and logged."""
        self.refused_messages += 1
        self.last_error = str(err)
        _LOGGER.warning("Spora refused a %s for good (%s); it is dropped", what, err.status)

    async def _async_refresh_selection_quietly(self) -> None:
        try:
            await self._async_refresh_selection()
            self._check_followed()
        except SporaRefused as err:
            self._refused_for_good(err, "selection read")
        except SporaApiError as err:
            self._failed(err, "Reading the new selection failed; the next check tries again")

    # ——— selection ———

    async def _async_refresh_selection(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            await self._async_read_selection()
        finally:
            self._refreshing = False

    async def _async_read_selection(self) -> None:
        if not self._may_send(heartbeat=False):
            return
        data = await self.api.selection()
        self._wanted = {
            e["id"] for e in data.get("entities", []) if isinstance(e, dict) and isinstance(e.get("id"), str)
        }
        self._selection_version = data.get("version")
        await self._async_follow_wanted()

    def _resolve_wanted(self) -> dict[str, str]:
        """What Spora asked to follow, as it is here: entity id → fingerprint.

        Only an entry of this Home Assistant's own registry with that
        fingerprint, of a kind Spora reads and not Spora's own. Whatever else
        the list names is ignored and logged once (the server's list is
        never followed blindly).
        """
        found: dict[str, str] = {}
        try:
            entries = list(er.async_get(self.hass).entities.values())
        except Exception as err:  # noqa: BLE001 - keep following what is followed
            _LOGGER.debug("Could not read the entity registry: %s", err)
            return dict(self._selection)
        for entry in entries:
            if entry.platform == DOMAIN or not entry.unique_id:
                continue
            if not is_v1_kind(entry.domain, entry.device_class or entry.original_device_class):
                continue
            fp = fingerprint(entry.domain, entry.platform, str(entry.unique_id))
            if fp in self._wanted:
                found[entry.entity_id] = fp
        for fp in self._wanted - set(found.values()) - self._ignored_logged:
            self._ignored_logged.add(fp)
            _LOGGER.info("Spora asked to follow a sensor this Home Assistant does not have (%s); ignored", fp)
        return found

    async def _async_follow_wanted(self) -> None:
        """Follow what Spora asked for, as found here; new ones get their past values and current value."""
        new = self._resolve_wanted()
        added, _removed = diff_selection(self._selection, new)
        self._selection = new
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        if new:
            self._unsub_states = async_track_state_change_event(self.hass, list(new), self._state_changed)
        self._status()
        for entity_id, fp in added.items():
            # History first: Spora only takes hours from before the entity was
            # followed, so it has to arrive before anything else can blur that.
            await self._async_send_history(entity_id, fp)
            state = self.hass.states.get(entity_id)
            if state is not None:
                self._queue.add(
                    state_item(
                        fp,
                        state.state,
                        state.attributes.get("unit_of_measurement"),
                        state.last_updated,
                        self._area_id(entity_id),
                    ),
                    onoff=state.domain in ONOFF_DOMAINS,
                )
        if added:
            # Newly chosen sensors: send their current values now, not at the next
            # one-minute bundle, so the first reading follows the check-in at once.
            await self._async_flush(dt_util.utcnow())

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if new_state is None:
            return
        registry_id = self._selection.get(new_state.entity_id)
        if registry_id is None:
            return
        # The room is taken now, with the change: a reading belongs to the room
        # the entity was in when it was measured, not where it is when it is sent.
        self._queue.add(
            state_item(
                registry_id,
                new_state.state,
                new_state.attributes.get("unit_of_measurement"),
                new_state.last_updated,
                self._area_id(new_state.entity_id),
            ),
            onoff=new_state.domain in ONOFF_DOMAINS,
        )

    # ——— rooms ———

    def _area_id(self, entity_id: str) -> str | None:
        """The room an entity is in right now (its own, else its device's). Never raises."""
        try:
            entry = er.async_get(self.hass).async_get(entity_id)
            if entry is None:
                return None
            device = dr.async_get(self.hass).async_get(entry.device_id) if entry.device_id else None
            return area_for(entry.area_id, device.area_id if device else None)
        except Exception as err:  # noqa: BLE001 - a room is a bonus, never a blocker
            _LOGGER.debug("Could not read the room of %s: %s", entity_id, err)
            return None

    def _area(self, area_id: str) -> dict[str, Any] | None:
        """A room's name and floor, as sent to Spora. None when it no longer exists."""
        try:
            area = ar.async_get(self.hass).async_get_area(area_id)
            if area is None:
                return None
            floor = fr.async_get(self.hass).async_get_floor(area.floor_id) if area.floor_id else None
            return {"name": area.name, "floor": floor.name if floor else None}
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not read room %s: %s", area_id, err)
            return None

    def _areas(self, batch: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """The rooms a batch names – only those."""
        return {area_id: area for area_id in area_ids(batch) if (area := self._area(area_id)) is not None}

    # ——— sending ———

    async def _async_flush(self, _now: datetime) -> None:
        if self._flushing:
            return  # a bundle is on its way; what is queued goes with the next one
        self._flushing = True
        try:
            await self._async_send_queue()
        finally:
            self._flushing = False

    async def _async_send_queue(self) -> None:
        while len(self._queue) and not self.refused and self._may_send(heartbeat=False):
            batch = self._queue.peek(STATES_BATCH_SIZE)
            try:
                answer = await self.api.states(batch, self._areas(batch))
            except SporaRefused as err:
                # Spora will never take this bundle: drop it, and the next one goes out.
                self._queue.done(len(batch))
                self._refused_for_good(err, "bundle of readings")
                self._status()
                continue
            except SporaApiError as err:
                self._queue.release()
                self._failed(err, "Sending states failed, kept for the next try")
                return
            self._queue.done(len(batch))
            self._clear_problem("key_refused")
            self._status(ok=True, sent=True)
            self._note_answer(answer)

    async def _async_heartbeat(self, _now: datetime) -> None:
        if self.refused or not self._may_send(heartbeat=True):
            return
        try:
            answer = await self.api.heartbeat(HA_VERSION, VERSION)
        except SporaRefused as err:
            self._refused_for_good(err, "check-in")
            self._status()
            return
        except SporaApiError as err:
            self._failed(err, "Heartbeat failed")
            return
        self.last_error = None
        self._clear_problem("key_refused")
        self._status(ok=True)
        self._note_answer(answer, heartbeat=True)
        if self._update_required:
            return
        try:
            if not self._described and not self._describing and not self._describe_refused:
                await self._async_describe()
            if answer.get("selectionVersion") != self._selection_version:
                await self._async_refresh_selection()
            await self._async_send_owed_history()
            self._check_followed()
        except SporaRefused as err:
            self._refused_for_good(err, "selection read")
        except SporaApiError as err:
            self._failed(err, "After the check-in")

    async def _async_send_owed_history(self) -> None:
        """Past values that failed for a reason that may pass: tried at each check-in."""
        for entity_id, fp in list(self._selection.items()):
            if fp in self._history_owed:
                await self._async_send_history(entity_id, fp)

    async def _async_send_history(self, entity_id: str, registry_id: str) -> None:
        """Past hourly values of a newly followed entity, once (`registry_id` is its fingerprint).

        A failure ends only this sensor's upload. Refused for good: counted, not
        marked as sent – tried again after a restart or when it is chosen anew.
        Any other failure: owed, tried at the next check-in.
        """
        if registry_id in self._history_sent:
            self._history_owed.discard(registry_id)
            return
        if not self._may_send(heartbeat=False):
            self._history_owed.add(registry_id)
            return
        try:
            from homeassistant.components.recorder.statistics import statistics_during_period  # noqa: PLC0415
            from homeassistant.helpers.recorder import get_instance  # noqa: PLC0415

            now = dt_util.utcnow()
            this_hour = now.replace(minute=0, second=0, microsecond=0)
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period,
                self.hass,
                this_hour - timedelta(days=HISTORY_DAYS),
                this_hour,
                {entity_id},
                "hour",
                HISTORY_UNITS,
                {"mean", "change"},
            )
        except Exception as err:  # noqa: BLE001 - history is a bonus, never a blocker
            _LOGGER.warning("Could not read past values of %s: %s", entity_id, err)
            return
        rows = history_rows(stats.get(entity_id, []), this_hour)
        state = self.hass.states.get(entity_id)
        device_class = state.attributes.get("device_class") if state else None
        unit = HISTORY_UNIT_BY_CLASS.get(device_class) or (state.attributes.get("unit_of_measurement") if state else None)
        # Past values get the room the entity is in now: where it was before is not known.
        area_id = self._area_id(entity_id)
        named = self._area(area_id) if area_id else None
        area = {"id": area_id, **named} if area_id and named else None
        try:
            for chunk in pages(rows, HISTORY_BATCH_SIZE):
                if chunk:
                    self._note_answer(await self.api.history(registry_id, unit, chunk, area))
        except SporaRefused as err:
            self._history_owed.discard(registry_id)
            self._refused_for_good(err, "upload of past values")
            self._status()
            return
        except SporaApiError as err:
            self._history_owed.add(registry_id)
            self._failed(err, f"Past values of {entity_id} failed, owed for the next check-in")
            return
        self._history_owed.discard(registry_id)
        self._history_sent.add(registry_id)
        self._store.async_delay_save(self._stored, 5)

    def _auth_failed(self) -> None:
        """Stop sending, say so once, and ask the member to link again."""
        self.last_error = "Spora refused the key"
        self._status(ok=False)
        if self.refused:
            return
        self.refused = True
        _LOGGER.warning("Spora refused this home's key; nothing is sent until Spora is linked again")
        self.entry.async_start_reauth(self.hass)
