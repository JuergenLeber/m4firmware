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
make symbols    # regenerate the generated name lists (downloads into .sdk/)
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

* **Bootloader**: GCC/newlib-nano with semihosting stubs (librdimon), the
  STM32F4 Standard Peripheral Library 1.8.0 (misc, CRC, DMA, FLASH, GPIO,
  RCC, SDIO, USART), Tilen Majerle's SDIO SD card driver, and FatFs
  R0.11a from elm-chan.org (see below). It reads `/M4FIRM.BIN` from the SD card,
  checks it and programs it.
* **STM32 firmware**: GCC/newlib-nano, the STM32CubeF4 LL drivers (DMA,
  EXTI, GPIO, RCC, RTC, SDMMC, SPI, TIM), the StdPeriph FLASH and NVIC
  functions, ST's FatFs R0.12c (long file names on the heap), and the same
  Majerle SD card driver as the bootloader, ported to the LL API (see
  below). Two Z80 binaries are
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

## STM32 library names

`stm32-*/symbols-lib.txt` names the library code of the two STM32 images:
about 185 functions in the bootloader and 240 in the firmware. Each line
says where the name comes from. `symbols.txt` (hand-written) takes
precedence over `symbols-lib.txt`. `make lib-symbols` in a subproject (or
`make symbols`) regenerates the file. It first runs `tools/stm32libs.sh`,
which downloads GNU Arm Embedded 10.3-2021.10, StdPeriph 1.8.0, the
STM32CubeF4 HAL/LL drivers, ST's FatFs R0.12c and elm-chan's FatFs R0.11a,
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

Treat the `fatfs:` names with the most care. The FatFs configuration
differs from ST's template (three optional functions sit between
`f_rename` and `f_mkfs`), so the per-function similarity is only 0.5–0.8.
The order, the callees (`f_open` → `find_volume`, `ff_memalloc`,
`follow_path`, …) and the strings confirm the overall assignment. Two
pairs whose callees contradicted it (`check_fs`, `f_closedir`) were
dropped. `f_mkfs`, `ff_memalloc`/`ff_memfree` and `malloc`/`free` are
named by hand in `stm32-firmware/symbols.txt`. In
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

The disk layer is not ST's `ff_gen_drv`. It is a small dispatcher over a
driver table in RAM (20-byte entries: init, status, ioctl, write, read),
and `get_fattime` returns a constant 2013-07-28. The firmware has the same
dispatcher (table at `0x20006854`) under its FatFs R0.12c.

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
* The `disk_*` entries are reached through his driver table, not through
  Majerle's `diskio.c`.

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
