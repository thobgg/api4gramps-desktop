#
# Mobile Access - shares the family tree open in Gramps Desktop with the Android app gwAnd
#
# Copyright (C) 2026  Thomas Bugge
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#
"""
Network addresses of this computer under which a phone can reach the service. Standard library only.

A computer often has several networks (cable and Wi-Fi, USB or Bluetooth tethering of the phone, VPN). The QR code
can hold only one address, so the gramplet offers a choice; the first entry is the one the computer uses for its
default route, which is right when there is only one network.
"""
import ipaddress
import os
import socket
import struct


def heimnetz_adresse():
    """Own address in the home network (a UDP connect sends nothing, it only selects the interface)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _brauchbar(adresse):
    try:
        a = ipaddress.ip_address(adresse)
    except ValueError:
        return False
    return a.version == 4 and a.is_private and not a.is_loopback and not a.is_link_local and not a.is_unspecified


def _linux():
    """(Schnittstelle, Adresse) je aktiver Schnittstelle; Brücken (Docker, virtuelle Maschinen) erreicht kein Handy."""
    import fcntl
    aus = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _nr, name in socket.if_nameindex():
            if os.path.isdir(f"/sys/class/net/{name}/bridge"):
                continue
            anfrage = struct.pack("256s", name.encode()[:15])
            try:
                flags = struct.unpack("H", fcntl.ioctl(s.fileno(), 0x8913, anfrage)[16:18])[0]  # SIOCGIFFLAGS
                if not flags & 1:  # IFF_UP
                    continue
                adresse = socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, anfrage)[20:24])  # SIOCGIFADDR
            except OSError:
                continue  # Schnittstelle ohne IPv4-Adresse
            aus.append((name, adresse))
    finally:
        s.close()
    return aus


def _ueber_namen():
    """Windows and macOS: the addresses the computer's own name resolves to (no interface names available)."""
    try:
        return [("", e[4][0]) for e in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        return []


def adressen():
    """
    -> [(Adresse, Schnittstelle oder "")], ohne Doppelte; zuerst die Adresse der Standardroute. Nie leer: gibt es kein
    Netz, steht nur 127.0.0.1 darin.
    """
    try:
        gefunden = _linux() if os.path.isdir("/sys/class/net") else _ueber_namen()
    except Exception:  # eine fehlende Auswahl darf die Freigabe nie verhindern
        gefunden = []
    namen = {}
    for name, adresse in gefunden:
        if _brauchbar(adresse):
            namen.setdefault(adresse, name)
    erste = heimnetz_adresse()
    aus = [(erste, namen.pop(erste, ""))]
    return aus + sorted(namen.items(), key=lambda e: e[1])
