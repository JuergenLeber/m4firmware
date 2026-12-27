# M4 board firmware – rebuildable disassembly

Duke's M4 board firmware (see the [`m4hardware`](m4hardware/) submodule) is only
available as binaries. This project turns the three binaries into assembler
sources that rebuild **byte-for-byte identical** images and can be edited
and extended: every code and flash reference goes through a label, so code
can be inserted or moved and the linker fixes up all references.

| subproject | original | target | load address |
|---|---|---|---|
| [stm32-bootloader](stm32-bootloader/) | `m4board_bootloader.bin` | STM32F407VG (Cortex-M4F) | `0x08000000` (flash sectors 0–1) |
| [stm32-firmware](stm32-firmware/) | `M4FIRM.BIN` v2.0.8 (patched builds: 3.0.0) | STM32F407VG | file at `0x08008000`, image at `0x08008200` |
| [esp8266-firmware](esp8266-firmware/) | `ESPFIRM.BIN` v2.0.8 (patched builds: 3.0.0) | ESP8266 (ESP-12F, Xtensa LX106), non-OS SDK 2.2.1 | flash `0x0` + irom0 at `0x10000` |

## Release 3.0.0

**Status: published** on 27 December 2026 at `leber.dev/cpc/`, where
`|UPGRADE` fetches it.

3.0.0 is Duke's 2.0.8 with fixes, built from this disassembly. The main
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
  "Firmware bus loop").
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
* A new web interface (see "ESP web interface", new web interface): files
  with upload, Start for disc images, ROM slots, CPC control, settings and
  a checked firmware update. Duke's start page is kept as `classic.shtml`.
* Version 3.0.0; the online upgrade (`C_UPGRADE`) fetches from
  `leber.dev/cpc/` instead of spinpoint.org.

Details and addresses for every change are in "Hand patches".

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
restart the M4. **Update both together:** the new STM32 with the old ESP
loses upload chunks.

| file | size | SHA-256 |
|---|---|---|
| `M4FIRM.BIN` | 118424 | `d55b309d2c876d2d502ef4398cf35cf1e8dd01ebb29232ca6f979fc8a04d89a6` |
| `ESPFIRM.BIN` | 540104 | `bce79703438b471302ee446c4a9c096f4ffdf048a7053ae35b3a640001235632` |
| `version.bin` | 8 | `8b2411fd2139f8d888256fbb80849293b114a120e38493781be2fbe795b69b45` |

Built from commit `13934f5` (tag `v3.0.0`) with `make dist`; the STM32 firmware is
unchanged since `63a7ae9`. To go back, install Duke's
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

## Building

Requirements: `arm-none-eabi` binutils, the `xtensa-lx106-elf` toolchain
(the PlatformIO one is used by default, override with `XTENSA=`) and
Python 3. Python 3 alone is enough to build; regenerating the disassembly
(`make disasm`) also needs Capstone (`make venv`).

```sh
make            # build all three into */build/
make verify     # build and compare with the originals in m4hardware/
make venv       # python venv with capstone (only for `make disasm`)
make disasm     # regenerate src/ from the originals (overwrites edits!)
make symbols    # regenerate the generated name lists (downloads into .sdk/)
```

Outputs: `stm32-bootloader/build/m4board_bootloader.bin`,
`stm32-firmware/build/M4FIRM.BIN`, `esp8266-firmware/build/ESPFIRM.BIN`.
Each subproject has its own `Makefile` with the same targets.

The ESP's start page `esp8266-firmware/www/index.shtml` is built from
`web/` (see "ESP web interface", new web interface) and committed, so
`make` doesn't need Node.js. After changing `web/`, rebuild it with Node.js
20 or later and then run `make`:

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
```

## File formats

**M4 container** (`M4FIRM.BIN`, `ESPFIRM.BIN`): 0x200 byte header, then the
payload.

| offset | field |
|---|---|
| 0x00 | CRC32: STM32 hardware CRC (poly 0x04C11DB7, init 0xFFFFFFFF, 32-bit little-endian words, no reflection, no final XOR) over the whole file with this field zeroed |
| 0x04 | version, `major<<16 \| minor<<8 \| patch` (`0x00020008` = 2.0.8) |
| 0x08 | total file size |
| 0x0C | header size (0x200) |

The bootloader checks the CRC, writes the whole file (header included) to
`0x08008000` and jumps to the vector table at `0x08008200`.
`ESPFIRM.BIN` uses the same container. Its payload is a normal ESP8266 flash
image: an image v1 with 4 RAM segments at flash 0, padding with `0xFF` up
to `0x10000`, then `.irom0.text`.

**ESP web file system**: a table of 20 entries of 128 bytes each
(name[0x60], size, offset, zlib CRC32), followed by the files aligned to 16
bytes. See `tools/webfs.py`. The pages are kept as plain files in
`esp8266-firmware/www/` and packed during the build. `files.txt` sets the
order. The original firmware has the file system inside irom0
(`0x40221920..0x40239898`), with code after it. The build leaves that
range as an unused gap of `0xFF` and puts the file system in section
`.irom0.webfs`, after all code (`link.ld`). So the pages can grow, every
code address stays as in 2.0.8, and only the pointer `webfs`
(`0x402215e4`) changes.

## What is in the images

* **Bootloader**: GCC/newlib-nano with semihosting stubs (librdimon), the
  STM32F4 Standard Peripheral Library 1.8.0 (misc, CRC, DMA, FLASH, GPIO,
  RCC, SDIO, USART), Tilen Majerle's SDIO SD card driver, and FatFs
  R0.11a from elm-chan.org (see below). It reads `/M4FIRM.BIN` from the SD card,
  checks it and programs it.
* **STM32 firmware**: GCC/newlib-nano, the STM32CubeF4 LL drivers (DMA,
  EXTI, GPIO, RCC, RTC, SDMMC, SPI, TIM), the StdPeriph FLASH and NVIC
  functions, FatFs R0.13b from elm-chan.org (long file names on the heap)
  over Majerle's `diskio.c`, and the same Majerle SD card driver as the
  bootloader, ported to the LL API (see below). Two Z80 binaries are
  embedded. They are extracted to `src/z80_m4rom.bin` (the 16 KB M4 ROM,
  part of `.data`, so it runs from RAM at `0x20002810`) and
  `src/z80_nmirom.bin` (the "M4 Hack Menu"; `/NMIROM.BIN` on the SD card
  overrides it). The assembler pulls both in with `.incbin`, so they can be
  replaced without touching the ARM code.
* **ESP8266 firmware**: Espressif non-OS SDK 2.2.1 (cfd48f3), lwIP 1.4's
  contrib httpd, Duke's application code, and the web file system.

## Editing

The generated `.s` files are now the source code. Typical workflow:

1. **Analysis phase**: give functions and data names in `symbols.txt`
   (`0x0800abcd  cpc_rom_select`) and run `make disasm`. Unnamed symbols are
   called `sub_`/`fn_<addr>` (functions), `loc_<addr>` (branch targets) and
   `dat_<addr>` (data). The `@`/`#` comment on each line gives the original
   address.
2. **Patch phase**: edit `src/*.s` directly. After that, do not run
   `make disasm` again, because it overwrites the sources.

Things to know when changing code:

* ARM: PC-relative instructions are left to the assembler wherever that
  reproduces the original encoding, so they can grow when code moves.
  Instructions written with an explicit `.n`/`.w` keep that width.
  Literal pools are preceded by `.balign 4`.
* Xtensa: everything is assembled with `--no-transform`, i.e. exactly as
  written. Branch ranges are short (`bnez.n` 0..63, `b??` ±128, `beqz`
  ±2 KB). If an insertion pushes a branch out of range, change it by hand
  (for example invert the branch and add a `j`). Functions start with
  `.align 4` (required for `call0`).
* RAM is **not** relocatable. Code refers to `.bss`, the heap and the
  `.data` contents by absolute address. Don't grow `.data` or `.bss`. The
  STM32 firmware has no proven free RAM yet: `.bss` ends at `0x20019720`,
  above that come heap and stack up to `0x20020000`, and the firmware uses
  CCM RAM (`0x10000000` up to at least `0x10000801`) for buffers. Until
  the size of those buffers is known, new state should be small and live
  on the stack or the heap.
* STM32 firmware: the image has to end below `0x08040000`, because the
  firmware uses flash from sector 6 (`0x08040000`) upwards for its own data.
  The linker script enforces this; that leaves about 109 KB for additions.
  The bootloader must fit into 32 KB.
* ESP: IRAM is almost full (`0x785c` of `0x8000`). New code belongs in
  `.irom0.text`, which has plenty of room.
* New code can also be written in C or as separate `.s` files. Place it in
  `.text.*` (STM32) or `.irom0.text.*` (ESP) and call it from the
  disassembly. The linker scripts put it after the original code.

### Hand patches

The ESP and STM32 firmware sources carry hand patches, so
`make -C esp8266-firmware verify` and `make -C stm32-firmware verify` no
longer report "identical". The bootloader is unchanged. Each patch is one commit, and the comments
in the code mark it. To get back to the original image, check out
`src/` from before the commit. To keep naming after a patch, run
`make disasm` and then re-apply the patch commits with `git cherry-pick`
or `git show <commit> -- esp8266-firmware/src esp8266-firmware/www | git apply`
(`stm32-firmware/src` for the STM32).
`make disasm` also rewrites `www/` from the original image. It leaves
`src/patches.s` alone, so for a commit that adds to that file, apply only
its `src/irom0.s` part. After `make disasm`, the start page is Duke's
again and the web file system is back inside the code. Re-apply the
`feat(esp): …web interface…` commit.

**Installing ESPFIRM.BIN.** The STM32 never compares versions before
flashing the ESP. At every start, `esp_flash_file("/ESPFIRM.BIN")`
(`0x080086a0`) runs, called from the start-up code right after `/M4FIRM.BIN`
is deleted:

1. It checks the file's CRC (header word 0, STM32 hardware CRC).
2. It flashes the payload from offset 0x200 and writes the ESP's init
   data.
3. It reads the flash back and compares the CRC.
4. It reports the result in `report.txt` and deletes the file.

The header's version is only printed ("ESP firmware v%d.%d.%d found."). Copy
`build/ESPFIRM.BIN` to the root of the SD card and restart the board.
`M4FIRM.BIN` is installed the same way, by the bootloader.

**Version and update URL.** The patched builds are **3.0.0**, so they can
be told apart from Duke's 2.0.8. The version is hard-coded in several
places. `make VERSION=…` (default 3.0.0) sets only the container header:

| firmware | where | original | now |
|---|---|---|---|
| STM32 | `cmd_version` (`C_VERSION`, "M4 v%d.%d.%d"): `movs` at `0x0800a178`, `0x0800a182` | 2, 0, 8 | 3, 0, 0 |
| STM32 | start-up line in `report.txt` ("M4 Firmware version %d.%d.%d%s"): `movs` at `0x080086d8`, `0x080086dc`. The minor is `r6`, which is 0 there | 2, 0, 8 | 3, 0, 0 |
| STM32 | `cmd_upgrade`'s comparison word at `0x0800a218` | `0x00020008` | `0x00030000` |
| STM32 | "Downloaded M4 firmware v… (current)": `movs` at `0x0800b93a` and `strd r7, sb` at `0x0800b936` (`sb` is 8 there, `r7` 0) | 2, 0, 8 | 3, 0, 0 (`strd r7, r7`) |
| STM32 | the M4 ROM's start-up banner " M4 Board v2.0.8" (Z80 ROM offset 0x275), shown on the CPC at boot: the `.incbin` of `z80_m4rom.bin` is split around the 5 digits at 0x27f. A `/M4ROM.BIN` on the SD card replaces the whole built-in ROM at start (`m4rom_load_file`), banner included | `2.0.8` | `3.0.0` |
| ESP | `stm_send_version` (`EVER` reply, shown by `C_VERSION`): bytes at `0x40220cc8`, `0x40220cd8` | `08 00 02 00` | `00 00 03 00` |
| ESP | the web interface's `ver` tag: `movi` at `0x4023b13a`, `0x4023b140` | 2, 0, 8 | 3, 0, 0 |

The online upgrade (`C_UPGRADE`, `cmd_upgrade`) asks the ESP's `http_get`
for `version.bin`. It sends `GET /<path> HTTP/1.0` with a `Host:` header,
on port 80, without TLS, and saves the body. `version.bin` holds two
little-endian words: the M4 version, compared with the built-in one, and
the ESP version, compared with what the ESP reports through `EVER`. If
either is newer, the file is downloaded to `/M4FIRM.BIN` or
`/ESPFIRM.BIN` for the next start. The URLs were:

* `spinpoint.org:80/cpc/version.bin`
* `spinpoint.org:80/cpc/M4FIRM.BIN`
* `spinpoint.org:80/cpc/ESPFIRM.BIN`, used twice

The two firmware URLs ended in the local file names: `"spinpoint.org:80/cpc"`
runs on into `"/M4FIRM.BIN"`, which `f_open` also uses. So the patch doesn't
edit them in place. It adds `url_version`, `url_m4firm` and `url_espfirm`
(`leber.dev:80/cpc/…`) at the end of the image and points the four literals
at `0x0800a214`, `0x0800b7e8`, `0x0800b7f0` and `0x0800bbdc` to them.

For the upgrade to work, `http://leber.dev/cpc/version.bin`,
`/cpc/M4FIRM.BIN` and `/cpc/ESPFIRM.BIN` must be served over plain HTTP,
with status 200 and no redirect to HTTPS. Until those files exist,
`C_UPGRADE` fails, but nothing else depends on them.

`make dist` (top level, `VERSION=3.0.0` by default) builds both firmwares
with that version and writes the three files to `dist/cpc/`, ready to
upload as `/cpc/`. `tools/versionbin.py` writes `version.bin`. For 3.0.0
that is `00 00 03 00 00 00 03 00`.

| commit | file | change | bytes that differ from the original |
|---|---|---|---|
| `fix(esp): …SETN…` | `src/iram0_3.s` | `req_setnetwork`: arg is a byte offset (see "ESP request handlers") | 7 code bytes, the ESP image checksum, the M4 header CRC |
| `fix(esp): …Rom number…` | `www/roms.shtml` | "Rom number" uses the tag and field `m4` instead of `m4rm`, padded with 4 spaces to keep the file's length (see "ESP web interface") | 29 bytes of the page, its CRC32 in the web file system table, the M4 header CRC |
| `fix(esp): …oversized ROM upload…` | `src/irom0.s`, `src/patches.s`, `Makefile` | an oversized ROM upload leaves ROM mode, so its slot is not marked (see "ESP uploads") | 6 code bytes at `0x4023bfe2`, 12 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …cartridge slot…` | `src/irom0.s` | the cartridge test compares the slot with 48 instead of 38 (see "ESP uploads") | 2 code bytes at `0x4023bfa6`, the M4 header CRC |
| `fix(esp): …busy-wait…` | `src/irom0.s`, `src/patches.s` | `tcp_recv` gets `sock_recv_nowait`, which hands back what the STM32 can't take instead of waiting (see "ESP request handlers") | 3 bytes of the literal at `0x4023c7cc`, 264 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …summer time…` | `src/irom0.s`, `src/patches.s` | `tm_eu_dst` switches at 01:00 UTC in every time zone (see "ESP web interface", time) | 2 instructions at `0x4023d32b` and `0x4023d360`, 28 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …reply timeout…` | `src/irom0.s`, `src/patches.s` | `stm_send_sum_patched`: 2 s time-based reply timeout instead of 600,000 polls, debug output on resends and slow replies (see "ESP uploads") | the literal at `0x40220e74`, 1040 bytes appended to irom0, the M4 header size and CRC |
| `fix: …reply before writing…` | `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/patches.s` | the STM32 replies to `WRTE` before it calls `f_write` and answers 0x01 while it writes; before each `WRTE` frame the ESP waits until that ends (see "ESP uploads"). **Update both firmwares together** | STM32: the `bl esp_msg_wrte` at `0x0800d59a` (now `b.w esp_msg_wrte_early`), 176 bytes appended, the header; ESP: the literal at `0x40220e74`, 272 more bytes in `stm_send_sum_patched`, the header |
| `fix(esp): …only before WRTE…` | `esp8266-firmware/src/patches.s` | the busy wait runs only before `WRTE` frames, not before `NDAT`, `HDAT` and `NPEK` (see "ESP uploads") | 2 instructions in `stm_send_sum_patched`, a literal, the header |
| `fix(stm32): …bus request…` | `stm32-firmware/src/m4firm.s` | `bus_read_end`: when the ESP asks, /BUSRQ goes low during the memory read, not after it, so the Z80 doesn't run one unserved machine cycle (see "Firmware bus loop") | 14 bytes at `0x0800e9da` (`b.w bus_read_end`, 5 `nop`), a label at `0x0800e6fe`, 40 bytes appended, the header |
| `fix(stm32): …short CPC reset…` | `stm32-firmware/src/m4firm.s` | the bus loop resets its ROM state on /RESET low alone, not only when BRST is low too (see "Firmware bus loop") | 2 immediates at `0x0800e7c6` and `0x0800e7ce`, the header CRC |
| `perf(stm32): …poll the bus…` | `stm32-firmware/src/m4firm.s` | `bus_wait`: the bus loop polls GPIOB instead of sleeping in `wfe` (see "Firmware bus loop") | 4 bytes at `0x0800e7b0` (`b.w bus_wait`), a label at `0x0800e7b4`, 52 bytes appended, the header |
| `fix(stm32): …until /BUSAK…` | `stm32-firmware/src/m4firm.s` | `bus_release`: when giving the bus back, /MREQ, /IORQ, /RD and /WR stay driven high until /BUSAK goes high (see "Firmware bus loop") | 4 bytes each at `0x0800e77a` and `0x0800e904` (`b.w bus_release`), the label `bus_wait_next` in `bus_wait`, 52 bytes appended, the header |
| `fix(stm32): …address bus steady…` | `stm32-firmware/src/m4firm.s` | both holds drive A0–A15 with the Z80's last address instead of `0xFFFF`, output value before output mode (see "Firmware bus loop") | 4 bytes each at `0x0800e702`, `0x0800e712`, `0x0800e876`, `0x0800e88a`; `0x0800e880`/`0x0800e884` use `r3`; the two stores at `0x0800e732`/`0x0800e736` and `0x0800e8aa`/`0x0800e8ae` swapped; the header |
| `fix(stm32): …address bus until /BUSAK…` | `stm32-firmware/src/m4firm.s` | `bus_release` keeps A0–A15 driven until /BUSAK goes high, then releases them before the control lines (see "Firmware bus loop") | `bus_release` rewritten (56 bytes), the header |
| `fix(stm32): …close the sockets when the CPC restarts…` | `stm32-firmware/src/m4firm.s` | `C_CONFIG` from the M4 ROM's init (size 22, offset 0) first closes every socket the ESP has reported on, with time limits, and clears the socket state (see "Firmware socket buffer") | the `C_CONFIG` entry of `m4_command`'s `tbh` table, `cmd_config_restart` and `esp_send_bounded` appended (about 420 bytes), the header |
| `fix(stm32): …C_NETRECV…` | `stm32-firmware/src/m4firm.s` | `C_NETRECV` runs with interrupts off, so `NDAT` can't change the socket buffer during it (see "Firmware socket buffer") | the `C_NETRECV` entry of `m4_command`'s `tbh` table, 8 bytes appended (`cmd_netrecv_locked`), the M4FIRM header size and CRC |
| `feat: …3.0.0…` | `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/irom0.s`, both `Makefile`s | version 3.0.0 and the update URLs on leber.dev (see "Version and update URL" above) | STM32: 6 instructions, 5 literal words, 88 bytes appended, the header; ESP: 4 instructions, the header |
| `feat(esp): …web interface…` | `esp8266-firmware/src/irom0.s`, `esp8266-firmware/link.ld`, `esp8266-firmware/www/`, `web/` | new start page `index.shtml` built from `web/`, Duke's start page kept as `classic.shtml`, web file system moved behind the code (see "ESP web interface", new web interface) | not a hand patch: the web file system is rebuilt and placed after irom0's code, the pointer at `0x402215e4`, the M4 header size and CRC |

New code goes into `src/patches.s`, in section `.irom0.text.patch`, which
`link.ld` places after the original irom0 code, so nothing else moves.
`make disasm` doesn't touch that file. It only drops the call to it in
`src/irom0.s`, which the commit re-applies.

## ESP8266 SDK names

`esp8266-firmware/symbols-sdk.txt` holds about 970 names (functions and
some data) from the Espressif libraries the firmware was linked with. The
version string `2.2.1(cfd48f3)` identifies them as `ESP8266_NONOS_SDK`
commit `86acbd8` (branch `release/v2.2.x`, 22 Feb 2018, the same day as
the SDK compile date in the image). The `v2.2.1` tag is a later rebuild
(`6ab97e9`) and does **not** match.

`make -C esp8266-firmware sdk-symbols` fetches the libraries into `.sdk/`
and regenerates the file. `tools/sdkmatch.py` compares every SDK function
with the image instruction by instruction. This tolerates the GNU ld
relaxation present in the image: `l32r`+`callx0` turned into `call0`,
removed literals, shifted branches, and narrow instructions widened for
alignment. It then follows the relocations of matched functions to name
their callees and the data they use. About 870 functions are confirmed by
their body; the rest are named through relocations of confirmed callers.
Functions without a name (`fn_<addr>`) are mostly Duke's own code, and
some SDK functions that occur more than once and can't be told apart.

Four of the generated names are wrong. They all come from small library
functions with the same shape as functions in the image:

* Libgcc's `__deregister_frame_info` is a 13-byte `call; return` wrapper.
  It matches Duke's `wifi_status_timer_cb` (`0x40220884`) by coincidence.
  Its callee, `wifi_status_update`, was then named
  `__deregister_frame_info_bases` through the call.
* Newlib's `tdestroy` ("if the pointer isn't NULL, call `trecurse`")
  matches lwIP httpd's `http_err` (`0x40239ff0`), which calls
  `http_state_free`. So `http_state_free` was named `trecurse`.

`symbols.txt` overrides all four. Some of lwIP's raw API
setters are too small for the 12-byte minimum, `tcp_arg` and `tcp_recv`
for example. They are named by hand from their `tcp_pcb` field offsets
(see "ESP request handlers").

## STM32 library names

`stm32-*/symbols-lib.txt` names the library code of the two STM32 images:
about 185 functions in the bootloader and 265 in the firmware. Each line
says where the name comes from. `symbols.txt` (hand-written) takes
precedence over `symbols-lib.txt`. `make lib-symbols` in a subproject (or
`make symbols`) regenerates the file. It first runs `tools/stm32libs.sh`,
which downloads GNU Arm Embedded 10.3-2021.10, StdPeriph 1.8.0, the
STM32CubeF4 HAL/LL drivers and elm-chan's FatFs R0.11a and R0.13b,
all pinned by commit or checksum, into `.sdk/stm32/`. Then it builds the drivers with that GCC at
`-O1/-O2/-O3/-Os`.

The names come from three sources, in this order of trust:

1. **Exact matches** (`newlib:`): newlib-nano, librdimon and libgcc from
   GCC 10.3 are byte-identical to the images once relocated fields are
   masked (`tools/armmatch.py`). GCC 9.3 and 10.2 libraries add nothing.
2. **Shared with the bootloader** (`bootloader:`, firmware only): functions
   whose masked bytes appear exactly once in both images
   (`tools/armxfer.py`).
3. **Similarity + link order** (`stdperiph:`, `drivers:`, `fatfs:`): the
   drivers were compiled by Duke with a compiler/flags that no available
   GCC reproduces exactly, so `tools/armfuzzy.py` compares
   instruction-class histograms and constants (register offsets,
   peripheral addresses, literal values). It then aligns the function
   sequence of each object file with the image, because the linker keeps
   an object's functions together and in source order. Neighbours
   therefore separate look-alike functions. Only objects that align as a
   run are used. The callees of each aligned pair are cross-checked: 46
   callee names confirmed in the bootloader, 25 in the drivers, no
   contradictions. Callees that only the call graph identifies (for
   example `disk_read`) are named too.

Treat the `fatfs:` names with the most care. GCC placed FatFs's static
functions in another order than GCC 10 does, which confuses the order
alignment. Each FatFs name was therefore checked by hand (see below).
Names the generated list misses or misplaces are in the `symbols.txt`
files, which also take precedence for names: a name given there drops the
same name from `symbols-lib.txt` at another address. In
the bootloader, `stdperiph:` names with similarity ≥ 0.9 are effectively
certain. The `sim` value on each line says how close the match was.

### Bootloader FatFs

The bootloader's FAT code is **FatFs R0.11a** (elm-chan.org, September
2015), configured as follows. Each setting is deduced from the image:

| setting | value | evidence |
|---|---|---|
| version | R0.11a | `validate()` returns `FR_INVALID_OBJECT` (9) when the disk is not initialised; R0.11 returns `FR_NOT_READY` (3) – the only code difference between the two in this configuration. `f_findfirst`/`f_findnext` (new in R0.11) are present. |
| `_FS_READONLY` | 1 | no write path: `move_window` reads without flushing, `disk_write` is never called; `FATFS` layout (`winsect` at 0x28, `win` at 0x2c) |
| `_FS_RPATH` | 2 | `f_chdir`, `f_getcwd`; the extra `cdir` field in `FATFS` |
| `_FS_MINIMIZE` | 1 | `f_stat` absent, `f_opendir`/`f_readdir`/`f_lseek` present |
| `_USE_FIND` | 1 | `f_findfirst`, `f_findnext`, recursive `pattern_matching` |
| `_USE_LABEL` | 1 | `f_getlabel` |
| `_USE_STRFUNC` | 2 | `f_gets` that drops `'\r'` |
| `_USE_LFN` | 0 | 8.3 names only, no code page tables |

With this configuration built by GCC 10.3 at `-O1`, all public functions
align in order with average similarity 0.79 (`f_close`, `f_closedir`,
`f_findnext`, `f_findfirst`, `f_gets` ≥ 0.89). GCC placed a few static
helpers differently. These, and the disk layer, are named by hand in
`stm32-bootloader/symbols.txt` with the evidence for each.

The disk layer under it is Tilen Majerle's `diskio.c` (see
[Firmware FatFs and disk layer](#firmware-fatfs-and-disk-layer)), here
with a single-entry driver table at `0x2000012c`. Its `get_fattime`
returns a constant date, 2013-07-28.

### Bootloader SD card driver

The SD card driver (`0x08001700` up to `USART1_IRQHandler` at `0x0800359c`) is **`fatfs_sd_sdio.c`
from Tilen Majerle's STM32F4 libraries** (github.com/MaJerle/stm32f429,
2015). That file is ST's `stm324x9i_eval_sdio_sd.c` V1.0.3 (13 November
2013, ST's header kept) with three additions, all present in the image:

* `SD_ReadMultiBlocksFIXED` / `SD_WriteMultiBlocksFIXED`, which ST's
  drivers do not have.
* FatFs glue `TM_FATFS_SD_SDIO_disk_*`, with the same handling of unaligned
  buffers (a 512-byte scratch buffer, recursion and `memcpy`).
* `SDIO_IRQHandler` and `DMA2_Stream3_IRQHandler` defined in the same file.

Compiled with GCC 10.3, his file matches the image function by function
far better than ST's own driver, for example `IsCardProgramming` 0.98
(ST 0.71), `CmdResp1Error` 0.98, `CmdResp2Error` 0.90 (ST 0.52),
`SD_LowLevel_DMA_RxConfig` 0.97, `disk_ioctl` 1.00 and `disk_write` 0.88.
GCC emitted the functions in a different order than GCC 10 does, so the
order alignment of `tools/armfuzzy.py` does not apply. The names are
therefore hand-written in `stm32-bootloader/symbols.txt`, each with its
similarity or other evidence.

Duke's changes on top of it:

* `SD_LowLevel_Init`/`SD_LowLevel_DeInit` use StdPeriph `GPIO_*` directly
  instead of Majerle's GPIO library: SDIO on PC8–PC12 and PD2, DMA2 Stream3
  channel 4 for both directions.
* `SD_Detect` reads the card-detect pin PC13 (high = no card) and runs
  `SD_Init` again after a card has been inserted.

### Firmware FatFs and disk layer

The firmware's FAT code is **FatFs R0.13b** (elm-chan.org, April 2018),
not ST's R0.12c, which earlier versions of this README assumed. The
evidence:

* `ff.c` passes the code page to `ff_uni2oem`/`ff_oem2uni`, and
  `ff_wtoupper` takes a 32-bit character. That `ffunicode.c` API is new in
  R0.13, and the 32-bit argument in R0.13a.
* `f_mkfs(path, opt, au, work, len)` has the five arguments of R0.13–R0.13c.
  R0.14 replaced them with a `MKFS_PARM` pointer.
* `get_ldnumber` scores 0.86 against R0.13b and 0.65 against R0.13a.
* `f_mkdir` calls `sync_window` itself, which R0.13b does and R0.13c no
  longer does.

Against the R0.13b objects that `tools/stm32libs.sh` builds, the 57 FatFs
functions match with an average similarity of 0.84. ST's R0.12c, in its
template configuration, has only 39 of them. Those average 0.71, against
0.83 for R0.13b. The configuration is deduced from the image:

| setting | value | evidence |
|---|---|---|
| `FF_USE_LFN` | 3 | buffers from `ff_memalloc`/`ff_memfree` (`malloc`/`free`) |
| `FF_CODE_PAGE` | 850 | the constant passed to `ff_uni2oem`/`ff_oem2uni` |
| `FF_VOLUMES` | 9 | `get_ldnumber` accepts drives 0–8 |
| `FF_FS_LOCK` | 10 | `chk_lock`/`inc_lock` loop over 10 slots |
| `FF_FS_RPATH` | 2 | `f_chdrive`, `f_chdir`, `f_getcwd` |
| `FF_USE_FIND` | 2 | `f_findnext` also matches the short name (0.91; 0.80 with 1) |
| `FF_USE_LABEL` | 1 | `f_getlabel`, `f_setlabel` |
| `FF_USE_FORWARD` | 1 | `f_forward` calls a stream function (`blx`) |
| `FF_USE_STRFUNC` | 2 | `putc_bfd` sends `'\r'` before `'\n'` |
| `FF_USE_MKFS` | 1 | `f_mkfs` (never called) |
| `FF_USE_FASTSEEK`, `FF_FS_TINY` | 0 | `f_lseek` 0.92 without, 0.61 with fast seek |

`f_expand`, `f_chmod` and `f_utime` are absent. Duke's code mounts with
`f_mount` at `0x080136ec` (a word in the Z80 ROM that looks like a pointer
to `0x080136fd` made the matchers split it).

Below FatFs sits **Tilen Majerle's `diskio.c`** from the same library
collection as the SD driver (github.com/MaJerle/stm32f429, revision
01b211cb61 of June 2015, the first with `TM_FATFS_AddDriver` and the last
change to the file). The bootloader has it too:

* `disk_*` dispatch through `FATFS_LowLevelDrivers[_VOLUMES]`, 20-byte
  entries of init, status, ioctl, write, read. They return `RES_PARERR`
  for an empty entry or a zero sector count.
* `TM_FATFS_AddDriver` fills only the two user slots (7 and 8). Neither
  image calls it.
* The table is initialised data. In the firmware, entry 0 is the SDIO
  driver and entries 1–3 are the USB, SDRAM and SPI flash drivers. The
  image contains only their `__weak` "return 1" stubs.
* All 25 `__weak` stubs stay in `.text`, even those overridden by the SD
  driver, because the code was not built with `-ffunction-sections`.
* Majerle's `__weak get_fattime` (a constant 2013-07-28) is overridden in
  the firmware by Duke's `get_fattime` at `0x080084e4`, which packs the
  real date and time.

For R0.13b Duke had to adapt the file: R0.13 renamed `_VOLUMES` to
`FF_VOLUMES` and dropped `_USE_WRITE`/`_USE_IOCTL`. The firmware's table
has 9 entries.

### Firmware bus loop

**Pins.** From `m4hardware/m4board_v2_5c_schematic.pdf` (STM32F407VG,
LQFP100):

| port | pins | signal |
|---|---|---|
| GPIOE | PE0–PE15 | A0–A15 |
| GPIOD | PD8–PD15 | D0–D7 |
| GPIOD | PD0, PD1 | ROMDIS, RAMDIS |
| GPIOB | PB0, PB1, PB2 | /IORQ, /RD, /WR |
| GPIOC | PC0, PC1, PC4, PC5 | /MREQ, /M1, /RFSH, /HALT |
| GPIOC | PC6, PC7 | /INT, /NMI |
| GPIOB | PB15 | /BUSRQ |
| GPIOA | PA2 | /BUSAK |
| GPIOA | PA8 | /WAIT |
| GPIOB | PB8, PB9, PB11, PB13, PB14 | BRST, /RESET, EXP, RAMRD, /ROMEN |
| GPIOD | PD6 | CPC clock |
| GPIOA | PA4–PA7 | ESP HSPI CS (ESP GPIO15), SCK, MISO, MOSI (SPI1) |
| GPIOD | PD4 | ESP GPIO0 (EXTI4, "frame ready") |
| GPIOD | PD3, PD5, PD7, PB12 | ESP RESET, GPIO2, CS, CH_PD |

**Serving the bus.** `cpc_bus_loop` (`0x0800e694`) runs with interrupts
off. It waits with `wfe` and looks at /IORQ, /RD and /WR:

* **Memory read** (`/RD` low, `/IORQ` and `/WR` high): if the address is
  in the selected lower or upper ROM area, it makes PD8–PD15 and ROMDIS
  outputs (and RAMDIS in cartridge mode), puts the ROM byte on D0–D7,
  waits for /RD to go high, and releases them. It doesn't read /ROMEN: it
  decides from the ROM state it keeps by watching the CPC's writes to the
  Gate Array (ROM configuration) and to the ROM select port.
* **I/O write** (`/IORQ` and `/WR` low): it records Gate Array, RAM
  configuration and ROM select writes, and the bytes sent to the M4's
  ports. After a write to `0xFC00` it runs the command.

**Holding the CPC.** The loop takes the CPC off the bus with **/BUSRQ**,
not /WAIT. /WAIT (PA8) isn't used in the loop. It does this in two cases:

1. **While the ESP talks to the STM32**, or while `CHLT` has halted the
   CPC. The ESP's `stm_send_sum` raises its GPIO15 (PA4) before a frame
   and lowers it only after the STM32's reply. The loop checks PA4 and the
   halt flag (`0x10000400` bit 4).
2. **For each CPC command**, around `m4_command`.

The sequence is the same both times:

1. /BUSRQ (PB15) low, with /IORQ, /RD, /WR (PB0–PB2) preset high.
2. Wait for /BUSAK (PA2) low.
3. Drive /IORQ, /RD, /WR and /MREQ (PC0) high and A0–A15 (PE0–PE15)
   to `0xFFFF`.
4. `cpsie i`, then either `wfi` until PA4 and the halt flag are low, or
   call `m4_command`.
5. `cpsid i`, release PE0–PE15, PB0–PB2 and PC0 to inputs, then /BUSRQ
   high.

**When the ESP asks, the request came one machine cycle late.** The loop
checks PA4 after each memory read, once /RD has gone high, and then pulls
/BUSRQ low and spins until /BUSAK goes low (`0x0800e708`). The Z80 samples
/BUSRQ at the rising edge of the last T state of a machine cycle. In an M1
cycle that's T4, after /RD has gone high, so the request is in time. In
any other memory read, /RD only goes high at the falling edge of T3, after
the sample. Then the Z80 runs one more machine cycle while the loop spins
and serves nothing:

* a read from a ROM the M4 serves gets the CPC's own ROM or the RAM
  underneath (no ROMDIS, no data);
* an I/O write to the ROM select or Gate Array isn't recorded, so the
  loop's idea of which ROM is mapped goes wrong afterwards.

Either way the Z80 can execute or copy garbage. This only happens on
holds the ESP starts, never on commands: `OUT &FC00` pulls /BUSRQ low
during the I/O cycle itself (`0x0800e872`). It is most likely when the M4
serves the code the Z80 is running, for example a lower ROM from
`romconfig.bin`.

**Fixed** in `stm32-firmware/src/m4firm.s` (see "Hand patches"): the end
of the read path (`0x0800e9da`) jumps to `bus_read_end` (appended). It
checks PA4 while the M4 still drives the data, before T3, and pulls
/BUSRQ low then. After /RD goes high it releases the data bus and starts
the hold only if /BUSRQ is low (GPIOB ODR bit 15). A PA4 that rises after
that check is picked up during the next read, instead of late.

**The loop never looks at /ROMEN.** Whether it answers a read depends
only on its own record of the Gate Array and ROM select writes. One
missed write, and it puts M4 ROM bytes on the bus while the CPC reads
screen RAM or its own BASIC ROM. On a 6128 an idle CPC at the BASIC prompt
showed colour garbage and restarted during web uploads (2.0.8: twice in
two uploads; with the bus-request fix above: once in four).

Checking /ROMEN (PB14) before driving was tried and **reverted**. Reading
it once right after the wake, or polling it while /RD was low, made the
6128 start with "Bad command" and stray pixels before "Ready", roughly
once in ten CPC resets (2.0.8 and the build without the check: none in
100 and in 50). /ROMEN evidently comes so late that the M4's byte is not
always on the bus in time.

**A short CPC reset can go unnoticed.** /RESET's falling edge (PB9,
EXTI9 event) wakes the loop. It then forgets its ROM state (restart at
`0x0800e69a`) only if both BRST (PB8) and /RESET read low
(`ands r1, r2, #0x300` at `0x0800e7c6`). After a short press of the M4's
CPC reset button, BRST may already be high again by then, and the CPC
restarts while the M4 still goes by its old ROM selection. **Changed:**
both tests (`0x0800e7c6`, `0x0800e7ce`) use /RESET alone (`#0x200`). The
"Bad command" seen while this was found came from the /ROMEN check, so
this change is a precaution, not a proven fix.

**Timing margin on the 6128s.** ROM data must be on D0–D7 before the
Z80 takes it, and on the 6128s (all with SGS Z80s) the margin is small.
Duke recalled timing problems with non-Zilog CPUs. Two experiments that
each made the M4 answer a little later both made the 6128 start with
"Bad command" now and then:

* checking /ROMEN before driving (about 60 ns later, one start in ten);
* running the bus loop from RAM at the top of SRAM: on the STM32F4,
  instructions then come over the same bus as the GPIO accesses, which
  is slower than flash through the ART cache.

Both were reverted.

**Changed** (experiment, see "Hand patches"): the loop polls instead of
sleeping. It slept in `wfe` (`0x0800e7b0`) until an EXTI event on /RD or
/WR falling. EXTI edge detection and the wake from sleep both come before
its first instruction. `bus_wait` (appended) reads GPIOB IDR in a tight
loop instead, and jumps straight to the read path (`0x0800e9bc`) or the
I/O write path (`0x0800e7d6`) with the address in `r1`. Without the edge,
it first waits for the cycle it just handled to end (/IORQ, /RD, /WR all
high), so that one isn't handled twice: an `&FE00` byte or an `&FC00`
command would be. Anything else, and /RESET low, goes on as in the
original.

So ESP interrupts only run while the Z80 is off the bus, and they never
delay a bus cycle. The Z80 runs no refresh cycles while it is off the bus.
How long that is depends on the traffic: every ESP frame (for example an
`NDAT` with up to 1460 bytes, plus the STM32's reply) and every command.

**Changed** (see "Hand patches"): the bus release keeps the control
lines driven. The original, at both release points (`0x0800e77a`
and `0x0800e904`), switched A0–A15, /MREQ, /IORQ, /RD and /WR to inputs
first and only then set /BUSRQ high. The Z80 drives the bus again only
after it has seen /BUSRQ high and raised /BUSAK, up to about two clocks
(500 ns) later. Until then the four control lines float, held only by
the STM32's internal pull-ups (about 40 kΩ); the board has no external
ones. The worry was that a dip on a floating /MREQ could start a stray
memory cycle. The later captures never showed a control line low during
a hold or its edges; the RAM damage came from the address lines (see
below). The change stays as a precaution.

`bus_release` (appended) sets /BUSRQ high with the control lines still
driven high, waits for /BUSAK high, then releases /MREQ and right after it
/IORQ, /RD and /WR. (A0–A15 were first released at the start as before;
see below for the later change.) It then continues
at `bus_wait_next`, without waiting for an idle bus first: the Z80's
first cycle may already have started. The reset path (`[0x10000410]`
= 1) is unchanged.

Risk: after /BUSAK goes high the Z80 drives /MREQ low within about half
a clock. The release takes a few STM32 instructions (well under 100 ns),
but if it is late, both sides drive /MREQ for a moment.

**Fixed** (see "Hand patches"): the address bus no longer jumps to
`0xFFFF` when a hold starts. This is the main fix for the 6128. Logic analyser captures on a failing
6128 (2.0.8 and 3.0.0) showed:
* [M] RAM damage of one data bit, 0 → 1, at several addresses with the
  same low 7 bits, in program code, text and screen RAM;
* [M] one case bracketed by a network hold, with no CPU write to that RAM;
* [M] in normal operation the Z80 changes A8–A15 only at four fixed points
  of the CPC's 1 µs memory cycle. The M4's switch to `0xFFFF` follows
  /BUSAK plus a few instructions and isn't tied to that cycle: at
  740–790 ns for command holds, mostly 970–980 ns for network holds.

[H] If the row address changes while the Gate Array starts a RAM cycle
(/RAS falling), a DRAM row can be disturbed. /RAS isn't on the expansion
port, so that isn't measured.

Both holds (`0x0800e708` ESP, `0x0800e880` command) now read GPIOE IDR
right after /BUSAK goes low, while the lines still hold the Z80's last
address, and drive exactly that: the output value first, then output mode.
The original wrote the mode first and the value second. The address lines
don't change at the start of a hold any more.

[M] That alone didn't stop the damage. **Changed** as well: `bus_release`
no longer releases A0–A15 before raising /BUSRQ. They had been left to
the pull-ups for up to about 500 ns until the Z80 drove them again, so low
lines could drift upwards while the Gate Array ran its RAM cycles. Now
they stay driven with the held address until /BUSAK goes high and are
released first, right before /MREQ and the other control lines.

[M] Result with both changes: with the analyser, 0 address changes in 96
holds while /BUSAK was low, and the Z80's first address after a hold
always at one of the four normal points. TELTEST 5 ran over an hour and
ROWTRAP 53 minutes to an hour clean, where 3.0.0 failed within minutes.
See "Release 3.0.0".

### Firmware CPC commands

The CPC talks to the firmware with the command packets of Duke's M4 ROM.
The command names are Duke's own and come from three places:

* [m4rom](https://github.com/M4Duke/m4rom)'s `m4cmds.i`
* `nmirom.s` in [m4hackmenu](https://github.com/M4Duke/m4hackmenu), which
  adds `C_COPYFILE2` 0x431C
* the developer section of
  [m4info.txt](http://www.spinpoint.org/cpc/m4info.txt), which adds
  `C_NMI` 0x431D and `C_ROMLOW` 0x433D

A command travels like this:

1. The Z80 writes `<size> <cmd lo> <cmd hi> <data…>` to DATAPORT `0xFE00`
   and then writes to ACKPORT `0xFC00`.
2. `cpc_bus_loop` (`0x0800e694`) sees the write to ACKPORT. It calls
   `m4_command` (`0x0800989c`) with interrupts enabled.
3. `m4_command` switches over 0x4301–0x43FF with a `tbh` table. Each case is
   a label inside the function: `cmd_open`, `cmd_read` and so on, named
   after the constant without `C_`.
4. The answer goes into the M4 ROM's copy in RAM at `0x20002810`, which
   the CPC sees as `0xC000`–`0xFFFF`:
   * The Z80 word at `0xFF02` points to the response, which has the form
     `<status> <cmd lo> <cmd hi> <data…>`.
   * `C_CONFIG` writes the config area at `0xFF04`.

Two commands are also handled outside `m4_command`:

* For `C_CTRBOOT`, the bus loop jumps to `cpc_bus_loop_ctr` (cartridge
  mode) without calling `m4_command`.
* After `C_RAMDISOFF` and `C_NMI`, the bus loop changes its own mode flag.

All 60 commands in the table match the documented constants. The other 194
codes go to `cmd_ret_empty`, which answers with status 0 and no data. These
include `C_FORMATTRACK` ("not implemented yet" in m4info) and the
`C_WRITE_COC` 0x4343 listed in `m4cmds.i`.

**Network commands.** The network commands ask the ESP through
`esp_send(tag, type, arg, data, len)`:

* `esp_send` sends `0x55`, the tag, `len + 3`, the type, a 16-bit argument
  and the data over SPI DMA.
* The `esp_net_*` helpers then wait for the reply flag at `0x2000c960`.
* The tags are C multi-character constants, so they read reversed in the
  image: `"KOSC"` is `'CSOK'`.

| command | tag | command | tag |
|---|---|---|---|
| `C_NETSOCKET` | `CSOK` | `C_NETHOSTIP` | `HOIP` |
| `C_NETCONNECT` | `NCON` | `C_NETRSSI` | `RSSI` |
| `C_NETCLOSE` | `NCLS` | `C_NETSTAT` | `NETS` |
| `C_NETSEND` | `NSND` | `C_GETNETWORK` | `GETN` |
| `C_NETBIND` | `BIND` | `C_HTTPGET`, `C_HTTPGETMEM`, `C_UPGRADE` | `HGET` |
| `C_NETLISTEN` | `LIST` | `C_TIME` (when the time is stale) | `NTPR` |
| `C_NETACCEPT` | `ACCP` | `C_WIFIPOW` (on) | `EVER` |

`C_NETRECV` sends no request. It copies from the socket buffer that the
ESP's messages fill.

**ROM commands.** The ROM commands change the CPC's ROM map in CCM RAM:

| address | contents |
|---|---|
| `0x10000000` | one pointer per upper-ROM slot, 16 KB each |
| `0x10000408` | the lower-ROM pointer |
| `0x10000414` | the NMI ROM flag |

The helpers that change it are:

* `roms_off_except` (`C_ROMSOFF`)
* `m4rom_off` / `m4rom_on` (`C_M4OFF`, `C_ROMSUPDATE`)
* `romlow_select` (`C_ROMLOW`)
* `nmi_trigger` / `nmi_off` (`C_NMI`, `C_NMIOFF`). `nmi_trigger` pulls PC7
  low, maps in the hack-menu ROM and copies the captured Z80 state into it.
* `roms_update` (`C_ROMSUPDATE`), which flashes new ROMs from
  `/m4/romslots.bin`
* `cpr_flash` (`C_CTRUPLOAD`)

`cpc_reset` holds PB8/PB9 low for 100 SysTick ticks. A tick is 10 ms, so
that is one second.

The helper names are guessed from what the code does and which command
uses it; the source is lost.

### Firmware ESP messages

The ESP also sends messages to the STM32 on its own. They come from its
web interface, from lwIP socket callbacks, and in answer to `esp_send`.

**How a message arrives.**

1. The ESP clocks a frame `0x55 <tag> <len> <data…>` into the SPI DMA
   buffer and raises PD4.
2. `EXTI4_IRQHandler` (`0x0800d4d0`) binary-searches the 32-bit tag over
   39 values and calls the handler.
3. The handler builds the reply `0x00 0x55 <tag> <u16 len> <data…>`.
   `esp_msg_reply` then re-arms the DMA with it and clears `EXTI_PR`.

Unknown tags, and payloads whose 16-bit byte sum doesn't match, get the
reply tag `FF FF FF FF`. The sum is checked for `HDAT`, `NDAT`, `NPEK` and
`WRTE`, which the ESP sends with `stm_send_sum`.

Most of the compared tags are not in the literal pool. GCC derived them
arithmetically from the previous one. They were recovered by walking the
compare tree and tracking `r2`.

The STM32 handlers are named `esp_msg_<tag>`. The ESP sender of each tag
is the function right after the literal pool holding it, and the
`stm_*` names in `esp8266-firmware/symbols.txt` are those senders.

**Answers to `esp_send` requests.** Eleven tags are replies to the
STM32's own requests: `CSOK NCON NCLS NSND BIND LIST ACCP HOIP RSSI NETS
GETN`. They all go to `esp_msg_answer`, which copies the payload into the
buffer of the waiting `esp_net_*` call and sets its flag. `HTCL` also
wakes a waiter: it ends an `esp_http_get`.

**Messages the ESP starts on its own.**

| group | tags | what the STM32 does |
|---|---|---|
| web file transfer | `OPEN READ WRTE SEEK SIZE CLSE` | works one FatFs `FIL` at `0x2000d2cc` |
| web file manager | `CDIR CHGD CMKD CERA` | lists the folder into `/m4/dir.txt`; ejects the disks and changes directory; `f_mkdir`; `f_unlink` |
| web ROM manager | `GROM CROM SROM` | reads the ROM config; reads a slot's name from `/m4/romslots.bin`; rewrites `romconfig.bin` and `romslots.bin` |
| web control | `mres cres chlt cnmi cctr run` → `MRES CRES CHLT CNMI CCTR RRUN` | resets the M4 (NVIC); resets the CPC; toggles CPC halt; NMI; boots the cartridge in flash; runs a file |
| config | `SAVC` | stores the 196-byte network config and writes `/m4/config.txt` |
| status | `EVER TIME` | stores the version word that `C_VERSION` prints; sets the RTC (see "Firmware RTC") |
| HTTP | `HDAT` | writes the chunk to a file or to the 16 KB `C_HTTPGETMEM` buffer |
| sockets | `SCKS NDAT NPEK` | updates the M4 ROM's sockinfo at Z80 `0xFF06`; appends to a socket's 4 KB receive buffer; replies the free space in that buffer |

The socket messages come from the ESP's lwIP callbacks, `sock_accept_cb`
and `sock_recv_cb`.

### Firmware socket buffer

Each of the four sockets (1–4) has a 4 KB linear receive buffer at
`0x20008960 + (socket − 1) × 0x1000`. Its two counters sit at
`0x2000c960 + (socket − 1) × 16`:

* `+0x914`: the write position.
* `+0x918`: the bytes waiting, which also go to the socket's sockinfo
  entry (+2, 16 bits) in the M4 ROM.

Both always move together. Three handlers use the buffer:

* **`esp_msg_ndat`** (`NDAT`, in the EXTI4 interrupt) checks the sum, then
  copies `min(len, 0x1000 − position)` bytes to the write position, adds
  that count to both counters, and replies with it. When the buffer is
  full, or the sum is wrong, it replies 0. An empty `NDAT` means the peer
  closed: sockinfo status 3. Nothing is dropped here: the ESP is told what
  was taken.
* **`esp_msg_npek`** (`NPEK`) replies `0x1000 − position`.
* **`cmd_netrecv`** (`C_NETRECV` 0x4335, socket, size) answers
  `<0> <len lo> <len hi> <data>` in the response buffer:
  * With more waiting than `size`, it copies `size` bytes. It then moves
    the rest to the start of the buffer (`memcpy` with overlapping ranges)
    and subtracts `size` from both counters.
  * Otherwise, it copies everything waiting and sets both counters to 0.

**`C_NETRECV` raced with `NDAT`.** `cpc_bus_loop` serves the CPC with
interrupts off. It turns them on only while it holds the CPC: while it
waits (`wfi`), and around `m4_command`. So the ESP interrupt can't delay a
bus cycle, but it can interrupt any command, `C_NETRECV` included. An
`NDAT` in the middle of `cmd_netrecv` does this:

* **During the "everything" case:** the length in the answer is read
  first, but the copy length and the reset come later. Data that arrives
  in between is counted, then wiped by the reset: lost. If it arrives
  before the copy, the copy is longer than the length the CPC sees, so
  those bytes are lost as well. The copy can then also run past `size`,
  up to 0x1000 bytes from Z80 `0xE806`, into the M4 ROM's data at
  `0xF400` and above.
* **During the "move the rest" case:** the new data lands at the old
  write position, but the counters are then lowered by `size`. So the CPC
  next reads `size` bytes of stale data (old data, shifted), and the last
  `size` bytes of the new data are never read. The counter updates are
  also read-modify-write, so an `NDAT` between the read and the write is
  lost from the count.

All of this matches gaps in a fast stream, and it becomes more likely the
more often the CPC polls while data arrives.

**Fixed** in `src/m4firm.s` (see "Hand patches"). `m4_command`'s `tbh`
entry for 0x4335 now points to `cmd_netrecv_locked`, appended at the end of
the image. It does `cpsid i` and jumps to `cmd_netrecv`. The bus loop turns
interrupts off itself after `m4_command` returns, so nothing turns them
back on early. Interrupts are now off for one copy of at most 2 KB plus a
move of at most 4 KB, at most a few hundred microseconds even byte by
byte, while the CPC is held anyway.
`NDAT` is then handled right after the command. The ESP waits for its
reply in any case.

Not changed: a `size` larger than the documented 0x800 still lets the
"everything" case copy up to 0x1000 bytes into the response buffer. The
`memcpy` used for the move copies forwards, which works for these
overlapping ranges (destination below source).

**Sockets stayed open across a CPC restart.** The M4 gets no reset signal
when the CPC restarts by a jump to 0, after a crash or CTRL+SHIFT+ESC. An
open connection went on delivering data. With nobody calling `C_NETRECV`,
the 4 KB buffer stayed full. lwIP offered the refused data again every
125 ms, and each `NPEK` held the CPC [M]: 8 holds a second for as long as
the sender kept going, and longer after it.

**Fixed** in `src/m4firm.s`: the M4 ROM's `init_rom` (Duke's `M4ROM.s`)
sends `C_CONFIG` with size 22 and offset 0 at every cold start, and nothing
else uses offset 0. `m4_command`'s entry for 0x43FE now points to
`cmd_config_restart`, appended:
1. For each socket 1–4 whose sockinfo entry isn't all 0 (status, state or
   bytes waiting, so the ESP has reported on it), it sends `NCLS` like
   `esp_net_close`. The ESP's `req_net_close` answers even for a socket it
   doesn't know.
2. Both waits have a time limit, so a dead ESP can't hang the CPC's
   start: `esp_send_bounded` is `esp_send` with its final loop limited to
   about 60 ms (it cancels the request then), and the answer wait gives up
   after about 100 ms. After either it skips the other sockets and points
   a late answer at the unused end of the command buffer.
3. With interrupts off it clears each socket's receive record
   (`0x2000d274`) and sockinfo entry, as `C_NETSOCKET` does.
4. It goes on to `cmd_config`.

After a module reset all sockinfo entries are 0, so nothing is sent. A
socket that was created but never reported on isn't closed.

### ESP request handlers

`esp_send` and the `esp_net_*` helpers on the STM32 go to the ESP's
`stm_request_isr` (`0x40106f60`):

1. `stm_isr_init` attaches the ISR to the GPIO interrupt (number 4).
2. The ESP is the HSPI master. In the ISR, it clocks in the frame:
   * the `0x55` start byte;
   * the tag and length, read into `0x3ffefd50`;
   * the type, the 16-bit argument and the data, read into `0x3ffefe1c`.
3. The ISR compares the tag over 15 values and calls the handler.

Each handler answers with `stm_send`, or with `stm_send_wait`, which also
waits for the STM32's echoed reply. Most handlers are named `req_<what>`.

| tag | handler | what it does |
|---|---|---|
| `CSOK` | `req_net_socket` | `tcp_new`; sets `tcp_arg`/`tcp_err`/`tcp_recv`/`tcp_sent`; replies the socket number |
| `NCON` | `req_net_connect` | `tcp_connect(…, sock_connected_cb)` |
| `BIND` `LIST` `ACCP` | `req_net_bind` `req_net_listen` `req_net_accept` | `tcp_bind`, `tcp_listen_with_backlog`, `tcp_accept(…, sock_accept_cb)` |
| `NSND` | `req_net_send` | `tcp_write`, `tcp_output` |
| `NCLS` | `req_net_close` | clears the callbacks, `tcp_close` |
| `HOIP` | `req_net_hostip` | `dns_gethostbyname`; `hostip_found_cb` sends the address as `SCKS` |
| `RSSI` | `req_rssi` | RSSI and station status, replied with the tag `NETS` (see below) |
| `NETS` | `req_netstat` | station status, plus the IP once it is 5 (got IP) |
| `GETN` | `req_getnetwork` | IP info, DNS servers, MAC |
| `HGET` | `req_http_get` | size, offset and mode, then `http_get(url)` |
| `SETN` | `req_setnetwork` | stores a piece of the config; on the last piece runs `wifi_apply_config`, `httpd_init` and `ntp_request` |
| `NTPR` | `ntp_request` | resolves the NTP server; `ntp_dns_found_cb` sends the UDP request that `ntp_recv_cb` answers |
| `EVER` | `stm_send_version` | `EVER` with 08 00 02 00 |

The lwIP callbacks report socket state changes with `SCKS (socket, err,
state)`:

| callback | state |
|---|---|
| `sock_connected_cb` | 3 |
| `sock_sent_cb` | 1 |
| `sock_err_cb` | 6 |

`sock_accept_cb` reports new connections, and `sock_recv_cb` sends the
received data.

**`sock_recv_cb` stops the ESP while the STM32's buffer is full.** It sends
each `pbuf` in `NDAT` chunks of up to 1460 bytes:

1. Before each chunk, it asks for the free space with `NPEK` and makes the
   chunk no larger. The STM32 keeps a 4 KB receive buffer per socket
   (`esp_msg_ndat`). It copies what fits and replies with the number of
   bytes it took. `NPEK` replies `0x1000` minus what is used.
2. When the STM32 takes less than the chunk, the ESP waits:
   `ets_delay_us(240000)`, then asks `NPEK` again, until there is room.
   The software watchdog is stopped meanwhile.
3. After the whole `pbuf`, it calls `tcp_recved` and frees it.

No data is lost, and step 3 gives TCP its flow control, but step 2 can run
for as long as the CPC doesn't read. In the non-OS SDK nothing else runs
during a callback: no Wi-Fi frames, beacons or pings are handled, and no
TCP timers run. To the access point the station is dead. A mesh that
steers clients may move it or drop it, and a long enough wait trips the
ESP's hardware watchdog.

**Fixed** in `src/patches.s` (see "Hand patches"). The `tcp_recv` literal
at `0x4023c7cc`, which `req_net_socket` and `sock_accept_cb` both use, now
points to `sock_recv_nowait`:

* It sends what the STM32 has room for, as before. After each accepted
  chunk, it moves that `pbuf`'s `payload` past the data, lowers `len` and
  the `tot_len` of the `pbuf`s up to it, and calls `tcp_recved` for the
  bytes.
* When the STM32 has no room (or takes nothing, as after a checksum
  error), it returns `ERR_MEM`. lwIP keeps the rest as
  `pcb->refused_data` (`pcb +132`). It offers it again from `tcp_fasttmr`
  every 250 ms, and before each new segment. It drops that segment's data
  while the old data is still held, and the sender repeats it.
* lwIP 1.4.0 reports a FIN to the callback (`p = NULL`) at once, even
  when data is still held, and the original would close the socket then.
  `sock_recv_nowait` instead marks the held `pbuf` with flag 0x20
  (`PBUF_FLAG_TCP_FIN` in later lwIP, unused here). It runs the original
  close handling (`sock_recv_cb` with `p = NULL`) once that data has
  been delivered, after clearing `refused_data`, which it has just freed.
* A FIN with nothing held goes straight to `sock_recv_cb`.

The retry interval of 250 ms is close to the original's 240 ms, so
throughput stays about the same.

**RSSI is answered with the tag `NETS`.** `req_rssi` sends `stm_send('NETS',
2, …)`. The STM32 sends every answer to `esp_msg_answer`, whatever its tag,
so `C_NETRSSI` still gets the two bytes. A periodic timer refreshes those
two bytes (`wifi_status_update`).

**The second `SETN` piece lands in the wrong place.** The STM32 sends the
196-byte network config with `esp_send_chunked('SETN', config, 196)`:

* the first piece is 160 bytes, with argument 0;
* the second is the last 36 bytes, with argument 160 (a byte offset) and
  type 1.

The ESP copies each piece to `0x3ffefd58 + arg × 196`, as if the argument
were a record index (the address is computed with `subx8`, `subx8`,
`addx4`, that is 196 × arg). The first piece arrives correctly. The second
goes to `0x3fff77d8`, which lies between the end of `.bss` (about
`0x3fff0bd0`) and `0x3fffc000`, so it is written into the heap. Those 36
bytes are characters 20–55 of the NTP server name, which starts at offset
`0x8c`. The ESP's own copy of the name keeps only its first 20 characters. The
rest of that buffer is zero-filled `.bss` and is never written, so the cut
name is still terminated. Names of up to 20 characters work. The default
`ntp.inet.tele.dk` has 16 characters.

Longer names are silently cut to 20 characters, and every config upload
writes 36 stray bytes into the ESP's heap. The cut also spreads back to the
STM32: `stm_send_config` (`SAVC`) sends the ESP's copy, so saving the web
settings writes the cut name into `/m4/config.txt`.

**Fixed** in `src/iram0_3.s` (see "Hand patches"): `req_setnetwork` now
copies to `0x3ffefd58 + arg`. The two `subx8` became `nop` and `addx4`
became `add`, so the image keeps its size and layout. A name already cut
in `config.txt` stays cut until it is entered again.

### ESP web interface

The web server is lwIP 1.4's contrib `httpd`. It identifies itself as
`Server: lwIP/1.3.1`, because lwIP 1.4's `httpd_structs.h` still has that
string. Its POST interface (`httpd_post_begin` and the other `httpd_post_*`
callbacks) only exists from 1.4 on. Its pages come from the built-in file
system in `www/`. `httpd_init` calls two set-up functions:

* `ssi_init` registers `ssi_handler` for 23 tags (`ssi_tags`).
* `cgi_init` registers five CGI URLs. All five go to one function,
  `http_cgi` (`0x4023b3ec`). lwIP passes it the URL's index, its
  parameter names and its values. It returns the page to show.

**CGIs.** `cgi_init` copies the table to RAM in the order config,
checkbox, checkbox2, checkbox3, checkbox4, so those are indices 0–4.
`/config.cgi` handles one parameter per form:

| parameter | page | action | then shows |
|---|---|---|---|
| `zone` `ntp` `navn` `ssid`(+`pw`) | settings | sets the time zone, the NTP server (cut to 31 characters), the device name (at most 14 characters, uppercased, `_` for any of `` \*+=\|:;"?<>,`` and space) or the Wi-Fi network and password (password cut to 63 characters); `stm_send_config` | settings or `/restart.shtml` |
| `ip`(+`nm` `gw`) `dns1`(+`dns2`) | settings | parsed with `mini_sscanf("%d.%d.%d.%d")`; `stm_send_config` | `/restart.shtml` |
| `mres` `mrs2` `cres` `chlt` `cnmi` `cctr` | control | `stm_m4_reset`, `stm_cpc_reset`, `stm_cpc_halt`, `stm_cpc_nmi`, `stm_cpc_cartridge` | `/control.shtml` |
| `run` `run2` | files | `stm_run`, then `stm_cpc_reset` | `/running.shtml` |
| `rm` `mkdir` `ls` `cd` `cd2` | files | `url_decode`, then `stm_file_erase`, `stm_mkdir`, `stm_dir_list`, `stm_chdir` | `/files.shtml` |
| `m4` `m4rb` `lwsl` | roms | sets the ROM config +4 (M4 ROM slot), +8 (romboard start) or +16 (lower-ROM slot); `stm_rom_config_set` | `/roms.shtml` |

The checkbox CGIs set a flag to 1 if the value is `on` and to 0 if it is
missing. They send the config on only when the flag changes:

| URL | flag | sent with |
|---|---|---|
| `/checkbox.cgi` | DHCP (config +132) | `stm_send_config` |
| `/checkbox2.cgi` | M4 ROM enabled (ROM config +0) | `stm_rom_config_set` |
| `/checkbox3.cgi` | lower ROM enabled (+12) | `stm_rom_config_set` |
| `/checkbox4.cgi` | use only 16 slots (+20) | `stm_rom_config_set` |

**SSI.** `ssi_handler` (`0x4023aff0`) fills each `<!--#tag-->`. Most tags
become the start of an input element with the current value, for example
`<input value="…"`. The page then completes the element:
`<!--#ntp--> type="Text" name="ntp"/>`. The handler switches over the tag's
index through `ssi_handler_cases`. `config` is the network config at
`0x3ffefd58`, the block that `SETN` fills. `romconfig` is the ROM config
that `stm_rom_config_get` (`GROM`) reads from the STM32 into `0x3fff07c8`.

| # | tag | page | inserts | from |
|---|---|---|---|---|
| 0 | `tz` | settings | `<input value="%d"` | config +136, the time zone in hours |
| 1 | `name` | settings | `<input value="%s"` | config +0, the device name |
| 2 | `dhcp` | settings | `<input checked` or `<input` | config +132 = 1. When DHCP is on, it also calls `wifi_get_ip_info(STATION_IF, config +112)`, so `ip`, `nm` and `gw`, which follow it on the page, show the current lease |
| 3–7 | `ip` `nm` `gw` `dns1` `dns2` | settings | `<input value="%d.%d.%d.%d"` | config +112, +116, +120, +124, +128 |
| 8 | `mac` | settings | `%02X:…:%02X`, text only | `wifi_get_macaddr(STATION_IF, config +190)` |
| 9 | `ver` | settings | `2.0.8` (3.0.0 in the patched build), text only | constants in the code |
| 10 | `romn` | roms (32 times) | the slot's name, text only | `stm_rom_name` (`CROM`) for slot `0x3ffe9c30`. That counter goes up by one per tag and wraps from 31 to 0 |
| 11 | `ssid` | settings | `<input value="%s"` | config +16, 32 bytes. The byte at +48 is zeroed while the value is printed, because the SSID may fill all 32 bytes |
| 12 | `pw` | settings | `<input value="%s"` | config +48, the Wi-Fi password, in clear text |
| 13 | `time` | settings | `hh:mm:ss yyyy-mm-dd`, text only | `ssi_time`: it starts a new `ntp_request` and prints the last NTP time (`0x3fff0a08`). Before the first answer, it inserts nothing |
| 14 | `ntp` | settings | `<input value="%s"` | config +140, the NTP server |
| 15 | `gurl` | restart | `<meta content="10;url=http://%s` | config +0, the device name. It also calls `stm_m4_reset` (`MRES`), and the STM32 resets itself (`esp_msg_mres`) to use the new settings |
| 16 | `m4en` | roms | `<input checked` or `<input` | romconfig +0 = 1, the M4 ROM. It also reads the ROM config, for this tag and the five that follow it |
| 17 | `m4` | roms | `<input value="%d"` | romconfig +4, the M4 ROM's slot |
| 18 | `m4rb` | roms | `<input value="%d"` | romconfig +8 |
| 19 | `lwen` | roms | `<input checked` or `<input` | romconfig +12 = 1, the lower ROM |
| 20 | `lwsl` | roms | `<input value="%d"` | romconfig +16, the lower ROM's slot |
| 21 | `rs16` | roms | `<input checked` or `<input` | romconfig +20 = 1, "use only 16 slots" |
| 22 | `rurl` | running | `<meta content="2;url=http://%s` | config +0, the device name |

The two `meta` tags make the browser go back to the device by its name:
`restart.shtml` goes to `/settings.shtml` after 10 seconds, and
`running.shtml` goes to `/files.shtml` after 2 seconds. That only works
when the name resolves on the local network.

An unknown tag is replaced with `<b>tag</b>` (`http_send_data`).

Some details of the tags:

* **`romn`:** the counter is never reset. It assumes that every load of
  `roms.shtml` reaches all 32 tags. After a load that stops early, the
  names are shifted by that many slots until the counter wraps again.
* **Time:** `ntp_recv_cb` turns the NTP time into a `struct tm` with
  `gmtime` and adds the time zone hours. `tm_eu_dst` (`0x4023d2d8`) then
  applies EU summer time, whatever the time zone. It adds one hour from
  the last Sunday of March to the last Sunday of October. On those Sundays
  it compares the seconds of the day, in local standard time, with fixed
  values: 7199 in March and 3599 in October. So the original started summer
  time at 02:00 and ended it at 01:00 local standard time. The EU switches
  at 01:00 UTC, which is 02:00 in Germany (UTC+1) and 01:00 in the UK. So in
  Germany summer time ended an hour early, and in the UK it started an hour
  late. `ssi_time` and `stm_send_time`, which sets the STM32's RTC, both
  show this time.

  **Fixed** in `src/patches.s` (see "Hand patches"). The two `l32r` loads
  of those values (`0x4023d32b`, `0x4023d360`) became `call0
  dst_switch_secs`. It returns the last second before 01:00 UTC in local
  standard time, `(1 + tz) × 3600 − 1`, with `tz` from config +136. The
  date test still uses the local date, which is the same as the UTC date
  at 01:00 UTC for all European time zones. Outside Europe the EU rule is
  still applied, as before.
* **No length checks:** `ssi_handler` ignores the buffer length it is
  given and uses `ets_sprintf`. The longest values (the 63-character
  password and the `meta` lines with a 31-character name) fit in lwIP's
  default insert buffer of 192 bytes.

**The "Rom number" field is broken.** In `roms.shtml`, the field for the
M4 ROM slot uses the tag `<!--#m4rm-->` and the field name `m4rm`. The
firmware knows only `m4` for both. So the page shows the bold text
`m4rm type="Text" name="m4rm"/>` instead of an input box. Its Set button
submits nothing that `http_cgi` handles, and the slot can't be set from
the web interface. Every other form field matches a parameter `http_cgi`
compares.

**Fixed** in `www/roms.shtml` (see "Hand patches"): the field now uses
`<!--#m4-->` and `name="m4"`. Four spaces before `/>` keep the file's
length, so no other file in the web file system moves.

The uploads are POST requests and don't go through `http_cgi` (see "ESP
uploads").

**New web interface.** `index.shtml` is a single-page app (Preact and
TypeScript, source in `web/`). It is one file of about 46 KB with its
script and styles inlined, because the web file system has only 20 slots
and no gzip. It needs no firmware change: it reads the existing pages and
sends the same CGIs and uploads as Duke's pages.

| Section | Reads | Sends |
|---|---|---|
| Overview | `settings.shtml` (version, IP, MAC, time); the first line of `/sd/m4/dir.txt` (the folder the file manager listed last) | `config.cgi?mres=`, `cres=` |
| Files | `/sd/m4/dir.txt` after `config.cgi?ls=` | `ls`, `cd`, `mkdir`, `rm`, `run2` (Start on a `.dsk` lists the image and runs `DISC`/`DISK`, else `MENU`, `START`, `RUN`, `LOADER`, `BOOT` or `GO`, else its only `.BAS`, `.BIN` or file, else a file named like the image); uploads to `/upload.html` (field `file`, filename = target path); downloads from `/sd/…` |
| ROMs | `roms.shtml` (options and 32 slots) | `checkbox2.cgi`, `checkbox3.cgi`, `checkbox4.cgi`, `config.cgi?m4=`/`m4rb=`/`lwsl=`; `roms.shtml?rmsl=N`; uploads to `/roms.shtml` (`slotnum`, `slotname`, `uploadedfile`; cartridge = slot 48) |
| Control | — | `config.cgi?mres=`, `cres=`, `chlt=`, `cnmi=`, `cctr=`, `run=`, `cd2=` |
| Control, firmware update | `/sd/m4/dir.txt` after `config.cgi?ls=/`; `/sd/m4/report.txt` | uploads to `/upload.html` as `/M4FIRM.BIN` and `/ESPFIRM.BIN`; `config.cgi?mres=` |
| Settings | `settings.shtml` (the `<input>` values the SSI tags write) | `config.cgi` per form (time zone, NTP, name, Wi-Fi, address, DNS), `checkbox.cgi` (DHCP) |

**Firmware update** (Control). The page checks each file before it uploads
it, the way the board would: the header size, that the header's total size
matches the file, the CRC (`src/firmware.ts`, the same STM32 CRC as
`tools/m4img.py`), and what the payload is (an ESP image starts with
`0xE9`; the STM32 firmware with its vector table). It also checks the size:
a `M4FIRM.BIN` has to end below sector 6 (at most `0x38000` bytes), because
the bootloader erases as many sectors as the file needs. The file is
uploaded under the name the board looks for, whatever it was called. Then
the page lists the root and compares the sizes. After "Restart M4 to
install" it waits for the board; with an `ESPFIRM.BIN`, first until it goes
offline and then until it is back. Then it checks the root until both files
are gone, because the board deletes them at every start, installed or not
(the bootloader skips a bad `M4FIRM.BIN` without a message, and the
firmware deletes it anyway). A file still there means the board didn't
look at it, for example because the card wasn't ready after the reset. With
an `ESPFIRM.BIN`, it also shows `/m4/report.txt`. A damaged byte that
leaves the size unchanged is only caught by the board's own CRC check;
reading the file back would hold the CPC too long.

Forms that make the ESP answer with `restart.shtml` (Wi-Fi, address, DNS,
M4 reset) show a wait screen that polls `/upload.html` until the board is
back. ROM changes take effect at the next M4 start, so the ROMs section
offers "Restart M4 now". `roms.shtml` is always loaded completely: an
aborted load would leave the `romn` counter in the middle (see above).

The board can't tell the web page the CPC's current folder (the one `|CD`
sets): listing a folder for the page (`CDIR`) uses `f_opendir` and doesn't
change it, and no ESP message asks for it.

`|CPM` from a disc image is not offered: it doesn't work [M: `|CD` into
a `.dsk`, then `|CPM`, on a 6128]. The M4 ROM doesn't register
`|CPM`, so it goes to AMSDOS, which boots through the real disc
controller. The M4 serves image sectors only through the BIOS calls
0x84/0x85, which the boot and the CP/M BIOS don't use. Duke's ROM has a
commented-out `cpm:` boot through `read_sector` that was never finished.

Duke's pages stay in the file system unchanged. His start page is now
`classic.shtml`. The new interface doesn't link to it, but it can be
opened directly at `/classic.shtml`, and all its links still work.

To try the interface without flashing, run it on the computer and let it
pass everything else through to the board:

```sh
cd web && M4_HOST=192.168.1.50 npm run dev
```

`npm test` checks the page parsers against the real pages in `www/`, with
the SSI tags filled in the way the ESP does.

### ESP uploads

lwIP's `http_recv` hands a POST to three callbacks that Duke wrote:

1. `httpd_post_begin` (`0x4023bd38`)
   * The response page is the POST's URI, or `index.shtml` if the URI is
     longer than 127 characters.
   * A URI that starts with `/roms.shtml` starts **ROM mode**, with slot 15
     as the default. Every other URI is a **file upload**.
   * It reads `Content-Length` itself and subtracts the closing boundary
     (`boundary=` length + 8).
   * It stops the software watchdog for the upload.
2. `httpd_post_receive_data` (`0x4023bdfc`) runs once per received
   `pbuf`.
   * In the part headers, it reads `slotname` (32 characters) and
     `slotnum`.
   * It reads `filename="…"` and turns it into `/<name>` (at most 63
     characters).
   * Once the part's data starts, it opens the target through the STM32
     and writes everything that follows with `stm_file_write`.
3. `httpd_post_finished` (`0x4023c130`)
   * It closes the file. After a ROM upload, it also writes the slot's
     33-byte entry in `/m4/romconfig.bin` (offset 32 + slot × 33): status
     2 and the slot name.
   * The STM32's `roms_update` takes status 2 as "flash this ROM" and then
     sets it to 1.
   * `http_close_conn` also calls it when a connection drops in the middle
     of an upload, so a partial file is closed.

These are the targets `httpd_post_receive_data` opens:

| upload | from | target |
|---|---|---|
| file | `files.shtml` (JavaScript `FormData` field `file`, name = current folder + file name; `POST /`) or `upload.html` | `/<filename>`, created or overwritten (`FA_CREATE_ALWAYS \| FA_WRITE`) |
| ROM | `uploadrom.shtml` → `roms.shtml`, slot 0–31 | `/m4/romslots.bin` at slot × 16 KB, if the data is at most 0x4080 bytes (16 KB plus a 128-byte header) |
| cartridge | `uploadctr.shtml` → `roms.shtml`, slot 48 | `/CARTIMG.BIN`, created or overwritten |

Some details of the ROM upload:

* **Header removal:** in ROM mode, the first 128 bytes are dropped when
  they are a valid AMSDOS header. The test is that the 16-bit sum of
  bytes 0–65 equals bytes 67–68. AMSDOS sums bytes 0–66, but byte 66 is
  the top byte of the file length, which is 0 for anything under 64 KB.
* **Out-of-range slots:** slot numbers above 31, other than 48, become 30.
* **Oversized ROMs:** a ROM upload larger than 0x4080 bytes doesn't go into
  a slot. It is saved as `/<filename>` in the root of the SD card. The
  original left ROM mode on, so `httpd_post_finished` still marked the slot
  as status 2 with the new name. The STM32 then flashed the slot's old
  data from `romslots.bin` under that name.

  **Fixed** in `src/irom0.s` and `src/patches.s` (see "Hand patches"). At
  `loc_4023bfe2`, where both kinds of upload open `/<filename>`, the
  `movi a3, 10` / `or a2, a1, a1` pair became `call0 upload_as_file` and a
  `nop`. `upload_as_file` sets the mode to 0 through a15 (the upload state
  `0x3fff07e4`) and then loads the same two registers. The oversized file
  is then handled like any file upload. The slot stays as it was, and the
  AMSDOS header is kept, so the file is saved exactly as uploaded. A file
  upload already has mode 0, so it is not affected.
* **Cartridge slot test:** the code that picks `romslots.bin` compares the
  slot with 38 (`movi.n a2, 38` at `0x4023bfa6`), not 48. A cartridge
  upload (slot 48) of at most 0x4080 bytes is therefore written into
  `romslots.bin` at 48 × 16 KB, past the 32 slots, instead of into
  `/CARTIMG.BIN`. Slot 38 never occurs, because slots above 31 other than
  48 become 30, so the test never matched. Cartridge images are normally
  larger than 0x4080 bytes and went to `/CARTIMG.BIN` anyway.

  **Fixed** in `src/irom0.s` (see "Hand patches"): the test now compares
  with 48, so every cartridge upload goes to `/CARTIMG.BIN`.

**Writing to the SD card.** `stm_file_write` sends the data in `WRTE`
messages of up to 1460 bytes and ignores the byte count in each reply.
There is no free-space check and no delay loop. The STM32 calls `f_write`
in its EXTI4 handler and replies when it is done (`esp_msg_wrte`). So the
ESP waits for one SD write per chunk, usually a few milliseconds. The CPC
stays held for the whole message (see "Firmware bus loop").

The wait is in `stm_send_sum`, which every ESP message to the STM32 uses.
After the frame, it polls the STM32 for the 0x55 that starts the reply.
The original gave up after 600,000 polls, roughly 0.3–0.6 s at the 40 MHz
HSPI clock (`SPI_CLOCK` = 0x1040). It then read garbage as the reply, saw
the wrong tag, and sent the whole frame again, forever. One slow SD write
can take that long: the SD specification allows up to 250 ms per block,
and one chunk can need several blocks plus FAT updates. Then the chunk
could be written twice, or the next frame could start while the STM32
was still handling the last one.

**Changed** in `src/patches.s` (see "Hand patches"): the literal at
`0x40220e74`, through which all callers reach `stm_send_sum`, now points to
`stm_send_sum_patched`. It's a copy of the IRAM original, which stays
unused, with these changes:

* The poll gives up after **2 s**, measured on the 1 MHz WDEV timer
  (`0x3ff20c00`) instead of by counting polls. That's well below the
  hardware watchdog's ~6 s.
* Before it resends, it prints why, on the ESP's UART0 (115200 baud,
  `uart_div_modify(0, 694)`; test points TP1/TP2):
  * `stm_send_sum: WRTE no reply after <us> us (<polls> polls), resending`
  * `stm_send_sum: WRTE wrong reply tag <hex> after <us> us, resending`
    (a reply that arrived but didn't match, for example `ffffffff` after a
    bad checksum)
* Any reply that took 100 ms or more is printed:
  `stm_send_sum: WRTE reply after <us> us`.

The original's 0.3–0.6 s is an estimate. The poll count in the "no reply"
line gives the real rate. Calls into IRAM (`spi_xfer`, the ROM's
`gpio_output_set` and `ets_delay_us`) go through literals, since `call0`
can't reach them from flash. All callers already run from flash, so the
flash cache is always on when it runs.

**Changed** too (see "Hand patches"): the STM32 now replies to `WRTE`
before it writes, so a slow SD write no longer looks like a lost reply.

The protocol has a busy flag (`[0x200001fc]`). While it is set, the SPI1
handler (in RAM at `0x20001134`) answers every byte with 0x01 and doesn't
store it. Its own answers run one byte behind: each interrupt loads the
answer to the *next* byte. SPI1 preempts EXTI4: the start-up code sets
`AIRCR` to priority group 5, two preemption bits (`0x0801bd72`), before
`NVIC_Init` gives EXTI4 preemption 2 and SPI1, SDIO and DMA2 stream 3
preemption 0. That's also why `f_write`, which waits for the SDIO and DMA
interrupts, works inside the EXTI4 handler.

* **STM32.** The EXTI4 handler's `WRTE` branch (`0x0800d59a`) jumps to
  `esp_msg_wrte_early` (appended):
  1. It checks the sum like `esp_msg_wrte`. A bad sum goes on to
     `esp_msg_wrte`, which sends the `FF FF FF FF` reply as before.
  2. It arms the `WRTE` reply with the chunk length as its value (it was
     `f_write`'s byte count; the ESP ignores it) and clears the busy flag,
     the same way `esp_msg_reply` does.
  3. It waits until the ESP has clocked out the reply (bytes left at
     `0x2000020c` = 0), for at most about a second.
  4. It sets the busy flag, calls `f_write` on the data in the receive
     buffer, and clears the flag.

  The CPC stays held during the write, as before: the bus loop can't run
  until the EXTI4 handler returns.
* **ESP.** `stm_send_sum_patched` raises CS (`GPIO15`) and then clocks
  single bytes, before it raises GPIO0 for the frame, until the answer
  isn't 0x01. It ignores the first answer, which still shows the state at
  the end of the last transfer. When the STM32 is idle, that's two extra
  bytes per message. The bytes land in the receive buffer, and the rising
  GPIO0 (`esp_msg_rearm`) resets it. It gives up after 2 s and sends the
  frame anyway. It prints:
  * `stm_send_sum: <tag> STM32 still busy after <us> us (<polls> polls), sending anyway`
  * `stm_send_sum: <tag> waited <us> us (<polls> polls) for the STM32 to finish`
    when the wait took 100 ms or more.

So the reply wait and the busy wait each have their own 2 s limit. The
worst case before a resend is about 4 s, still below the hardware
watchdog. During the busy wait the ESP doesn't resend, so a slow write is
no longer written twice. The ESP still waits for each write before the
next message, but now the wait is outside the reply.

**Both firmwares must be updated together.** With the new STM32 and an
old ESP, a frame sent during the write is dropped (all bytes answered
0x01), and the STM32 then handles the old `WRTE` frame a second time. With an old
STM32 and the new ESP nothing breaks: the busy wait just costs two bytes.

The busy wait also sees `esp_send`, which sets the flag while it builds a
request to the ESP. When the ESP sends while such a request is armed, its
bytes eat into the request. The original had the same race: the frame
itself would have gone into that request.

**Changed:** the busy wait now runs only before `WRTE` frames
(`lit_ss_wrte`). Only an SD write keeps the STM32 busy for long, and
`WRTE` frames follow each other during an upload. With the wait before
every `NDAT`, TELTEST 5 on a 6128 hung with garbage on screen after 18 and
3–4 lines; with ESP 2.0.8 and the same STM32 build it ran well past that.
[H] The two extra bytes per `NDAT` eat into the STM32's armed requests
(`NSND`, `NETS`, …), which TELTEST sends all the time.

**Removing a ROM** is not a POST. The page links to
`roms.shtml?rmsl=N`, and `fs_open` notices the parameter. It writes
status 3 ("remove") and an empty name into slot N's `romconfig.bin` entry,
then serves `roms.shtml`.

**Files behind the web server.** `fs_open`, `fs_read`, `fs_close` and
`fs_bytes_left` are Duke's, and keep 10 open files at `0x3fff0838`:

* **SD card files:** paths starting with `/sd` are read from the SD card
  through the STM32 (`stm_file_open`/`size`/`seek`/`read`/`close`). For
  example, the file list loads `/sd/m4/dir.txt`. `%20`, `%26`, `%2B` and
  `%2D` in those paths are decoded, and the data pointer `0xdeadbeef`
  marks such a file.
* **Built-in files:** all other paths come from the built-in web file
  system (magic `DUKE`).

### Firmware RTC

`get_fattime` (`0x080084e4`) gets the date and time from Duke's RTC code
(`0x080100b8`–`0x0801055f`). That code uses the LL RTC driver, plus
StdPeriph's `RTC_WaitForSynchro` (similarity 1.00) and `NVIC_Init`:

* `rtc_init` is ST's StdPeriph example `RTC/RTC_LSI` ported to registers
  and LL, with the steps of its `RTC_Config()` and `GetLSIFrequency()`
  inlined:
  * It runs the RTC from the LSI and measures the LSI against PCLK1. TIM5
    CH4 is remapped to the LSI, with capture prescaler 8, and two captures
    are taken.
  * The capture handler is `TIM5_IRQHandler`, which `rtc_init` installs in
    the RAM vector table.
  * The synchronous prescaler is then set to `LSI/128 − 1`, as in the
    example's `main()`.
  * Finally it turns on the time stamp on the falling edge.
* `rtc_get_datetime` reads TR/DR into an `LL_RTC_TimeTypeDef`/
  `LL_RTC_DateTypeDef` and returns day, month, year (since 2000), hour,
  minute and second in binary.
  * `get_fattime` packs these values into the FAT timestamp format.
  * `C_TIME` (`0x4324`, `cmd_time`) formats them as `"%02d:%02d:%02d %04d-%02d-%02d"`.
    If its last request is more than five minutes old, it also asks the ESP
    for a new time with `NTPR`.
* `rtc_set_datetime` handles the ESP's `TIME` message. It converts the
  fields to BCD, works out the weekday (`rtc_weekday`), calls
  `LL_RTC_TIME_Init`/`LL_RTC_DATE_Init`, and writes ST's "RTC configured"
  marker 0x32F2 to backup register 0.

The `TIME` payload works by accident. On the ESP, `ntp_recv_cb`
(`0x4023d07c`) does three things:

1. It converts the NTP transmit time with `gmtime` and adds the time-zone
   hours.
2. It prints the time with `os_printf`.
3. It calls `stm_send_time(tm)`.

`stm_send_time` sends 36 bytes, `sizeof(struct tm)`, from its own stack
instead of from `tm`. Those bytes start with the `tm` pointer, and the
rest is what `os_printf_plus` left there: it saves its register arguments
at the top of its 176-byte frame, where `stm_send_time`'s frame now lies.
The STM32 reads the fields at the offsets those arguments landed at:

| offset | field |
|---|---|
| 4 | hour |
| 8 | minute |
| 12 | second |
| 16 | year + 1900 (the STM32 takes `(year + 48) & 0xff`, which is the year since 2000) |
| 20 | month + 1 |
| 32 | day of month (the printf's stack argument in the caller's frame) |

The STM32's offsets match exactly where that `os_printf` call leaves its
arguments. Any change to that `os_printf` call, or to the ESP's stack use,
would break the clock.

### Firmware SD card driver

The firmware (`0x0801591c`–`0x08017874`) uses the same Majerle
`fatfs_sd_sdio.c` as the bootloader, which Duke ported from StdPeriph to the
STM32Cube LL API:

* Commands and data go through the LL SDMMC functions
  `SDIO_SendCommand`, `SDIO_ConfigData`, `SDIO_ReadFIFO` and
  `SDIO_GetResponse`.
* `SD_LowLevel_Init`/`SD_LowLevel_DeInit` use `LL_GPIO_Init`, and the DMA
  setup uses `LL_DMA_Init`/`LL_DMA_DeInit`.
* StdPeriph's `SDIO_ClockCmd`/`SDIO_DMACmd` survive inlined, as bit-band
  writes to `0x422580a0` (CLKCR.CLKEN) and `0x4225858c` (DCTRL.DMAEN).
* A copy of StdPeriph's `DMA_ClearITPendingBit` is still linked.

Its `disk_read`/`disk_write` call `SD_ReadMultiBlocksFIXED`/
`SD_WriteMultiBlocksFIXED(buff, sector, 512, count)` unconditionally. This
matches Majerle's revisions from February and March 2015 (f9b13efd25,
d1e171b8a0, 28c44d65ae). Later revisions call the plain
`SD_ReadMultiBlocks`/`SD_WriteMultiBlocks` with `sector << 9` instead.
The FIXED variants send the commands first and set up DMA last. The plain
ones set up DMA first, which tells the two apart in the image.

Most functions were named by comparing them with the named bootloader
driver: 20 score 0.90 or more, including `CmdResp1Error`, `disk_ioctl`,
`disk_status`, `SD_GetState`, `SD_SendStatus` and `SD_Wait*Operation`,
which all score 1.00. The rest were named by their SD command numbers, DMA
direction and call graph. `SD_GetCardStatus`, which the bootloader does not
link, was checked against Majerle's source.
`CmdResp2Error` and the plain `SD_ReadMultiBlocks` are not present as
separate functions. Besides FatFs, Duke's code calls `disk_read` directly
at `0x0800a830` to read up to four raw sectors.

## How the disassemblers work

Both tools do recursive-descent code discovery. They start from the vector
table or entry point and follow calls, branches, jump tables
(`tbb`/`tbh`/address tables on ARM; `j` tables and address tables on
Xtensa), function pointers in literal pools and data, and speculative
decoding of left-over gaps with strict plausibility checks. Literal pools
and data pointers into the image become labels. Regions marked as `blob` in
`symbols.txt` are kept as opaque binary files and never scanned for
pointers. Finally, the generated source is assembled and linked at the
original addresses and compared instruction by instruction. Anything that
doesn't reproduce exactly is pinned to its original width (ARM) or emitted
as raw bytes. In the current output none needed raw bytes.
