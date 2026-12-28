# M4 board firmware

The firmware of the M4 board, Duke's SD card and Wi-Fi expansion for the Amstrad CPC. It holds the sources of all three programs on the board, a new web interface, and the tools that build the files the board installs.

**Current release: [3.0.4][latest]** ([release notes](RELEASE-NOTES.md)), with a login for the web interface and the M4 Browser, a CPC ROM (`|M4`) that browses the SD card and starts discs, files and cartridges.

## What's in it

| folder | what | builds |
|---|---|---|
| [stm32-firmware](stm32-firmware/) | firmware of the STM32F407 (CPC bus, SD card, commands of the M4 ROM). Contains the M4 ROM and the M4 Hack Menu as Z80 binaries | `M4FIRM.BIN` |
| [esp8266-firmware](esp8266-firmware/) | firmware of the ESP8266 Wi-Fi module (network, web server, uploads), Espressif non-OS SDK 2.2.1 | `ESPFIRM.BIN` |
| [stm32-bootloader](stm32-bootloader/) | the STM32's bootloader, which installs `M4FIRM.BIN` from the SD card. Unchanged from Duke's | `m4board_bootloader.bin` |
| [cpc-rom](cpc-rom/) | the M4 Browser, a CPC ROM: `\|M4` browses the SD card and starts discs, files and cartridges (Z80, SDCC) | `M4BROWSE.ROM` |
| [web](web/) | the new web interface (Preact, TypeScript), built into the ESP firmware | `index.shtml` |
| [tools](tools/) | disassemblers, image and container tools, library matching | |
| [m4hardware](m4hardware/) | submodule: Duke's hardware files and his original 2.0.8 binaries | |

The firmware sources are GNU assembler, made from Duke's binaries. Every code reference goes through a label, so code can be added and moved, and unchanged sources rebuild the originals byte for byte (`make verify`).

## Installing

Download `M4FIRM.BIN` and `ESPFIRM.BIN` from the [latest release][latest], or build them with `make dist`. Copy both to the root of the SD card and restart the M4. The board installs them at start and deletes them; the ESP's result is written to `report.txt` in the root. Always update both together.

From 3.0.0 on there are two easier ways:

* `|UPGRADE` on the CPC downloads a newer release by itself.
* The web interface (Control, Firmware update) checks the files, uploads them and restarts the board.

The M4 Browser is optional. Install it in the web interface's ROMs page (M4 Browser, Install; use a slot from 1 to 7 on a CPC 464) and restart the M4. `M4BROWSE.ROM` from the release can also be uploaded to a slot like any ROM. `|M4` then shows the SD card in 80 columns: the cursor keys move, ENTER opens a folder or a disc image or runs a file (a `.cpr` is flashed and booted), S starts a disc image's likely loader at once, DEL goes up, ESC goes back to BASIC.

To go back, install Duke's 2.0.8 files from [`m4hardware/`](m4hardware/) the same way.

## Building

Requirements: `arm-none-eabi` binutils, the `xtensa-lx106-elf` toolchain (the PlatformIO one is used by default, override with `XTENSA=`), SDCC (for the M4 Browser ROM) and Python 3. Python 3 alone is enough to build; regenerating the disassembly (`make disasm`) also needs Capstone (`make venv`).

```sh
make            # build everything into */build/
make verify     # build and compare with the originals in m4hardware/
make venv       # python venv with capstone (only for `make disasm`)
make disasm     # regenerate src/ from the originals (overwrites edits!)
make symbols    # regenerate the generated name lists (downloads into .sdk/)
```

Outputs: `stm32-bootloader/build/m4board_bootloader.bin`, `stm32-firmware/build/M4FIRM.BIN`, `esp8266-firmware/build/ESPFIRM.BIN`, `cpc-rom/build/M4BROWSE.ROM`. Each subproject has its own `Makefile` with the same targets. `make dist` builds both firmwares with the version in [`VERSION`](VERSION) (`make dist VERSION=…` overrides it) and writes `M4FIRM.BIN`, `ESPFIRM.BIN`, `version.bin` and `M4BROWSE.ROM` to `dist/cpc/`. Pushing a tag `v<version>` does the same on GitHub ([release.yml](.github/workflows/release.yml)) and creates the release with these files and the version's section of the release notes.

The ESP's start page `esp8266-firmware/www/index.shtml` is built from `web/` (see [ESP web interface](docs/internals.md#esp-web-interface), new web interface) and committed, so `make` doesn't need Node.js. After changing `web/`, rebuild it with Node.js 20 or later and then run `make`:

```sh
cd web
npm ci          # once
npm test        # parser tests against the pages in esp8266-firmware/www/
npm run build   # type check, bundle, write esp8266-firmware/www/index.shtml
```

## Layout

```
tools/armdis.py     Thumb-2 disassembler -> reassemblable GNU as source
tools/espdis.py     Xtensa LX106 disassembler -> reassemblable GNU as source
tools/m4img.py      M4FIRM.BIN / ESPFIRM.BIN container (header + CRC)
tools/espimg.py     ESP8266 flash image builder (ELF -> 0xE9 image + irom0)
tools/webfs.py      ESP built-in web file system pack/unpack
tools/sdkmatch.py   names ESP SDK functions/data by matching the SDK libraries
tools/armmatch.py   names STM32 library functions by exact match against .a/.o files
tools/armfuzzy.py   names STM32 library functions compiled from source (similarity + link order)
tools/armxfer.py    carries names from one STM32 image to another (bootloader -> firmware)
tools/symmerge.py   merges generated name lists
tools/stm32libs.sh  fetches/builds the pinned STM32 reference libraries into .sdk/stm32
*/symbols.txt       names and classification overrides for the disassembler (hand-written)
stm32-*/symbols-lib.txt            generated library names (make lib-symbols)
esp8266-firmware/symbols-sdk.txt   generated SDK names (make sdk-symbols)
*/src/              generated sources (+ embedded binaries)
*/link.ld           linker script with the original addresses
esp8266-firmware/www/   web pages served by the ESP (packed at build time)
web/                source of the new web interface (Preact + TypeScript)
cpc-rom/src/        source of the M4 Browser ROM (hand-written Z80, SDCC)
```

## Documentation

* [Release notes](RELEASE-NOTES.md): what changed in each release, how it was tested, known limits.
* [Development](docs/development.md): file formats, what the images contain, how to change the sources, every change made to Duke's code ("hand patches"), how the disassemblers work.
* [How the firmware works](docs/internals.md): library and function names, the CPC bus loop, the CPC commands, the messages between STM32 and ESP, the socket buffer, the web server, the uploads and the browser ROM.

## History

Duke designed the M4 board and wrote its firmware. His last release was 2.0.8, a long time ago. It had some problems that were never fixed: on some CPC 6128s, the CPC crashed or lost memory contents while the M4 received network data. Duke had no access to the sources at the time, so he agreed that the 2.0.8 binaries be disassembled, fixed and extended, and that the results be published.

In December 2026 the three binaries were turned into assembler sources that rebuilt them exactly. Functions were named by matching the libraries they were built from (Espressif SDK, lwIP, FatFs, STM32 libraries) and by reading the code. With that, the cause of the 6128 crashes was found and fixed, along with problems in the uploads and the web pages, and the online upgrade moved to a new server. The result was released as 3.0.0.

## Credits

The M4 board, its firmware, the M4 ROM and the M4 Hack Menu are by Duke ([M4Duke on GitHub](https://github.com/M4Duke)). The firmware contains Espressif's ESP8266 non-OS SDK, lwIP, elm-chan's FatFs, ST's STM32 libraries and Tilen Majerle's SD card driver, each under its own license.

## License

The parts written for this project are licensed under the [GNU General Public License v3.0](LICENSE): the tools in `tools/`, the web interface in `web/` and `esp8266-firmware/www/index.shtml`, the changes to the firmware (the hand patches, `esp8266-firmware/src/patches.s`), the build files, the release workflow and the documentation.

The rest is not covered by this license:

* Duke's original code in the firmware sources, the M4 ROM, the M4 Hack Menu and Duke's web pages remain Duke's. They are published and distributed with his permission.
* The third-party code contained in the firmware (Espressif SDK, lwIP, FatFs, STM32 libraries, SD card driver) keeps its own license.

[latest]: https://github.com/JuergenLeber/m4firmware/releases/latest
