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

gwAnd runs on Android phones and tablets; where this page says "phone", a tablet works the same way.

## In five steps

1. **gwAnd on the phone:** download the file `gwAnd-<version>.apk` from the
   [gwAnd page](https://github.com/thobgg/gwAnd/releases/latest) and install it.
2. **Mobile Access in Gramps:** install it as described under [Installing](#installing-for-testing), then restart
   Gramps.
3. **Show the gramplet:** open a family tree, choose "Dashboard" on the left, right-click on the empty area,
   "Add a gramplet" › "Mobile Access".
4. **Switch it on:** turn on the switch "Share with gwAnd". If the firewall of the computer asks, allow access in
   your own (private) network.
5. **Pair:** The phone is in the same Wi-Fi. Scan the QR code in the gramplet with the phone camera and confirm in
   gwAnd. The family tree appears. A short video shows the pairing: <https://youtu.be/SGdOvI5Fg6I>

If it stops working later: is Gramps running, the family tree open and the switch on? Is the phone in the Wi-Fi at
home, the normal one and not the guest Wi-Fi? If so, scan the QR code again; the computer has probably been given a new address in the network.

**Status: preview.** Version 0.9.0 tested on Linux with Gramps 6.0.6 and a phone; version 0.1.0 also on Windows
with Gramps 6.0.8. Connecting by QR code needs gwAnd 1.5 or later. gwAnd 1.5.2 or later is recommended: older
versions show an error instead of the sign-in when a phone is disconnected. Proposals for families need gwAnd 1.6.1
or later, which also lists what is waiting in Gramps Desktop. Places, sources and repositories need gwAnd 1.6.2 or
later and Mobile Access 0.5.1 or later, the relationship between two people gwAnd 1.6.3 or later and Mobile Access
0.5.2 or later, the blog gwAnd 1.7 or later and Mobile Access 0.5.3 or later, bookmarks and the export gwAnd 1.6.3
or later and Mobile Access 0.5.4 or later, the search and the lists of events, families and notes gwAnd 1.8 or
later and Mobile Access 0.6.0 or later, the relationship chart and the list "Look at this" gwAnd 1.9 or later and
Mobile Access 0.7.0 or later, photos gwAnd 1.9.1 or later and Mobile Access 0.8.0 or later, the timeline over the
whole tree and the map gwAnd 1.10 or later and Mobile Access 0.9.0 or later. All of these were
tested inside Gramps with a tablet; the list "Look at this" with one person on it.

## How it works

- Open a family tree, then switch on the "Mobile Access" gramplet.
- Gramps shows a QR code. Scan it with the phone camera or with the "Scan QR code from Gramps Desktop" button in gwAnd and confirm the
  question. By hand, use the address shown, the user name `gwand` and the code as password. The code is valid for
  one login, then Gramps shows a new one.
- If the computer has several networks (cable and Wi-Fi, tethering), the gramplet offers a choice "Address for the
  phone"; the QR code follows it.
- A short video shows the pairing step by step: <https://youtu.be/SGdOvI5Fg6I>
- A paired phone stays signed in, also after restarting Gramps. The gramplet lists it under "Paired phones";
  "Disconnect" ends its sign-in at once. A phone unused for 90 days is disconnected automatically. A phone that
  is paired again replaces its earlier entry (gwAnd 1.6.2 or later; before that every pairing adds an entry).
- gwAnd shows the open family tree as in Gramps Web: tree and fan chart, people list with name search, profiles
  with life events and family, photos and anniversaries.
- Writing works only as a proposal: a change from gwAnd appears in a list in the gramplet, with the old and the new
  value. Only "Accept" writes it to the family tree, in one step that Edit › Undo reverts.
- Possible for one person: name and gender, adding, changing and reordering events that concern only that person,
  and the age at an event. A new event is sorted in by date and may come with a new place (name only).
- Possible for families: a new person, alone or as partner, father, mother or child; an existing person as a
  relative; removing a child or a parent from a family; reordering children; a new family event. A new person and
  the family it belongs to arrive as one proposal.
- gwAnd can ask which proposals are still waiting, to show them until they are accepted.
- Other changes (events shared between people, changing a family event, replacing a parent in one step, deleting,
  merging, sources, citations) are refused with a reason.

Gramps Desktop stays the only program that opens the family tree. All access goes through the connection Gramps
already has open.

## Data safety

- A proposal stores only the fields gwAnd changed, with their old and new value. Fields gwAnd did not touch stay as
  they are in Gramps.
- "Accept" writes only if the changed fields still have their old value in Gramps. If someone changed them in the
  meantime, the proposal shows the conflict and cannot be accepted, so nothing is overwritten. Adding an event
  never conflicts with other changes.
- A proposal for a family is accepted in one step together with the references in the people involved (family of a
  parent, parent family of a child), as Gramps itself keeps them. It is accepted only if the place of a parent is
  still free and the list of children is unchanged apart from the proposal. While an edit window of the family or of
  a person involved is open in Gramps, "Accept" and "Revert" wait.
- gwAnd must work from the current state: a change based on an outdated copy is refused and gwAnd asks to reload.
- If gwAnd fails halfway through a change in two steps, it withdraws what it had sent; the history shows this as
  "withdrawn by gwAnd". gwAnd cannot delete anything that is in the family tree.
- Proposals and a log are kept per family tree in the Gramps data folder (`mobileaccess/<tree id>`), written so that
  a crash or power cut cannot leave a half-written file. gwAnd gets its confirmation only after that.
- Nothing is deleted. "Discard" moves a proposal to the history, where it can be restored. "Accept" logs the state
  before and after; "Revert" in the history brings back the previous state even after restarting Gramps, provided
  the records have not been changed since.

## Security

- When switched on, the service is reachable in every network the computer is connected to. Nobody gets in without
  the code shown in the gramplet, and each code works for one login only. Without signing in, the service does not
  even name the family tree.
- A paired phone sees the whole family tree, including records marked as private in Gramps, and can fetch all of
  it as a file (export).
- No sign-in token is stored in plain text. The gramplet keeps only a fingerprint (SHA-256) of each phone's renewal
  token, in the same folder as the proposals. The access token is valid for 15 minutes and kept in memory only, as in
  Gramps Web.
- The connection is not encrypted (HTTP). Use it only in your own trusted network, not on public Wi-Fi.
- A firewall on the computer must allow the chosen TCP port (default 5059) from the network the phone is in.

## Away from home

Mobile Access does not encrypt the connection and is meant for your own network. Away from home it can still be used
safely when the phone is connected to the home network with a VPN. It then behaves as in the Wi-Fi at home: same
address, same pairing, nothing to set up again.

With a FRITZ!Box:

1. In the FRITZ!Box, add a WireGuard connection for a single device ("Internet > Permit Access > VPN (WireGuard)").
   The manufacturer's guide: <https://fritz.com/service/vpn/>
2. Install the app "WireGuard" on the phone and scan the QR code of the FRITZ!Box.
3. Away from home, switch WireGuard on, then open gwAnd as usual.

Keep in mind:

- Gramps must be running on the computer with sharing switched on; the computer must not be asleep.
- The phone must have been paired at home before.
- In a foreign Wi-Fi with the same address range as at home (FRITZ!Boxes use 192.168.178.x by default) the
  connection does not come up. Mobile data does not have this problem.
- Other routers and VPN services work as well, as long as the phone reaches the computer under its home address.

Tested with one phone on mobile data and the WireGuard VPN of a FRITZ!Box.

## Limits

- Places, sources, repositories, citations and notes can be read, but not changed. gwAnd shows them from version
  1.6.2 on; gwAnd up to 1.6.1 does not ask for them with Gramps Desktop and shows a hint in its "More" tab instead.
  The relationship to the home person and between two people is shown from gwAnd 1.6.3 on. The blog works as in
  Gramps Web: a post is a source with the tag "Blog" (title, author, the first note as text, the pictures of its
  gallery, an attribute "Date" as YYYY-MM-DD); gwAnd shows the posts from version 1.7 on. The history of
  changes, reports and DNA matches are not available; gwAnd 1.6.3 or later hides them with Gramps Desktop.
- Bookmarks are the one change that is saved without a proposal: a person bookmarked in gwAnd becomes a bookmark of
  Gramps Desktop (menu "Bookmarks"), which Gramps stores when it closes the tree. People bookmarked only on the
  phone before Mobile Access 0.5.4 are not carried over.
- The export gives the whole tree as Gramps XML, GEDCOM 5.5.1 or CSV, written by the exporters of Gramps Desktop.
  Gramps does not react while it writes. GEDCOM 7 is not available (Gramps 6.0 has no exporter for it); gwAnd up
  to 1.7 still offers it and shows an error.
- The search finds whole words in names, descriptions, notes, titles and Gramps IDs, without regard to case and
  accents; gwAnd adds the sign for "beginning with" to the last word. It finds the same objects as Gramps Web, but
  may show them in another order. Dates and kinds of notes are not searched. The index is kept in memory only, is
  built at the first search and again after the tree changed (well under a second for a tree of 500 people; not
  measured with large trees).
- The lists of events, families and notes are filtered with the filter rules of Gramps Desktop. Where Gramps Web
  writes the time between two dates itself, Mobile Access uses the wording of Gramps ("about 0 days", "1 day").
- The relationship chart shows the people up to a chosen number of steps around a person, and the chain between two
  blood relatives. A chain that runs over a marriage (to a brother-in-law, for example) is not found; Gramps Web
  finds it from API 3.27 on.
- The list "Look at this" is filled in the gramplet: "Add what is selected in Gramps" offers the person, family,
  event, place, source, citation, repository, note or media object that is active in Gramps. It holds up to 50
  entries, is kept for each tree and changes nothing in the tree. gwAnd shows it when it starts or reloads; the
  phone is not notified.
- The timeline over the whole tree and the map of all places are shown by gwAnd 1.10 or later, both with a filter
  for a person, their ancestors or descendants. A place is on the map only if it has latitude and longitude in
  Gramps. For both, Mobile Access sends all events of the tree in one answer (less than a second for 2500 events;
  not measured with large trees).
- A photo from gwAnd (camera or gallery, for a person) arrives as a proposal with a small view of the picture. gwAnd
  makes it smaller first (longest side 2560 pixels, at most 4 MB) and stores it anew, so the place of the shot and
  other data inside the file are lost. "Accept" copies it into the folder `gwAnd` inside the media folder of the tree
  (without a media folder, Gramps uses your pictures folder) and links it to the person. Undoing removes the entry
  from the tree; the file stays in the media folder. At most 20 photos can wait; of discarded ones the newest 20
  are kept for "Restore". Photos for events or sources, changing the main picture later, regions of faces and text
  recognition are not available.
- Until a proposal is accepted, gwAnd shows the previous state, and a new person cannot be opened or edited further.
- The phone and the computer must be able to reach each other. Guest networks and many public networks keep devices
  apart. USB and Bluetooth tethering of the phone work as well (tested with one phone): choose the address of that
  network in the gramplet and allow the port in the firewall for it.
- The lines of a proposal are in the language of Gramps Desktop, also when gwAnd shows them.
- The gramplet is available in English and German.

## Installing for testing

Needs Gramps 6.0 and gwAnd 1.5 or newer.

1. Download `MobileAccess-<version>.zip` from [Releases](https://github.com/thobgg/api4gramps-desktop/releases) and
   unpack it into the Gramps plugin folder, so that it contains the folder `MobileAccess`:
   - Windows: `%APPDATA%\gramps\gramps60\plugins`
   - Linux: `~/.local/share/gramps/gramps60/plugins` (no symlink, Gramps does not follow them when searching)
2. Restart Gramps, open a family tree and add the "Mobile Access" gramplet to the dashboard.

Or with the Addon Manager of Gramps: on its tab "Projects" add a project with the address
`https://raw.githubusercontent.com/thobgg/api4gramps-desktop/addons/gramps60`, then install "Mobile Access" from the
list. (Tested with the functions of Gramps behind the Addon Manager, not yet by clicking in its window.)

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

Proposals for families (new people, families and places, parents, children, family events, conflicts, revert,
withdrawal by gwAnd) use the same test tree:

```
GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_familien.py
```

Paired phones (sign-in, renewal, disconnect, expiry) and the addresses of the computer need no family tree:

```
python3 -m unittest tests/test_kopplungen.py tests/test_netz.py
```

A comparison sends the same requests to a Gramps Web server and to Mobile Access and expects the same records on
both sides. It writes test people to that server and deletes them again, so use a test server:

```
GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> MA_WEB_URL=http://host:port MA_WEB_USER=<editor> \
MA_WEB_PASSFILE=<file with the password> python3 -m unittest tests/test_vergleich.py
```

Places, sources, repositories, citations and notes: the requests of gwAnd go to a Gramps Web server and to Mobile
Access and must give the same answers. For this the local test tree must be an export of the server's tree
(`/api/exporters/gramps/file`, imported with `gramps -C <name> -i <file>`). On the server the test reads; one case
creates three places and deletes them again:

```
GRAMPSHOME=<folder with that tree> MA_BAUM=<name> MA_WEB_URL=http://host:port MA_WEB_USER=<editor account> \
  MA_WEB_PASSFILE=<file with the password> python3 -m unittest tests/test_nachschlagen.py
```

Lists and the search (`tests/test_listen_suche.py`) run with any test tree; with the variables of the server and a
tree exported from it, as above, lists, filters, pages and the hits of the search are compared with Gramps Web
(read only).

Photos (`tests/test_fotos.py`) need any test tree and no server.

The same file tests the people around a person for the relationship chart and compares them with Gramps Web. The
list "Look at this" (`tests/test_zeigen.py`) needs any test tree and no server. The timeline and the map
(`tests/test_zeit_karte.py`) need any test tree; with the variables of the server and a local tree that is an export
of the tree on the server, the answers are also compared with Gramps Web.

Bookmarks and the export need any test tree; with the variables of the server the answers are also compared with
Gramps Web (the test sets one bookmark there and removes it):

```
GRAMPSHOME=<folder with a test tree> MA_BAUM=<tree name> python3 -m unittest tests/test_merken_export.py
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
