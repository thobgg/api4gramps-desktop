# api4gramps-desktop

English | [Deutsch](README.de.md)

**Mobile Access** is an extension (gramplet) for [Gramps Desktop](https://gramps-project.org/) 6.0. It answers
part of the Gramps Web API directly from the running Gramps Desktop. This lets the Android app
[gwAnd](https://github.com/thobgg/gwAnd) show a family tree that is maintained only in Gramps Desktop, without a
Gramps Web server.

Not an official project of Gramps or Gramps Web.

**Status: preview.** Tested on Linux with Gramps 6.0.6. Not yet tried on Windows. Connecting by QR code needs
gwAnd 1.5 or later (not yet released); with older versions you log in by hand.

## How it works

- In the "Mobile Access" gramplet, choose whether the service should be reachable in the home network, then
  switch it on.
- Gramps shows a QR code. Scan it with the phone camera or with the "Scan QR code from Gramps Desktop" button in gwAnd and confirm the
  question. By hand, use the address shown, the user name `gwand` and the code as password. The code is valid for
  one login, then Gramps shows a new one.
- gwAnd reads people, life events, families and anniversaries from the open family tree.
- Writing works only as a proposal: a new event from gwAnd appears in a list in the gramplet. Only "Accept" writes
  it to the family tree, in one step that Edit › Undo reverts. The event is sorted in by date.
- Other changes (deleting, renaming, adding people) are refused with a reason.

Gramps Desktop stays the only program that opens the family tree. All access goes through the connection Gramps
already has open.

## Security

- Without the home network option, the service listens only on this computer (127.0.0.1).
- With the option, it is reachable from the whole home network. The connection is not encrypted (HTTP). Use it
  only in your own trusted network, not on public Wi-Fi.
- A firewall on the computer must allow the chosen TCP port (default 5059) from the home network.

## Limits

- After restarting Gramps, gwAnd has to connect again.
- Photos, search, place and source pages are still missing.
- The gramplet is available in English and German.
- The QR code needs the Python package `qrcode`. Without it, the gramplet shows only address and code.

## Installing for testing

Copy the folder `MobileAccess` into the Gramps plugin folder (on Linux `~/.gramps/gramps60/plugins/`; no symlink,
Gramps does not follow them when searching), restart Gramps and add the "Mobile Access" gramplet to the dashboard.

## Translations

Texts are English in the code. Translations live in `MobileAccess/po/<language>-local.po` and are compiled to
`MobileAccess/locale/<language>/LC_MESSAGES/addon.mo`:

    msgfmt -o MobileAccess/locale/de/LC_MESSAGES/addon.mo MobileAccess/po/de-local.po

## License

GPL-2.0-or-later, see [LICENSE](LICENSE). The extension contains no code from gramps-web-api.
