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
Media for gwAnd: list, details, thumbnails and files, in the form of the Gramps Web API
(/api/media/, /api/media/<h>, /api/media/<h>/thumbnail/<size>, /api/media/<h>/cropped/<x1>/<y1>/<x2>/<y2>/thumbnail/<size>,
/api/media/<h>/file). Read only. The file path comes from the family tree (base media path of Gramps), never from
the request.
"""
import os

from gramps.gen.utils.file import media_path_full


class KeinBild(Exception):
    """Medium unknown, file missing or no image Gramps can read."""


def _medium(db, handle):
    if not db.has_media_handle(handle):
        raise KeinBild(handle)
    return db.get_media_from_handle(handle)


def datei(db, handle):
    """-> (bytes, mime type) of the media file."""
    m = _medium(db, handle)
    pfad = media_path_full(db, m.get_path())
    if not os.path.isfile(pfad):
        raise KeinBild(pfad)
    with open(pfad, "rb") as f:
        return f.read(), m.get_mime_type() or "application/octet-stream"


def vorschaubild(db, handle, groesse, rechteck=None, quadratisch=False):
    """
    JPEG thumbnail, at most `groesse` pixels wide and high. `rechteck` = (x1, y1, x2, y2) in percent of the image, as
    Gramps stores a region of a media reference. `quadratisch` cuts the middle square first, like Gramps Web with
    square=true.
    """
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    m = _medium(db, handle)
    if not (m.get_mime_type() or "").startswith("image/"):
        raise KeinBild(handle)
    pfad = media_path_full(db, m.get_path())
    if not os.path.isfile(pfad):
        raise KeinBild(pfad)
    try:
        bild = GdkPixbuf.Pixbuf.new_from_file(pfad)
    except GLib.Error:
        raise KeinBild(pfad)
    bild = bild.apply_embedded_orientation() or bild
    b, h = bild.get_width(), bild.get_height()
    if rechteck:
        x1, y1, x2, y2 = (max(0, min(100, int(v))) for v in rechteck)
        if x2 > x1 and y2 > y1:
            l, o = b * x1 // 100, h * y1 // 100
            bild = bild.new_subpixbuf(l, o, max(1, b * x2 // 100 - l), max(1, h * y2 // 100 - o))
            b, h = bild.get_width(), bild.get_height()
    if quadratisch and b != h:
        s = min(b, h)
        bild = bild.new_subpixbuf((b - s) // 2, (h - s) // 2, s, s)
        b = h = s
    groesse = max(1, min(2000, int(groesse)))
    faktor = min(1.0, groesse / max(b, h))
    if faktor < 1.0:
        bild = bild.scale_simple(max(1, round(b * faktor)), max(1, round(h * faktor)), GdkPixbuf.InterpType.BILINEAR)
    if bild.get_has_alpha():  # JPEG has no transparency: on white
        flach = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, bild.get_width(), bild.get_height())
        flach.fill(0xFFFFFFFF)
        bild.composite(flach, 0, 0, bild.get_width(), bild.get_height(), 0, 0, 1, 1,
                       GdkPixbuf.InterpType.BILINEAR, 255)
        bild = flach
    ok, daten = bild.save_to_bufferv("jpeg", ["quality"], ["85"])
    return bytes(daten)
