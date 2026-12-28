# Release notes

The files of each release are on [GitHub
Releases](https://github.com/JuergenLeber/m4firmware/releases), together with these notes. Each release has a tag `v<version>`; pushing the tag
builds the files and creates the release. See the
[README](README.md#installing) for how to install.

## 3.0.4

3.0.4 adds a login for the web interface and the M4 Browser, a CPC ROM that browses the SD card and starts discs, files and cartridges from the CPC itself.

### What changed

ESP side (`ESPFIRM.BIN`):

* The web interface can ask for a user name and password. Set them in Settings, Web login; Turn off removes the login. The login covers every page, upload and file of the web server. The SD card keeps only a salted hash (`/m4/webauth.txt`), not the password. Forgot the login? Delete `/m4/webauth.txt` on the SD card. The browser sends the login with every request over plain HTTP, so it keeps out other users of the network, not someone who can read its traffic. See [ESP web login](docs/internals.md#esp-web-login).

New: the M4 Browser (`M4BROWSE.ROM`):

* An optional CPC ROM, built into the ESP firmware. Install it with the ROMs page's M4 Browser card, which offers a free slot (1 to 7 on a CPC 464) and updates it later, and restart the M4. `M4BROWSE.ROM` can also be uploaded to a slot like any ROM. `|M4` shows the M4's current folder in 80 columns: the cursor keys move and page, ENTER opens a folder or a disc image or runs a file, DEL goes up, ESC goes back to BASIC. In a disc image the likely loader is selected; S starts it at once. A `.cpr` is written to the cartridge flash and booted. It uses 160 bytes of memory. See [CPC browser ROM](docs/internals.md#cpc-browser-rom).

CPC side (`M4FIRM.BIN`): only the version.

### Known issue

As in 3.0.3: while the STM32 works for a web request (a listing, a file read or an upload), it stops the CPC, for up to about 20 ms at a time during a listing. Code that depends on exact screen timing can crash from such a pause, such as the cracker's intro of a Lemmings version. Pages the ESP serves alone (such as Settings) don't pause the CPC.

### Tested

On the tester's 6128: setting a login, logging in, changing the user, Turn off, and getting in again after deleting `/m4/webauth.txt`; the M4 Browser installed and updated from the ROMs page; in slot 5: moving and paging, folders and DEL, opening a disc image with the loader selected and starting it with S, running files, flashing and booting a `.cpr`, ESC back to BASIC. The M4 Browser hasn't been tried on a 464 yet; it uses only firmware calls the 464 has.

### Installing

Copy `M4FIRM.BIN` and `ESPFIRM.BIN` to the root of the SD card and restart the M4, or use the web interface's firmware update or `|UPGRADE`.

* **From 3.0.1 to 3.0.3:** one `|UPGRADE` installs both.
* **From 3.0.0:** run `|UPGRADE`, restart, and run `|UPGRADE` again, then restart (see 3.0.2). Or install from the SD card.

After the upgrade, install the M4 Browser in the ROMs page.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 119392 | `07526ae889900b91b01a175f4a05d3c21e7e36f249e6ac0b01fc0172a7ba2e15` |
| `ESPFIRM.BIN` | 565648 | `5f79239335fc42b35cc748a18762c225834c5f624118e9a6b14bfdf5ff2afac2` |
| `version.bin` | 8 | `88f1e42f2536917ae7ab9eab298ee0f44e118a0025a7f012114819a55ebcd7a0` |
| `M4BROWSE.ROM` | 16384 | `22f7f6ceb8fa097d2392ae34273ffb03aa8fa5946f7e14fef8fddbe5378c76a4` |

Built from tag `v3.0.4` with `make dist`.

## 3.0.3

Released on 28 December 2026.

3.0.3 starts cartridges from the web interface, runs files while a cartridge is running, and fixes `|CD` with absolute paths and uploads and listings of the disc image the CPC is in.

### What changed

CPC side (`M4FIRM.BIN`):

* `|CD` with an absolute path only worked from the root: from `/m4`, `|CD,"/GAMES"` looked for `/m4/GAMES` and said "Unknown directory". An absolute path now always starts from `/`, and if the folder doesn't exist the M4 stays where it was. See [Firmware CPC commands](docs/internals.md#firmware-cpc-commands).
* Running a file from the web did nothing when it was in a folder with a name of 1 or 2 characters, such as `/m4`: the M4 took the folder for a cartridge image and went back to `/`. See [Firmware CPC commands](docs/internals.md#firmware-cpc-commands).
* A Run from the web interface (Files' Run and Start, Control's Run) now also works while a cartridge is running: the M4 leaves cartridge mode for it. Before, the CPC only booted the cartridge again.
* After Control's "Start Cart", an M4 reset no longer goes back into cartridge mode at the next web request (the flag was never cleared and survived the reset).
* Uploading over the disc image the M4 is in (after `|CD` into it, a web Start, or a restart, which goes back into it) killed the M4: the open image blocked the upload's file, and the M4 then wrote to random memory. Now the M4 leaves the image (to its folder) and the upload works. Any other upload whose file can't be opened shows "Upload failed" instead of crashing, and reads and seeks on a file that couldn't be opened return nothing instead of reading random memory.
* The web interface couldn't show the contents of the disc image the CPC was in (after `|CD` into it or a Start): the M4's open image blocked the listing. Now it lists it, and the CPC stays in the image.
* While a cartridge runs, the M4 now holds the CPC the same way as outside cartridge mode: it waits for /BUSAK and keeps the address and control lines driven during the hold (before, they floated). Small uploads no longer restart a running cartridge.

ESP side (`ESPFIRM.BIN`):

* Web interface: Files has a Start button for `.cpr` cartridges. It writes a small BASIC loader `/m4/cart.bas` that runs `|CTRUP` and `|CTR`, so the M4 flashes the cartridge and boots it. The loader's `|CD` needs the new `M4FIRM.BIN`.

### Known issue

While the STM32 works for a web request (a listing, a file read or an upload), it stops the CPC, for up to about 20 ms at a time during a listing (measured with a logic analyzer). Normal programs and games carry on afterwards, also from a cartridge. Code that depends on exact screen timing can crash from such a pause: the cracker's intro of a Lemmings version (the menu with the star background) restarted when the web interface was used, while the game itself was fine. Pages the ESP serves alone (such as Settings) don't pause the CPC.

### Tested

On the tester's 6128: Start on a `.cpr` flashes and boots it, also while another cartridge is running; Start on a `.dsk` while a cartridge is running, also after Control's "Start Cart"; Run of a file in `/m4` works; `|CD,"/Games"` typed in `/m4`; the web's CD with absolute, short and missing folders; uploading a disc image over the one the CPC is in; listing the disc image the CPC is in; downloads.

### Installing

Copy `M4FIRM.BIN` and `ESPFIRM.BIN` to the root of the SD card and restart the M4, or use the web interface's firmware update or `|UPGRADE`.

* **From 3.0.1 or 3.0.2:** one `|UPGRADE` installs both.
* **From 3.0.0:** run `|UPGRADE`, restart, and run `|UPGRADE` again, then restart (see 3.0.2). Or install from the SD card.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 119392 | `f8b13cc714abe4b728fb74d507b56050c88c1f3d9c45b45cab841094ac34effb` |
| `ESPFIRM.BIN` | 542820 | `f45d9a1f8cad0aa8b3b85701e8abda51cc59380d1d2bf3f2c891cd05af643339` |
| `version.bin` | 8 | `3370a625f0f52881435d3b13ab5341a00b73bafe030271198bea74b758ec4d30` |

Built from tag `v3.0.3` with `make dist`.

## 3.0.2

Released on 28 December 2026.

3.0.2 makes `|UPGRADE` work from 3.0.0 and keeps the M4's folder over a restart.

### What changed

CPC side (`M4FIRM.BIN`):

* The M4 keeps its folder over a restart: at start-up it changes back to the folder saved in `/m4/cwd.txt`, or to `/` if that folder or disc image is gone, and updates the file, so the web interface always shows where the M4 really is. See [Firmware CPC commands](docs/internals.md#firmware-cpc-commands).

ESP side (`ESPFIRM.BIN`):

* `|UPGRADE` on a board with a 3.0.0 STM32 downloaded an `M4FIRM.BIN` with its last part repeated, which the bootloader skipped without a message: after the upgrade the CPC still showed 3.0.0 while the web interface showed the new version. `|UPGRADE` writes the file the same way as a web upload, and on a 3.0.0 STM32 the duplicated-chunk bug fixed in 3.0.1 still hit it. The ESP now waits for the STM32 to finish writing before it closes a file, which avoids the bug on any STM32. See [ESP uploads](docs/internals.md#esp-uploads).
* Web interface: the firmware update shows `report.txt`, which it looked for in `/m4/` instead of the card's root.

### Tested

On the tester's 6128: `|UPGRADE` from a 3.0.0 STM32 with this ESP downloads an intact `M4FIRM.BIN` (compared byte for byte with the 3.0.1 release), and after a power cycle the CPC shows the new version; the folder is restored after a restart by button and by power, also inside a disc image, and a folder that is gone falls back to `/`.

### Installing

Copy `M4FIRM.BIN` and `ESPFIRM.BIN` to the root of the SD card and restart the M4, or use the web interface's firmware update or `|UPGRADE`.

* **From 3.0.1:** one `|UPGRADE` installs both.
* **From 3.0.0:** run `|UPGRADE`, restart, and run `|UPGRADE` again, then restart. The first run installs the new ESP (the STM32 file arrives damaged and is skipped), the second gets an intact `M4FIRM.BIN`. Or install from the SD card.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 118764 | `0a96e45b3d39d70e2f7203b4b9db47b953e26e98a3ae95f1232da2c3804bfed5` |
| `ESPFIRM.BIN` | 541540 | `a4cfe4aacb201b85c3d3b4418e61b02ff2fe944056fa8f83f8e902f54f6ef2fa` |
| `version.bin` | 8 | `709b7e0395777362e7b21f53cf118b603a0f3085d0796c3f3f1bc74d9981677e` |

Built from tag `v3.0.2` with `make dist`.

## 3.0.1

Released on 28 December 2026.

3.0.1 fixes web uploads and makes the web interface show the M4's current folder.

### What changed

CPC side (`M4FIRM.BIN`):

* Web uploads no longer sometimes repeat the file's last part at its end. After the last chunk, the ESP's close arrived while the STM32 was still writing; the STM32 dropped it but handled the old chunk again and wrote it once more, up to three times. Firmware updates through the web interface failed now and then because of this: the board skipped the damaged file without a message. See [ESP uploads](docs/internals.md#esp-uploads).
* An upload that can't be written completely to the SD card (card full, write error, or a folder that doesn't exist) is reported when the file is closed, instead of leaving an incomplete file without notice.
* The STM32 writes the M4's current folder (the one `|CD` set, with the disc image when inside one) to `/m4/cwd.txt` at every change, wherever it comes from. See [Firmware CPC commands](docs/internals.md#firmware-cpc-commands).

ESP side (`ESPFIRM.BIN`):

* A failed upload is answered with an "Upload failed" page, and a failed ROM upload no longer marks its slot for flashing.
* Web interface: uploads show that error; the Overview shows the M4's current folder, its link opens Files there, and Refresh reads it again; the firmware update compares sizes the way the board's file list shows them (in K); in 3.0.0 it always reported a size difference.

Both:

* The version comes from the file `VERSION`. All places in both firmwares follow it: `|VERSION`, the start banner, `report.txt`, `|UPGRADE` and the web interface.

Details and addresses are in [Hand patches](docs/development.md#hand-patches).

### Tested

On the tester's 6128: version 3.0.1 shown everywhere; firmware update through the web interface (upload, check, install); the Overview's M4 folder after `|CD` on the CPC, and its Refresh. Not yet tested on the board: the "Upload failed" page (full card or a missing folder).

### Installing

Copy `M4FIRM.BIN` and `ESPFIRM.BIN` to the root of the SD card and restart the M4, or use `|UPGRADE` or the web interface's firmware update. **Update both together.** With 3.0.0, a web upload can still repeat its last chunk, so if the web update reports a size difference, install from the SD card instead.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 118636 | `6560a7235ff3cc8378ba2e7168755e74fe09f84aa5826c73b59fe34c04d6a67e` |
| `ESPFIRM.BIN` | 541396 | `b2ed69c718096febba4425abe56eac846acee8c90ded5d32abfc8c9471b18066` |
| `version.bin` | 8 | `bba1d6f00170e3eca7eb303ea3b36b6c245a2491b32a9b7731cb3207ae337cd5` |

Built from tag `v3.0.1` with `make dist`.

### Known limits

* While a program stops reading without restarting, the ESP still asks for free space every 125–250 ms, holding the CPC briefly each time. Since 3.0.0 these holds do no harm, and a backoff would slow down programs that read in bursts, so it stays as it is.
* The other limits of 3.0.0 still apply.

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
