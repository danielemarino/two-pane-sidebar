# Two-Pane Sidebar for Thunderbird

*[Italiano](README.it.md)*

Brings back the sidebar many people miss from Postbox: accounts on top, and below only the folders of the account you picked.

![Screenshot, with made-up accounts](docs/screenshot.png)

## Features

- **Two panes**: accounts above, folders of the selected account below.
- **Account groups**: a unified Inbox, Drafts, Sent, Trash and so on for each group. Reorder accounts and groups with the mouse.
- **Favorites bar**: folders, accounts and groups one click away, with a button that hides the sidebar.
- **Unread only**: the lightning button shows only accounts and folders with unread mail.
- **Filter column**: unread, starred, attachments, tags, favorite contacts and dates. Cmd/Ctrl+click combines filters.
- **Search**: results open directly as a message list. This switches on Thunderbird's own "show as list" preference, once.

The interface is in Italian when Thunderbird is in Italian, and in English otherwise.

## Install

Requires **Thunderbird 162 or later**.

1. Download the `.xpi` from the [latest release](https://github.com/danielemarino/two-pane-sidebar/releases/latest).
2. In Thunderbird open **Add-ons and Themes**, click the gear, then **Install Add-on From File…**

To update, install the new version over the old one. **Uninstalling deletes your groups**; your mail is not touched.

## Good to know

- This is an [Experiment](https://webextension-api.thunderbird.net/en/latest/guides/experiments.html) add-on: it has full access to Thunderbird and relies on internals that any update can change. If something breaks, it is designed to step aside and bring back the standard folder pane.
- Tested on macOS with Thunderbird 162.0 and 163.0b4, with POP and IMAP test accounts. Windows and Linux are untested, and real Gmail accounts are not covered by the automated tests.
- There is no automatic update.

## Tests

They run in separate Thunderbird profiles with made-up accounts, never in yours. They need macOS, Python 3 and Thunderbird **in Italian**, because they look for the Italian labels. `imap.py` also needs Docker.

```sh
python3 test/prova.py /tmp/tb-test    # POP accounts, main scenarios
python3 test/guasto.py /tmp/tb-test   # simulated breakages, run after prova.py
python3 test/imap.py /tmp/tb-imap     # IMAP on a local Dovecot
```

Set `TB_APP="/path/to/Thunderbird Beta.app"` to test another version. Code comments are in Italian.

To build the package: `cd estensione && zip -r ../two-pane-sidebar.xpi . -x '.*'`

## License

[MPL 2.0](LICENSE). Written with the help of Claude.

Independent project, not affiliated with or endorsed by Postbox, eM Client, Mozilla or MZLA. Postbox and Thunderbird are trademarks of their respective owners.
