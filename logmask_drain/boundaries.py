"""Delimit compound values using masked tokens alone."""
from __future__ import annotations

import re
from ipaddress import ip_address

# A shared identifier followed by a decimal serial. Dotted versions, URLs
# and assignment values deliberately fall outside this grammar.
_SERIAL = re.compile(r"([A-Za-z][A-Za-z_-]*)(\.+)(?:[0-9]+|<VAR:HEX>)([,;:)]?)")
# A source location may sit between adjacent bracketed tags and an action.
_LOCATION = re.compile(
    r"((?:\[[\w.-]+\])*\[)(?:/[^\[\]]*/)?[\w.-]+\.[a-zA-Z]{1,8}:[0-9]+"
    r"(\][A-Za-z_]*[:,;]?)"
)
_TAGGED = re.compile(r"([a-zA-Z_][a-zA-Z_0-9|]*)\[[^\[\]]+\]([.,:;]?)")
_DATED_FILE = re.compile(r"\[\d{4}-\d\d-\d\d[0-9T_:.,+-]*\]-[^/\[\],;]+([,;]?)")
_HOST_PORT = re.compile(r"([\w-]+(?:\.[\w-]+)+):([0-9]{1,5})")
# SocketAddress text can have an optional host name before the slash.
_SOCKET = re.compile(
    r"(?P<key>[a-zA-Z_][\w.-]*=)?"
    r"(?P<slash>(?:[\w.-]+|<VAR:IP>)?/)?"
    r"(?P<host><VAR:IP>|\[<VAR:IP>\]|\[[0-9a-fA-F:.]+\]|[0-9.]+)"
    r"(?::(?P<port>[0-9]{1,5}))?"
    r"(?P<tail>:[a-zA-Z_]+|[,.:;)]+)?"
)


def boundary(value: str, *, varying: bool) -> str | None:
    """Return one proposed shape. Varying columns still need unanimous agreement."""
    if varying and "[" in value:
        if tag := _TAGGED.fullmatch(value):
            return tag[1] + "[<*>]" + tag[2]
        if filename := _DATED_FILE.fullmatch(value):
            return "[<*>]-<*>" + filename[1]
    # A mask can cover only the dotted suffix of an IPv4-mapped IPv6
    # address. The remaining prefix belongs to the same address slot.
    if value[:7].lower() == "::ffff:":
        if value[7:] == "<VAR:IP>":
            return "<*>"
        try:
            mapped = ip_address(value)
        except ValueError:
            return None
        if mapped.version == 6 and mapped.ipv4_mapped is not None:
            return "<*>"
    if "." in value:
        serial = _SERIAL.fullmatch(value)
        # A fixed file name such as app.1 may matter. A run of leader dots
        # separates a label from a counter even when that counter stays zero.
        if serial and (varying or len(serial[2]) >= 3):
            return serial[1] + serial[2] + "<*>" + serial[3]
    # Fixed short locations often identify the event. Keep them unless
    # the user has explicitly selected source-location masking.
    if (varying or "[/" in value) and value.startswith("[") and ":" in value:
        match = _LOCATION.fullmatch(value)
        if match:
            return match[1] + "<*>" + match[2]
    if "/" not in value and ":" not in value:
        return None
    address = _SOCKET.fullmatch(value)
    if not address:
        # Preserve support for dotted hostnames, but do not treat malformed
        # numeric addresses or source lines beyond the port range as sockets.
        dns = _HOST_PORT.fullmatch(value)
        if dns and int(dns[2]) <= 65535 and any(c.isalpha() for c in dns[1]):
            return "<*>"
        return None
    if not (address["slash"] or address["port"]):
        return None
    if address["port"] and int(address["port"]) > 65535:
        return None
    host = address["host"]
    if host not in ("<VAR:IP>", "[<VAR:IP>]"):
        try:
            ip_address(host.strip("[]"))
        except ValueError:
            return None
    return (address["key"] or "") + "<*>" + (address["tail"] or "")
