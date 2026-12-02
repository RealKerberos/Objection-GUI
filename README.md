# 📱objection - Runtime Mobile Exploration

`objection` is a runtime mobile exploration toolkit, powered by [Frida](https://www.frida.re/), built to help you assess the security posture of your mobile applications, without needing a jailbreak.

[![Twitter](https://img.shields.io/badge/twitter-%40leonjza-blue.svg)](https://twitter.com/leonjza)
[![PyPi](https://badge.fury.io/py/objection.svg)](https://pypi.python.org/pypi/objection)
[![Black Hat Arsenal](https://raw.githubusercontent.com/toolswatch/badges/master/arsenal/europe/2017.svg?sanitize=true)](https://www.blackhat.com/eu-17/arsenal-overview.html)
[![Black Hat Arsenal](https://raw.githubusercontent.com/toolswatch/badges/master/arsenal/usa/2019.svg?sanitize=true)](https://www.blackhat.com/us-19/arsenal-overview.html)

<img align="right" src="./images/objection.png" height="220" alt="objection">

- Supports both iOS and Android.
- Inspect and interact with container file systems.
- Bypass SSL pinning.
- Dump keychains.
- Perform memory related tasks, such as dumping & patching.
- Explore and manipulate objects on the heap.
- And much, much [more](https://github.com/sensepost/objection/wiki/Features)...

Screenshots are available in the [wiki](https://github.com/sensepost/objection/wiki/Screenshots).

## acknowledgements

Huge thanks to [@leonjza](https://github.com/leonjza) and the [sensepost](https://github.com/sensepost) team for `objection`. This project is built on top of your toolkit: the commands, the Frida agent and the REPL logic are yours. This fork only adds a local web interface on top of them.

### what changed

- `objection gui`: a local web interface that opens in your browser and runs the same commands as the REPL.
- Device and app selection, spawn / foremost / attach options, reconnect and disconnect.
- Command tree with filter and help panel, plus quick actions for common tasks.
- Live console with Frida agent messages, and a JavaScript evaluation panel.
- Android device screen mirror (about one frame per second) through `adb`.
- Token-protected API, bound to 127.0.0.1 by default.
- Windows executable `objection-gui.exe` built from `packaging/objection_gui.py`.

![Objection GUI overview](images/gui/gui-overview.png)

### how to run

Requirements: Python 3.11+, Node.js (only to build the agent), and Android platform-tools (`adb`) for the device screen.

```sh
git clone https://github.com/RealKerberos/Objection-GUI
cd Objection-GUI
pip install -e .
cd agent && npm install && npm run build && cd ..
python -m objection.console.cli gui
```

On Windows you can instead download `objection-gui.exe` from the Releases page and double-click it.

Use this tool only on devices and apps you are authorized to test.

## interactive GUI

`objection gui` starts a local web interface on top of the same commands the terminal REPL uses. It opens in your browser and lets you:

- pick a USB, network or local device and attach to an app (spawn, foremost, or by name/pid), with app suggestions loaded from the device
- browse every command in a tree, filter them, and read their help
- run commands and see their output, including Frida agent messages, in a live console
- use quick actions for common tasks (SSL pinning, root and jailbreak checks, keychain dump, ...) that match the connected platform
- evaluate JavaScript in the agent from a side panel
- mirror the screen of an Android device (about one frame per second, through `adb`)

```zsh
objection gui                                # serves http://127.0.0.1:8899 and opens it
objection gui --no-browser                   # just print the URL
objection gui --adb-path "C:\platform-tools" # folder (or adb executable) used for the device screen
```

The URL contains a one-time token. Every API call requires it, so other web pages in your browser cannot drive your device. The GUI listens on localhost only by default.

The device screen needs `adb` from the Android platform-tools. Pass its folder with `--adb-path`, or put `adb` on your PATH. The screen is not available for iOS.

### Windows executable

`objection-gui.exe` starts the GUI when you open it without arguments. Any arguments are passed on to the normal `objection` command line.

Build it from the project folder (requires `pip install pyinstaller`):

```powershell
python -m PyInstaller --noconfirm --onefile --console --name objection-gui `
  --paths . --specpath packaging --workpath build-tmp `
  --add-data "objection\gui\static;objection\gui\static" `
  --add-data "objection\console\helpfiles;objection\console\helpfiles" `
  --add-data "objection\utils\assets;objection\utils\assets" `
  --add-data "objection\agent.js;objection" `
  --collect-all frida `
  packaging\objection_gui.py
```

The agent must be compiled first (`cd agent && npm install && npm run build`), so that `objection\agent.js` exists. The result is in `dist\objection-gui.exe`. The `build-tmp` and `packaging\objection-gui.spec` files are build leftovers and can be deleted.

## installation

Installation is simply a matter of `pip3 install objection`. This will give you the `objection` command. You can update an existing `objection` installation with `pip3 install --upgrade objection`.

For more detailed update and installation instructions, please refer to the wiki page [here](https://github.com/sensepost/objection/wiki/Installation).

## license

`objection` is licensed under a [GNU General Public v3 License](https://www.gnu.org/licenses/gpl-3.0.en.html). Permissions beyond the scope of this license may be available at [http://sensepost.com/contact/](http://sensepost.com/contact/).
