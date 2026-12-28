# Release notes

The files of each release are on [GitHub
Releases](https://github.com/JuergenLeber/m4firmware/releases), together with these notes. Each release has a tag `v<version>`; pushing the tag
builds the files and creates the release. See the
[README](README.md#installing) for how to install.

## 3.0.1 (in progress)

Not released yet.

* The version is taken from the file `VERSION`; all places in both firmwares follow it.
* Web uploads no longer sometimes repeat the file's last part at its end. This made firmware updates through the web interface fail now and then: the board skipped the damaged file without a message.
* The web interface's Overview shows the M4's current folder (the one `|CD` set), not the folder the Files tab listed last. Its link opens Files at that folder. The STM32 writes the folder to `/m4/cwd.txt` at every change.
* Uploads that couldn't be written completely to the SD card (card full, write error, or a folder that doesn't exist) now fail with a message, instead of leaving an incomplete file without notice. A failed ROM upload no longer marks its slot for flashing. Update both firmwares together.

## 3.0.0

Released on 28 December 2026.

3.0.0 is Duke's 2.0.8 with fixes, built from the sources in this project. The main
fix is for the CPC 6128 crashing, rebooting, showing garbage on screen
and losing memory contents while the M4 receives network data or a web
upload.

### What was wrong on the 6128

[M] = measured with a logic analyser on a failing 6128, [H] = hypothesis.

* To talk to the ESP or run a command, the M4 stops the Z80 with /BUSRQ
  and takes the bus (a "hold"). 2.0.8 switched A0–A15 to `0xFFFF` a few
  instructions after /BUSAK went low. At the end it released them before
  the Z80 had taken the bus back, so they floated on the STM32's weak
  pull-ups for up to about 500 ns.
* [M] In normal operation the Z80 changes the address only at four fixed
  points of the CPC's 1 µs memory cycle. The M4's changes came at other
  points, and network holds start at arbitrary points.
* [M] The damage is one data bit along a whole DRAM row: every address
  that shares the row's low address bits, in program code, text and
  screen RAM alike. It also appeared with the CPC idle at Ready and only
  holds going on.
* [H] A row address that changes while the Gate Array starts a RAM cycle
  (/RAS falling) disturbs that row. /RAS isn't on the expansion port, so
  this part isn't measured. Why only some 6128s are affected (all of the
  tester's 464s and an early 6128 work) isn't known either; board
  revision, Gate Array or RAM chips are the likely differences.
* [M] After a CPC restart by a jump to 0 (a crash, CTRL+SHIFT+ESC), the
  M4 gets no reset. Open connections went on delivering data nobody read,
  and the ESP's re-offers held the CPC 8 times a second for minutes.

Ruled out on the way: the CPU (SGS and Zilog Z80s fail alike), the M4
module, the network, the power supply.

### What changed

CPC side (`M4FIRM.BIN`):
* The address bus no longer changes during a hold: the M4 drives the
  Z80's last address from /BUSAK low until /BUSAK goes high again (see
  [Firmware bus loop](docs/internals.md#firmware-bus-loop)).
* /MREQ, /IORQ, /RD and /WR also stay driven until /BUSAK goes high.
* When the ESP asks for a hold, /BUSRQ goes low during the memory read,
  so the Z80 doesn't run one unserved machine cycle.
* The bus loop polls instead of sleeping in `wfe`, and notices a short
  CPC reset.
* All sockets are closed when the CPC restarts (see "Firmware socket
  buffer").
* `C_NETRECV` can no longer be interrupted by incoming data halfway
  through.
* The STM32 replies to an upload chunk before writing it to the SD card,
  so slow SD writes no longer look like lost replies.
* The banner and `|VERSION` show 3.0.0.

ESP side (`ESPFIRM.BIN`):
* The receive callback no longer blocks WiFi while the CPC isn't reading
  (it hands the data back to lwIP).
* The reply timeout is 2 s, measured in time, with debug output on
  resends. Before an upload chunk the ESP waits while the STM32 still
  writes the previous one.
* Web interface: the "Rom number" field works; oversized ROM uploads no
  longer mark their slot; small cartridge uploads go to `CARTIMG.BIN`;
  summer time switches at 01:00 UTC.
* A new web interface (see [ESP web interface](docs/internals.md#esp-web-interface), new web interface): files
  with upload, Start for disc images, ROM slots, CPC control, settings and
  a checked firmware update. Duke's start page is kept as `classic.shtml`.
* Version 3.0.0. The online upgrade (`|UPGRADE`) fetches from
  `leber.dev/cpc/` instead of Duke's spinpoint.org.

Details and addresses for every change are in [Hand patches](docs/development.md#hand-patches).

### Tested

On a failing 6128 (SGS Z80), with the M4 at the expansion port:

| test | 2.0.8 | 3.0.0 release |
|---|---|---|
| TELTEST 5, fast sender | failed after 25 and 35 lines | over 1 hour without problems |
| ROWTRAP, fast sender | (3.0.0 before the address fix: damage or crash within 1–8 min, 3 of 3 runs) | 53 min clean (with the address fix, before the socket close) |
| ROWTRAP, slow sender | | 1 hour clean, 30,000 lines, nothing lost (with the address fix) |
| CTRL+SHIFT+ESC with a connection open | holds every 125 ms for minutes | sockets closed, holds stop about 0.5 s after the restart, start about 20–40 ms later |
| CPC resets, M4 module resets | clean | clean |
| web uploads at the BASIC prompt | corrupted and crashed the CPC 2 of 2 | 20 clean (before the address fix) |

Not yet repeated with the release build: the tester's other two 6128s,
a 464, MEMWATCH 4, web uploads, SD access, ROM slots, `|HTTPGET` and
`|HTTPMEM`.

### Installing

Copy `M4FIRM.BIN` and `ESPFIRM.BIN` to the root of the SD card and
restart the M4. A board with 3.0.0 can also update itself with `|UPGRADE`
or through the web interface (Control, Firmware update); 2.0.8's
`|UPGRADE` still asks Duke's old server. **Update both together:** the new STM32 with the old ESP
loses upload chunks.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 118424 | `d55b309d2c876d2d502ef4398cf35cf1e8dd01ebb29232ca6f979fc8a04d89a6` |
| `ESPFIRM.BIN` | 540104 | `bce79703438b471302ee446c4a9c096f4ffdf048a7053ae35b3a640001235632` |
| `version.bin` | 8 | `8b2411fd2139f8d888256fbb80849293b114a120e38493781be2fbe795b69b45` |

Built from tag `v3.0.0` with `make dist`. To go back, install Duke's
2.0.8 files the same way (SHA-256 `61c7ea8a…` and `268d2818…`, in
`m4hardware/`).

### Known limits

* A CPC restart by a jump to 0 still takes 5–7 network holds before the
  M4 ROM's init lets the M4 close the sockets. With the fixed hold they
  showed no damage.
* A socket that was created but never reported on by the ESP isn't
  closed at a restart.
* While a program stops reading without restarting, the ESP still asks
  for free space every 125 ms, holding the CPC each time. A backoff is
  possible later.

## 2.0.8

Duke's last release, the starting point of this project. The original
files are in [`m4hardware/`](m4hardware/).
