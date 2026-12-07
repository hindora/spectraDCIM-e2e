"""Mirror of the UI's `humanise()` (frontend/src/lib/format.ts), for row text."""

from __future__ import annotations

import re

ACRONYMS = {
    "cpu", "gpu", "psu", "pdu", "ups", "ats", "rpp", "crah", "crac", "cdu",
    "bgp", "lldp", "snmp", "bmc", "nic", "oob", "chw", "cw", "ct", "dc", "it",
    "mcc", "mpp", "thd", "pue", "hvac", "ev2", "os", "ip", "mac", "ipmi", "id",
}
PROPER = {"bacnet": "BACnet", "gnmi": "gNMI", "redfish": "Redfish", "modbus": "Modbus",
          "mgmt": "Management", "sflow": "sFlow", "ipv4": "IPv4", "ipv6": "IPv6"}


def humanise(key: str | None) -> str:
    if not key:
        return ""
    words = re.sub(r"[._-]+", " ", key).strip().split()
    out = []
    for i, w in enumerate(words):
        lower = w.lower()
        if lower in PROPER:
            out.append(PROPER[lower])
        elif lower in ACRONYMS:
            out.append(w.upper())
        else:
            out.append(w[:1].upper() + w[1:] if i == 0 else lower)
    return " ".join(out)
