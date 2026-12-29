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
Addresses of this computer for the choice in the gramplet. Needs no family tree.

Run: python3 -m unittest tests/test_netz.py
"""
import ipaddress
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "MobileAccess"))

import netz  # noqa: E402


class NetzTest(unittest.TestCase):
    def test_erste_ist_die_der_standardroute(self):
        a = netz.adressen()
        self.assertTrue(a)
        self.assertEqual(a[0][0], netz.heimnetz_adresse())
        for adresse, _name in a:
            ipaddress.ip_address(adresse)
        self.assertEqual(len({adresse for adresse, _n in a}), len(a))  # keine Doppelten

    def test_mehrere_netze(self):
        gefunden = [("lo", "127.0.0.1"), ("enp2s0", "192.168.1.20"), ("usb0", "10.0.0.5"),
                    ("wwan0", "93.184.216.34"), ("x", "169.254.3.4"), ("kaputt", "keine"), ("bt", "10.0.1.7")]
        with mock.patch.object(netz, "_linux", return_value=gefunden), \
                mock.patch.object(netz, "_ueber_namen", return_value=[(n and "", a) for n, a in gefunden]), \
                mock.patch.object(netz, "heimnetz_adresse", return_value="192.168.1.20"):
            a = netz.adressen()
        self.assertEqual(a[0][0], "192.168.1.20")
        self.assertEqual({adresse for adresse, _n in a}, {"192.168.1.20", "10.0.0.5", "10.0.1.7"})

    def test_ohne_netz(self):
        with mock.patch.object(netz, "_linux", side_effect=OSError("weg")), \
                mock.patch.object(netz, "_ueber_namen", return_value=[]), \
                mock.patch.object(netz, "heimnetz_adresse", return_value="127.0.0.1"):
            self.assertEqual(netz.adressen(), [("127.0.0.1", "")])

    def test_ueber_den_eigenen_namen(self):
        """Der Weg für Windows und macOS liefert Paare ohne Schnittstellennamen und wirft nicht."""
        for name, adresse in netz._ueber_namen():
            self.assertEqual(name, "")
            ipaddress.ip_address(adresse)


if __name__ == "__main__":
    unittest.main()
