"""Periodic refresh (`UPDATEDPS`): an override `refresh` block asks a device again for DPs it reports only on a large
change, such as a plug's power on a steady load; the device setting `refresh_interval` changes or stops it."""
import json
from pathlib import Path

import pytest
from helpers import strat
from rule_data import rules

from tuya_interpreter import (
    CancelTimer,
    Command,
    Connected,
    Disconnected,
    Message,
    OverrideError,
    Reject,
    SendMessage,
    SetTimer,
    SettingsChanged,
    Timer,
    TuyaDriver,
    Value,
)
from tuya_interpreter.rules import load_builtin_rules

BUILTIN = Path(__file__).resolve().parent.parent / "rules" / "builtin"


def _int(scale):
    return json.dumps({"min": 0, "max": 99999, "scale": scale, "step": 1})


PLUG = {"id": "plug1", "category": "cz", "product_id": "pp", "name": "Plug",
        "function": {"switch_1": {"code": "switch_1", "type": "Boolean", "values": "{}"}},
        "status_range": {"switch_1": {"code": "switch_1", "type": "Boolean", "values": "{}"},
                         "cur_current": {"code": "cur_current", "type": "Integer", "values": _int(0)},
                         "cur_power": {"code": "cur_power", "type": "Integer", "values": _int(1)},
                         "cur_voltage": {"code": "cur_voltage", "type": "Integer", "values": _int(1)}},
        "status": {},
        "local_strategy": strat({"1": ("switch_1", "Boolean"), "18": ("cur_current", "Integer"),
                                 "19": ("cur_power", "Integer"), "20": ("cur_voltage", "Integer")})}
POWER = ["cur_current", "cur_power", "cur_voltage"]
REQUEST = SendMessage("refresh", {"dps": [18, 19, 20]})


def _driver(product=None, device=None, **kw):
    overrides = {k: v for k, v in (("pp", product), ("plug1", device)) if v is not None}
    return TuyaDriver(PLUG, overrides=overrides or None, rules=rules(), **kw)


def _synced(product=None, device=None, **kw):
    d = _driver(product, device, **kw)
    d.handle(0, Connected())
    outs = d.handle(0, Message("state", {"1": True, "18": 100, "19": 220, "20": 2300}))
    return d, outs


def _setting(d):
    return d.state["values"].get("refresh_interval")


def _timers(outs):
    return [o for o in outs if isinstance(o, (SetTimer, CancelTimer))]


def _requests(outs):
    return [o for o in outs if isinstance(o, SendMessage) and o.channel == "refresh"]


def test_without_a_block_nothing_is_scheduled_and_the_setting_is_off_and_not_enabled_by_default():
    _, outs = _synced()
    assert _timers(outs) == []
    assert "refresh_interval" not in _driver().descriptor["props"]                        # no host to keep it
    d, outs = _synced(device_settings=True)
    assert _timers(outs) == [] and _setting(d) == 0
    assert d.descriptor["props"]["refresh_interval"]["enabled_by_default"] is False


def test_the_setting_alone_turns_an_unlisted_device_on_and_survives_a_reload():
    d, _ = _synced(device_settings=True)
    (_, saved, timer) = d.handle(1, Command("refresh_interval", 60))
    assert (saved, timer) == (SettingsChanged({"refresh": {"interval": 60}}), SetTimer("refresh", 60.0))
    again, outs = _synced(device=saved.block, device_settings=True)
    assert _timers(outs) == [SetTimer("refresh", 60.0)]
    assert again.handle(60, Timer("refresh"))[0] == REQUEST
    assert again.descriptor == d.descriptor                              # still not enabled by default: nothing flips
    (_, saved, cancel) = again.handle(61, Command("refresh_interval", 0))
    assert cancel == CancelTimer("refresh")
    off, outs = _synced(device=saved.block, device_settings=True)
    assert _timers(outs) == [] and _setting(off) == 0


def test_a_device_block_turned_off_by_the_setting_stays_off():
    block = {"refresh": {"codes": POWER}}
    d, _ = _synced(device=block, device_settings=True)
    assert "enabled_by_default" not in d.descriptor["props"]["refresh_interval"]
    saved = d.handle(1, Command("refresh_interval", 0))[1]
    assert saved == SettingsChanged({"refresh": {"interval": 0}})
    merged = {"refresh": {**block["refresh"], **saved.block["refresh"]}}
    off, outs = _synced(device=merged, device_settings=True)
    assert _timers(outs) == [] and _setting(off) == 0


def test_a_block_without_codes_takes_the_rules_metering_codes():
    d, _ = _synced({"refresh": {}})
    assert d.handle(30, Timer("refresh"))[0] == REQUEST


def test_a_device_without_metering_is_not_offered_the_setting():
    lamp = {**PLUG, "status_range": PLUG["function"], "local_strategy": strat({"1": ("switch_1", "Boolean")})}
    assert "refresh_interval" not in TuyaDriver(lamp, device_settings=True, rules=rules()).descriptor["props"]


def test_a_listed_product_shows_the_setting_switched_off():
    listed = json.loads((BUILTIN / "20-refresh.json").read_text())["overrides"]
    assert len(listed) == 25
    for product_id, block in listed.items():
        assert block == {"refresh": {"codes": POWER, "interval": 0}}, product_id
    d = TuyaDriver({**PLUG, "product_id": "u8x8hhpomtchfyag"}, device_settings=True, rules=load_builtin_rules())
    d.handle(0, Connected())
    assert _timers(d.handle(0, Message("state", {"1": True, "19": 220}))) == []
    assert _setting(d) == 0 and "enabled_by_default" not in d.descriptor["props"]["refresh_interval"]


def test_the_first_report_arms_the_timer_and_each_firing_sends_the_codes_dp_ids():
    d, outs = _synced({"refresh": {"codes": POWER}})
    assert _timers(outs) == [SetTimer("refresh", 30.0)]                 # default interval
    assert d.timers == {"refresh"}
    outs = d.handle(30, Timer("refresh"))
    assert outs == [REQUEST, SetTimer("refresh", 30.0)]
    d.handle(30.4, Message("active", {"18": 101, "19": 221, "20": 2301}))     # the answer
    # Due again 0.4 s later: within the slack, so it is sent now rather than re-arming a short timer.
    assert d.handle(60, Timer("refresh")) == [REQUEST, SetTimer("refresh", 30.0)]


def test_a_device_that_pushes_the_codes_on_its_own_is_not_asked():
    d, _ = _synced({"refresh": {"codes": POWER, "interval": 60}})
    d.handle(50, Message("active", {"19": 300}))
    assert d.handle(60, Timer("refresh")) == [SetTimer("refresh", 50.0)]    # an interval after that push
    d.handle(100, Message("active", {"19": 310}))
    assert d.handle(110, Timer("refresh")) == [SetTimer("refresh", 50.0)]
    assert _requests(d.handle(160, Timer("refresh"))) == [REQUEST]          # quiet for an interval: asked


def test_a_report_without_the_codes_does_not_count():
    d, _ = _synced({"refresh": {"codes": POWER}})
    d.handle(10, Message("active", {"1": False}))
    assert _requests(d.handle(30, Timer("refresh"))) == [REQUEST]


def test_unanswered_requests_back_off_and_an_answer_restores_the_interval():
    d, _ = _synced({"refresh": {"codes": POWER}})
    now, delays = 30.0, []
    for _ in range(5):
        outs = d.handle(now, Timer("refresh"))
        assert _requests(outs) == [REQUEST]
        (timer,) = _timers(outs)
        delays.append(timer.after)
        now += timer.after
    assert delays == [30.0, 30.0, 60.0, 120.0, 240.0]
    d.handle(now + 1, Message("passive", {"19": 222}))
    outs = d.handle(now + 30, Timer("refresh"))
    assert _requests(outs) == [REQUEST] and _timers(outs) == [SetTimer("refresh", 30.0)]


def test_only_codes_the_device_has_are_asked_for_and_none_means_no_refresh():
    d, _ = _synced({"refresh": {"codes": ["cur_power", "phase_a"]}})
    assert d.handle(30, Timer("refresh"))[0] == SendMessage("refresh", {"dps": [19]})
    d, outs = _synced({"refresh": {"codes": ["phase_a"]}})
    assert _timers(outs) == []
    assert "refresh_interval" not in _driver({"refresh": {"codes": ["phase_a"]}}, device_settings=True) \
        .descriptor["props"]


def test_interval_zero_offers_the_setting_but_sends_nothing():
    d, outs = _synced({"refresh": {"codes": POWER, "interval": 0}}, device_settings=True)
    assert _timers(outs) == []
    assert _setting(d) == 0
    assert d.handle(30, Timer("refresh")) == []                          # a stray timer does nothing


def test_disconnect_cancels_the_timer_and_a_reconnect_arms_it_again():
    d, _ = _synced({"refresh": {"codes": POWER}})
    assert CancelTimer("refresh") in d.handle(10, Disconnected())
    assert d.timers == set()
    d.handle(20, Connected())
    outs = d.handle(21, Message("state", {"19": 1}))
    assert _timers(outs) == [SetTimer("refresh", 30.0)]


def test_the_setting_changes_saves_and_stops_the_refresh():
    d, _ = _synced({"refresh": {"codes": POWER}}, device_settings=True)
    assert d.descriptor["props"]["refresh_interval"] == {
        "type": "number", "rw": True, "category": "config", "label": "Refresh interval", "unit": "s",
        "min": 0, "max": 86400, "step": 1}
    assert _setting(d) == 30
    assert d.handle(1, Command("refresh_interval", 120)) == [
        Value("refresh_interval", 120), SettingsChanged({"refresh": {"interval": 120}}), SetTimer("refresh", 120.0)]
    assert d.handle(2, Command("refresh_interval", 0)) == [
        Value("refresh_interval", 0), SettingsChanged({"refresh": {"interval": 0}}), CancelTimer("refresh")]
    # Back to the product's interval: nothing left to save.
    assert d.handle(3, Command("refresh_interval", 30))[1] == SettingsChanged({})


def test_the_setting_refuses_an_interval_below_the_minimum():
    d, _ = _synced({"refresh": {"codes": POWER}}, device_settings=True)
    (reject,) = d.handle(1, Command("refresh_interval", 10))
    assert isinstance(reject, Reject) and reject.code == "out_of_range"
    assert _setting(d) == 30


def test_a_saved_device_setting_overrides_the_product_block():
    d, outs = _synced({"refresh": {"codes": POWER, "interval": 60}}, {"refresh": {"interval": 0}},
                      device_settings=True)
    assert _timers(outs) == [] and _setting(d) == 0
    assert d.settings_block() == {"refresh": {"interval": 0}}


def test_a_device_block_alone_turns_refresh_on():
    _, outs = _synced(device={"refresh": {"codes": ["cur_power"], "interval": 15}})
    assert _timers(outs) == [SetTimer("refresh", 15.0)]


def test_same_config_compares_the_refresh():
    a = _driver({"refresh": {"codes": POWER}})
    assert a.same_config(_driver({"refresh": {"codes": POWER}}))
    assert not a.same_config(_driver({"refresh": {"codes": POWER, "interval": 60}}))
    assert not a.same_config(_driver())


@pytest.mark.parametrize("bad", [
    {"refresh": True},
    {"refresh": {"codes": []}},
    {"refresh": {"codes": "cur_power"}},
    {"refresh": {"codes": [""]}},
    {"refresh": {"codes": POWER, "interval": 10}},
    {"refresh": {"codes": POWER, "interval": 90000}},
    {"refresh": {"codes": POWER, "interval": "30"}},
    {"refresh": {"codes": POWER, "every": 30}},
])
def test_a_bad_refresh_block_is_refused(bad):
    with pytest.raises(OverrideError):
        _driver(device=bad)


def test_dp_ids_come_from_the_devices_own_mapping_not_fixed_numbers():
    other = {**PLUG, "id": "meter1", "product_id": "mm",
             "local_strategy": strat({"1": ("switch_1", "Boolean"), "105": ("cur_current", "Integer"),
                                      "106": ("cur_power", "Integer"), "107": ("cur_voltage", "Integer")})}
    d = TuyaDriver(other, overrides={"mm": {"refresh": {"codes": ["cur_power", "cur_voltage"]}}}, rules=rules())
    d.handle(0, Connected())
    d.handle(0, Message("state", {"106": 1}))
    assert d.handle(30, Timer("refresh"))[0] == SendMessage("refresh", {"dps": [106, 107]})
