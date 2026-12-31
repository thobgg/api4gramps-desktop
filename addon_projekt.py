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
"""Builds the files the Addon Manager of Gramps reads from a project address:

    <target>/listings/addons-en.json, addons-de.json
    <target>/download/MobileAccess.addon.tgz

Usage: python3 addon_projekt.py <target folder>

The package holds the files git knows in MobileAccess/ (without po/), so
nothing local slips in. Gramps unpacks it into its plugin folder.
"""
import gettext
import gzip
import io
import json
import os
import subprocess
import sys
import tarfile

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = "MobileAccess"
PAKET = "MobileAccess.addon.tgz"
SPRACHEN = ("en", "de")
GRAMPLET, EXPERIMENTAL, EVERYONE = 10, 1, 0  # values of gramps.gen.plug._pluginreg


def registrierung(uebersetzen):
    """The arguments of register() in the gpr file, texts through uebersetzen."""
    gefunden = []
    umgebung = {
        "register": lambda art, **angaben: gefunden.append((art, angaben)),
        "_": uebersetzen,
        "GRAMPLET": GRAMPLET,
        "EXPERIMENTAL": EXPERIMENTAL,
    }
    with open(os.path.join(HIER, ORDNER, "mobileaccess.gpr.py"), encoding="utf-8") as datei:
        exec(datei.read(), umgebung)
    (art, angaben), = gefunden
    if art != GRAMPLET or angaben["status"] != EXPERIMENTAL:
        raise SystemExit("gpr file: kind or status changed, adjust addon_projekt.py")
    return angaben


def eintrag(sprache):
    if sprache == "en":
        uebersetzen = lambda text: text
    else:
        uebersetzen = gettext.translation(
            "addon", os.path.join(HIER, ORDNER, "locale"), languages=[sprache]
        ).gettext
    angaben = registrierung(uebersetzen)
    return {
        "n": angaben["name"],
        "i": angaben["id"],
        "t": GRAMPLET,
        "d": angaben["description"],
        "v": angaben["version"],
        "g": angaben["gramps_target_version"],
        "s": EXPERIMENTAL,
        "a": EVERYONE,
        "z": PAKET,
        "h": angaben["help_url"],
    }


def dateien():
    aus = subprocess.run(
        ["git", "ls-files", "-z", ORDNER], cwd=HIER, check=True, capture_output=True
    ).stdout.decode()
    return sorted(
        name for name in aus.split("\0") if name and not name.startswith(ORDNER + "/po/")
    )


def paket():
    """The same bytes for the same files: no times, no user names."""
    roh = io.BytesIO()
    with tarfile.open(fileobj=roh, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in dateien():
            info = tarfile.TarInfo(name)
            with open(os.path.join(HIER, name), "rb") as datei:
                inhalt = datei.read()
            info.size = len(inhalt)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(inhalt))
    aus = io.BytesIO()
    with gzip.GzipFile(fileobj=aus, mode="wb", mtime=0) as gz:
        gz.write(roh.getvalue())
    return aus.getvalue()


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    ziel = sys.argv[1]
    os.makedirs(os.path.join(ziel, "listings"), exist_ok=True)
    os.makedirs(os.path.join(ziel, "download"), exist_ok=True)
    for sprache in SPRACHEN:
        with open(
            os.path.join(ziel, "listings", f"addons-{sprache}.json"), "w", encoding="utf-8"
        ) as datei:
            json.dump([eintrag(sprache)], datei, ensure_ascii=False, indent=1)
            datei.write("\n")
    with open(os.path.join(ziel, "download", PAKET), "wb") as datei:
        datei.write(paket())
    print(f"{ziel}: {eintrag('en')['v']}, {len(dateien())} files")


if __name__ == "__main__":
    main()
