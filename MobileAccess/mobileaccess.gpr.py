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
# The bundled python-qrcode library has its own copyright and license: mitgeliefert/qrcode/LICENSE
#
register(
    GRAMPLET,
    id="Mobile Access",
    name=_("Mobile Access"),
    description=_("Shares the open family tree with the Android app gwAnd in the home network (preview). Changes "
                  "from the phone arrive as proposals and are saved only after confirmation."),
    version="0.8.0",
    gramps_target_version="6.0",
    status=EXPERIMENTAL,
    authors=["Thomas Bugge"],
    fname="mobileaccess.py",
    height=420,
    gramplet="MobileAccessGramplet",
    gramplet_title=_("Mobile Access"),
    navtypes=["Dashboard"],
    help_url="https://github.com/thobgg/api4gramps-desktop#readme",
)
