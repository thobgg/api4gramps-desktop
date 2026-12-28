# api4gramps-desktop

English | [Deutsch](README.de.md)

**Mobile Access** is an extension (gramplet) for [Gramps Desktop](https://gramps-project.org/) 6.0. It answers
part of the Gramps Web API directly from the running Gramps Desktop. This lets the Android app
[gwAnd](https://github.com/thobgg/gwAnd) show a family tree that is maintained only in Gramps Desktop, without a
Gramps Web server.

Not an official project of Gramps or Gramps Web.

<img src="docs/bilder/gramplet-en.webp" width="70%" alt="The Mobile Access gramplet in Gramps Desktop: QR code, paired phones and two proposals">

<img src="docs/bilder/tab-baum-en.webp" width="49%" alt="gwAnd on a tablet: tree with photos, from Gramps Desktop">
<img src="docs/bilder/tab-vorschlag-en.webp" width="49%" alt="gwAnd on a tablet: a change sent to Gramps Desktop as a proposal">

The pictures show the fictional demo tree "Falkenrath" (CC0) on a tablet.

**Status: preview.** Version 0.4.0 tested on Linux with Gramps 6.0.6 and gwAnd 1.5.2 (phone and tablet); version 0.1.0 also on Windows
with Gramps 6.0.8. Connecting by QR code needs gwAnd 1.5 or later. gwAnd 1.5.2 or later is recommended: older
versions show an error instead of the sign-in when a phone is disconnected.

## How it works

- Open a family tree, then switch on the "Mobile Access" gramplet.
- Gramps shows a QR code. Scan it with the phone camera or with the "Scan QR code from Gramps Desktop" button in gwAnd and confirm the
  question. By hand, use the address shown, the user name `gwand` and the code as password. The code is valid for
  one login, then Gramps shows a new one.
- A paired phone stays signed in, also after restarting Gramps. The gramplet lists it under "Paired phones";
  "Disconnect" ends its sign-in at once. A phone unused for 90 days is disconnected automatically.
- gwAnd shows the open family tree as in Gramps Web: tree and fan chart, people list with name search, profiles
  with life events and family, photos and anniversaries.
- Writing works only as a proposal: a change from gwAnd appears in a list in the gramplet, with the old and the new
  value. Only "Accept" writes it to the family tree, in one step that Edit › Undo reverts.
- Possible so far: changes to one person and to events that concern only that person. That is name and gender,
  adding, changing and reordering events, and the age at an event. A new event is sorted in by date.
- Other changes (families, events shared with others, deleting, new people, places, sources, photos) are refused
  with a reason.

Gramps Desktop stays the only program that opens the family tree. All access goes through the connection Gramps
already has open.

## Data safety

- A proposal stores only the fields gwAnd changed, with their old and new value. Fields gwAnd did not touch stay as
  they are in Gramps.
- "Accept" writes only if the changed fields still have their old value in Gramps. If someone changed them in the
  meantime, the proposal shows the conflict and cannot be accepted, so nothing is overwritten. Adding an event
  never conflicts with other changes.
- gwAnd must work from the current state: a change based on an outdated copy is refused and gwAnd asks to reload.
- Proposals and a log are kept per family tree in the Gramps data folder (`mobileaccess/<tree id>`), written so that
  a crash or power cut cannot leave a half-written file. gwAnd gets its confirmation only after that.
- Nothing is deleted. "Discard" moves a proposal to the history, where it can be restored. "Accept" logs the state
  before and after; "Revert" in the history brings back the previous state even after restarting Gramps, provided
  the records have not been changed since.

## Security

- When switched on, the service is reachable in the home network. Nobody gets in without the code shown in the
  gramplet, and each code works for one login only.
- No sign-in token is stored in plain text. The gramplet keeps only a fingerprint (SHA-256) of each phone's renewal
  token, in the same folder as the proposals. The access token is valid for 15 minutes and kept in memory only, as in
  Gramps Web.
- The connection is not encrypted (HTTP). Use it only in your own trusted network, not on public Wi-Fi.
- A firewall on the computer must allow the chosen TCP port (default 5059) from the home network.

## Limits

- Place and source pages, the "pending" marker in gwAnd and changes to families are still missing. Until a
  proposal is accepted, gwAnd shows the previous state.
- The gramplet is available in English and German.

## Installing for testing

Needs Gramps 6.0 and gwAnd 1.5 or newer.

1. Download `MobileAccess-<version>.zip` from [Releases](https://github.com/thobgg/api4gramps-desktop/releases) and
   unpack it into the Gramps plugin folder, so that it contains the folder `MobileAccess`:
   - Windows: `%APPDATA%\gramps\gramps60\plugins`
   - Linux: `~/.local/share/gramps/gramps60/plugins` (no symlink, Gramps does not follow them when searching)
2. Restart Gramps, open a family tree and add the "Mobile Access" gramplet to the dashboard.

## Tests

The proposal logic is tested against a real Gramps family tree (a copy is used per test):

```
GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_vorschlaege.py
```

Reading (tree queries with the filter rules of Gramps, name search, media, thumbnails, timeline language) uses the
same test tree; with `MA_MEDIEN=<folder with the media files>` the thumbnails are checked as well:

```
GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_lesen.py
```

Paired phones (sign-in, renewal, disconnect, expiry) need no family tree:

```
python3 -m unittest tests/test_kopplungen.py
```

## Translations

Texts are English in the code. Translations live in `MobileAccess/po/<language>-local.po` and are compiled to
`MobileAccess/locale/<language>/LC_MESSAGES/addon.mo`:

    msgfmt -o MobileAccess/locale/de/LC_MESSAGES/addon.mo MobileAccess/po/de-local.po

## License

GPL-2.0-or-later, see [LICENSE](LICENSE). The extension contains no code from gramps-web-api.

For the QR code it includes python-qrcode 8.2 (BSD-3-Clause, see
[MobileAccess/mitgeliefert/qrcode/LICENSE](MobileAccess/mitgeliefert/qrcode/LICENSE)), because Gramps for Windows does
not bring it. An installed qrcode package takes precedence.
