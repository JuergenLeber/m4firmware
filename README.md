# M4 board firmware – rebuildable disassembly

Duke's M4 board firmware (see the [`m4hardware`](m4hardware/) submodule) is only
available as binaries. This project turns the three binaries into assembler
sources that rebuild **byte-for-byte identical** images and can be edited
and extended: every code and flash reference goes through a label, so code
can be inserted or moved and the linker fixes up all references.

| subproject | original | target | load address |
|---|---|---|---|
| [stm32-bootloader](stm32-bootloader/) | `m4board_bootloader.bin` | STM32F407VG (Cortex-M4F) | `0x08000000` (flash sectors 0–1) |
| [stm32-firmware](stm32-firmware/) | `M4FIRM.BIN` v2.0.8 | STM32F407VG | file at `0x08008000`, image at `0x08008200` |
| [esp8266-firmware](esp8266-firmware/) | `ESPFIRM.BIN` v2.0.8 | ESP8266 (ESP-12F, Xtensa LX106), non-OS SDK 2.2.1 | flash `0x0` + irom0 at `0x10000` |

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
```

Outputs: `stm32-bootloader/build/m4board_bootloader.bin`,
`stm32-firmware/build/M4FIRM.BIN`, `esp8266-firmware/build/ESPFIRM.BIN`.
Each subproject has its own `Makefile` with the same targets.

## Layout

```
tools/armdis.py     Thumb-2 disassembler -> reassemblable GNU as source
tools/espdis.py     Xtensa LX106 disassembler -> reassemblable GNU as source
tools/m4img.py      M4FIRM.BIN / ESPFIRM.BIN container (header + CRC)
tools/espimg.py     ESP8266 flash image builder (ELF -> 0xE9 image + irom0)
tools/webfs.py      ESP built-in web file system pack/unpack
tools/sdkmatch.py   names ESP SDK functions/data by matching the SDK libraries
*/symbols.txt       names and classification overrides for the disassembler
esp8266-firmware/symbols-sdk.txt   generated SDK names (make sdk-symbols)
*/src/              generated sources (+ embedded binaries)
*/link.ld           linker script with the original addresses
esp8266-firmware/www/   web pages served by the ESP (packed at build time)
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
order.

## What is in the images

* **Bootloader**: GCC/newlib, STM32 Standard Peripheral Library (including
  the CRC unit), FatFs. It reads `/M4FIRM.BIN` from the SD card, checks it
  and programs it.
* **STM32 firmware**: GCC/newlib, StdPeriph, FatFs. Two Z80 binaries are
  embedded. They are extracted to `src/z80_m4rom.bin` (the 16 KB M4 ROM,
  part of `.data`, so it runs from RAM at `0x20002810`) and
  `src/z80_nmirom.bin` (the "M4 Hack Menu"; `/NMIROM.BIN` on the SD card
  overrides it). The assembler pulls both in with `.incbin`, so they can be
  replaced without touching the ARM code.
* **ESP8266 firmware**: Espressif non-OS SDK 2.2.1 (cfd48f3), lwIP 1.3.1
  httpd, Duke's application code, and the web file system.

## Editing

The generated `.s` files are now the source code. Typical workflow:

1. **Analysis phase**: give functions and data names in `symbols.txt`
   (`0x0800abcd  fatfs_f_open`) and run `make disasm`. Unnamed symbols are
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
