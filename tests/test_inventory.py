"""Read-only estate checks: every device type and every model is on the platform
and opens. Never injects. The registry is e2e/inventory.py.
"""

from __future__ import annotations

import pytest

from e2e import inventory as inv
from e2e.pages.device import DevicePage

pytestmark = [pytest.mark.smoke, pytest.mark.inventory]


# ------------------------------------------------------------ whole estate

def test_no_device_type_outside_the_registry(estate):
    new = inv.unregistered_types(estate)
    assert not new, f"platform has device types the suite does not know: {new}. Add them to e2e/inventory.py"


def test_no_model_outside_the_registry(estate):
    new = inv.unregistered_models(estate)
    assert not new, f"platform has models the suite does not know: {new}. Add them to e2e/inventory.py"


def test_device_names_are_unique(estate):
    assert not inv.duplicate_names(estate), inv.duplicate_names(estate)[:10]


def test_every_device_has_a_datacenter_and_room(estate):
    missing = inv.without_location(estate)
    assert not missing, f"{len(missing)} device(s) without datacenter or room: {missing[:10]}"


# ------------------------------------------------------------ per category / type / model

@pytest.mark.parametrize("category", inv.CATEGORIES)
def test_category_has_devices(estate, category):
    types = [t.key for t in inv.INVENTORY if t.category == category]
    got = [d for d in estate if d["category"] == category]
    assert got, f"no device in category {category!r} (expected types {types})"


@pytest.mark.parametrize("dtype", inv.INVENTORY, ids=lambda t: t.key)
def test_device_type_present_in_its_category(estate, dtype):
    found = inv.devices_of(estate, dtype.key)
    assert found, f"platform has no {dtype.label} ({dtype.key})"
    wrong = sorted({d["category"] for d in found} - {dtype.category})
    assert not wrong, f"{dtype.key} reported in category {wrong}, expected {dtype.category}"


@pytest.mark.parametrize("type_key,model", inv.MODEL_IDS,
                         ids=[f"{t}:{m}" for t, m in inv.MODEL_IDS])
def test_model_present_and_opens(estate, dcim, type_key, model):
    """Each model has a device, and the device's detail record agrees with the list."""
    found = inv.devices_of(estate, type_key, model)
    assert found, f"no {type_key} of model {model!r} on the platform"
    listed = found[0]
    detail = dcim.device(listed["id"])
    assert (detail["name"], detail["device_type"], detail["model"]) == (
        listed["name"], type_key, model)
    assert detail["vendor"] == next(m.vendor for m in inv.BY_KEY[type_key].models
                                    if m.name == model)


# ------------------------------------------------------------ UI: one device page per type

@pytest.mark.parametrize("dtype", inv.INVENTORY, ids=lambda t: t.key)
def test_device_page_opens(ui, estate, settings, dtype):
    if ui is None:
        pytest.skip("--api-only")
    found = inv.devices_of(estate, dtype.key)
    if not found:
        pytest.skip(f"no {dtype.key} on the platform (see test_device_type_present_in_its_category)")
    d = found[0]
    DevicePage(ui, settings.dcim_url).goto(d["id"], d["name"], settings.ui_timeout_s * 1000)
