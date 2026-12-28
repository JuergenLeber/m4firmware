# Development

How the sources were made from the original binaries, how they are built
into the board's files, and what to know when changing them. For how the
firmware itself works, see [internals.md](internals.md).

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

## Hand patches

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

**Version and update URL.** The version is in the file `VERSION` at the top
of the repository, so the patched builds can be told apart from Duke's
2.0.8. The Makefiles read it (`make VERSION=…` overrides it), write it into
the container header and pass its digits to the assembler as `VMAJ`,
`VMIN` and `VPAT` (`--defsym`). The code uses those symbols where 2.0.8 had
the digits built in:

| firmware | where | 2.0.8 | now |
|---|---|---|---|
| STM32 | `cmd_version` (`C_VERSION`, "M4 v%d.%d.%d"): `movs` at `0x0800a178`, `0x0800a180`, `0x0800a182` | 8, 0, 2 | `VPAT`, `VMIN`, `VMAJ` |
| STM32 | start-up line in `report.txt` ("M4 Firmware version %d.%d.%d%s"): `movs` at `0x080086d8`, `0x080086dc`; the minor came from `r6` (0 there), so `mov r3, r6` at `0x080086de` became `movs r3, #VMIN` | 8, 2, `r6` | `VPAT`, `VMAJ`, `VMIN` |
| STM32 | `cmd_upgrade`'s comparison word at `0x0800a218` | `0x00020008` | `VMAJ<<16 \| VMIN<<8 \| VPAT` |
| STM32 | "Downloaded M4 firmware v%d.%d.%d (%d.%d.%d)": `movs` at `0x0800b93a` (major); minor and patch came from `strd r7, sb` at `0x0800b936` (0 and 8 there), now `bl version_current_args`, which stores them | 2; `r7`, `sb` | `VMAJ`; `VMIN`, `VPAT` |
| STM32 | the M4 ROM's start-up banner " M4 Board v2.0.8" (Z80 ROM offset 0x275), shown on the CPC at boot: the `.incbin` of `z80_m4rom.bin` is split around the 5 characters at 0x27f, so each number has one digit (the build stops otherwise). A `/M4ROM.BIN` on the SD card replaces the whole built-in ROM at start (`m4rom_load_file`), banner included | `2.0.8` | the digits |
| ESP | `stm_send_version` (`EVER` reply, shown by `C_VERSION`): `movi.n` at `0x40220cc8`, `0x40220cd0`, `0x40220cd8`. Byte 3 reused the minor's register (0), so the `memw` at `0x40220ce0` became `movi a2, 0` | `08 00 02 00` | `VPAT VMIN VMAJ 00` |
| ESP | the web interface's `ver` tag: `movi` at `0x4023b13a`, `0x4023b13d`, `0x4023b140` | 8, 0, 2 | `VPAT`, `VMIN`, `VMAJ` |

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
with status 200 and no redirect to HTTPS. GitHub Releases can't do that:
GitHub answers plain HTTP with a redirect to HTTPS, and the ESP has no TLS
and doesn't follow redirects. So each release's files are also copied to
`leber.dev/cpc/`.

`make dist` (top level) builds both firmwares with that version and writes
the three files to `dist/cpc/`. `tools/versionbin.py` writes `version.bin`.
For 3.0.0 that is `00 00 03 00 00 00 03 00`.

| commit | file | change | bytes that differ from the original |
|---|---|---|---|
| `fix(esp): …SETN…` | `src/iram0_3.s` | `req_setnetwork`: arg is a byte offset (see [ESP request handlers](internals.md#esp-request-handlers)) | 7 code bytes, the ESP image checksum, the M4 header CRC |
| `fix(esp): …Rom number…` | `www/roms.shtml` | "Rom number" uses the tag and field `m4` instead of `m4rm`, padded with 4 spaces to keep the file's length (see [ESP web interface](internals.md#esp-web-interface)) | 29 bytes of the page, its CRC32 in the web file system table, the M4 header CRC |
| `fix(esp): …oversized ROM upload…` | `src/irom0.s`, `src/patches.s`, `Makefile` | an oversized ROM upload leaves ROM mode, so its slot is not marked (see [ESP uploads](internals.md#esp-uploads)) | 6 code bytes at `0x4023bfe2`, 12 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …cartridge slot…` | `src/irom0.s` | the cartridge test compares the slot with 48 instead of 38 (see [ESP uploads](internals.md#esp-uploads)) | 2 code bytes at `0x4023bfa6`, the M4 header CRC |
| `fix(esp): …busy-wait…` | `src/irom0.s`, `src/patches.s` | `tcp_recv` gets `sock_recv_nowait`, which hands back what the STM32 can't take instead of waiting (see [ESP request handlers](internals.md#esp-request-handlers)) | 3 bytes of the literal at `0x4023c7cc`, 264 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …summer time…` | `src/irom0.s`, `src/patches.s` | `tm_eu_dst` switches at 01:00 UTC in every time zone (see [ESP web interface](internals.md#esp-web-interface), time) | 2 instructions at `0x4023d32b` and `0x4023d360`, 28 bytes appended to irom0, the M4 header size and CRC |
| `fix(esp): …reply timeout…` | `src/irom0.s`, `src/patches.s` | `stm_send_sum_patched`: 2 s time-based reply timeout instead of 600,000 polls, debug output on resends and slow replies (see [ESP uploads](internals.md#esp-uploads)) | the literal at `0x40220e74`, 1040 bytes appended to irom0, the M4 header size and CRC |
| `fix: …reply before writing…` | `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/patches.s` | the STM32 replies to `WRTE` before it calls `f_write` and answers 0x01 while it writes; before each `WRTE` frame the ESP waits until that ends (see [ESP uploads](internals.md#esp-uploads)). **Update both firmwares together** | STM32: the `bl esp_msg_wrte` at `0x0800d59a` (now `b.w esp_msg_wrte_early`), 176 bytes appended, the header; ESP: the literal at `0x40220e74`, 272 more bytes in `stm_send_sum_patched`, the header |
| `fix(esp): …only before WRTE…` | `esp8266-firmware/src/patches.s` | the busy wait runs only before `WRTE` frames, not before `NDAT`, `HDAT` and `NPEK` (see [ESP uploads](internals.md#esp-uploads)) | 2 instructions in `stm_send_sum_patched`, a literal, the header |
| `fix(stm32): …bus request…` | `stm32-firmware/src/m4firm.s` | `bus_read_end`: when the ESP asks, /BUSRQ goes low during the memory read, not after it, so the Z80 doesn't run one unserved machine cycle (see [Firmware bus loop](internals.md#firmware-bus-loop)) | 14 bytes at `0x0800e9da` (`b.w bus_read_end`, 5 `nop`), a label at `0x0800e6fe`, 40 bytes appended, the header |
| `fix(stm32): …short CPC reset…` | `stm32-firmware/src/m4firm.s` | the bus loop resets its ROM state on /RESET low alone, not only when BRST is low too (see [Firmware bus loop](internals.md#firmware-bus-loop)) | 2 immediates at `0x0800e7c6` and `0x0800e7ce`, the header CRC |
| `perf(stm32): …poll the bus…` | `stm32-firmware/src/m4firm.s` | `bus_wait`: the bus loop polls GPIOB instead of sleeping in `wfe` (see [Firmware bus loop](internals.md#firmware-bus-loop)) | 4 bytes at `0x0800e7b0` (`b.w bus_wait`), a label at `0x0800e7b4`, 52 bytes appended, the header |
| `fix(stm32): …until /BUSAK…` | `stm32-firmware/src/m4firm.s` | `bus_release`: when giving the bus back, /MREQ, /IORQ, /RD and /WR stay driven high until /BUSAK goes high (see [Firmware bus loop](internals.md#firmware-bus-loop)) | 4 bytes each at `0x0800e77a` and `0x0800e904` (`b.w bus_release`), the label `bus_wait_next` in `bus_wait`, 52 bytes appended, the header |
| `fix(stm32): …address bus steady…` | `stm32-firmware/src/m4firm.s` | both holds drive A0–A15 with the Z80's last address instead of `0xFFFF`, output value before output mode (see [Firmware bus loop](internals.md#firmware-bus-loop)) | 4 bytes each at `0x0800e702`, `0x0800e712`, `0x0800e876`, `0x0800e88a`; `0x0800e880`/`0x0800e884` use `r3`; the two stores at `0x0800e732`/`0x0800e736` and `0x0800e8aa`/`0x0800e8ae` swapped; the header |
| `fix(stm32): …address bus until /BUSAK…` | `stm32-firmware/src/m4firm.s` | `bus_release` keeps A0–A15 driven until /BUSAK goes high, then releases them before the control lines (see [Firmware bus loop](internals.md#firmware-bus-loop)) | `bus_release` rewritten (56 bytes), the header |
| `fix(stm32): …close the sockets when the CPC restarts…` | `stm32-firmware/src/m4firm.s` | `C_CONFIG` from the M4 ROM's init (size 22, offset 0) first closes every socket the ESP has reported on, with time limits, and clears the socket state (see [Firmware socket buffer](internals.md#firmware-socket-buffer)) | the `C_CONFIG` entry of `m4_command`'s `tbh` table, `cmd_config_restart` and `esp_send_bounded` appended (about 420 bytes), the header |
| `fix(stm32): …C_NETRECV…` | `stm32-firmware/src/m4firm.s` | `C_NETRECV` runs with interrupts off, so `NDAT` can't change the socket buffer during it (see [Firmware socket buffer](internals.md#firmware-socket-buffer)) | the `C_NETRECV` entry of `m4_command`'s `tbh` table, 8 bytes appended (`cmd_netrecv_locked`), the M4FIRM header size and CRC |
| `feat: …3.0.0…` | `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/irom0.s`, both `Makefile`s | version 3.0.0 and the update URLs on leber.dev (see "Version and update URL" above) | STM32: 6 instructions, 5 literal words, 88 bytes appended, the header; ESP: 4 instructions, the header |
| `build: …VERSION…` | `VERSION`, both firmware `Makefile`s, `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/irom0.s` | all version places use `VMAJ`/`VMIN`/`VPAT` from `VERSION` (see "Version and update URL" above) | built as 3.0.0: STM32 `0x080086de` (`movs r3, #0`), the `bl` at `0x0800b936`, 8 bytes appended, the header; ESP: the `movi` at `0x40220ce0`, the header |
| `feat: …M4 folder…` | `stm32-firmware/src/m4firm.s`, `web/src/` | every change of the M4 folder is written to `/m4/cwd.txt`, which the Overview shows (see [Firmware CPC commands](internals.md#firmware-cpc-commands)) | 7 `bl`s (`m4_chdir_noted`, `m4_fs_reset_noted`), `cwd_note` appended, the header |
| `feat(stm32): …folder over a restart…` | `stm32-firmware/src/m4firm.s` | start-up returns to the folder in `/m4/cwd.txt`, or `/` if it is gone (see [Firmware CPC commands](internals.md#firmware-cpc-commands)) | the `bl` at `0x0801be3a` (`m4_fs_restore`), the function appended, the header |
| `fix(esp): …CLSE…` | `esp8266-firmware/src/irom0.s`, `esp8266-firmware/src/patches.s` | `stm_file_close` waits until the STM32 has finished writing before it sends `CLSE` (`stm_send_wait_idle`), so a 3.0.0 STM32 no longer writes the last chunk twice (see [ESP uploads](internals.md#esp-uploads)) | the `call0` and a `nop` at `0x40220f43`, `stm_send_wait_idle` appended, the header |
| `fix(stm32): …absolute…` | `stm32-firmware/src/m4firm.s` | `m4_chdir_noted` runs a path starting with `/` from `/`, puts the old folder back if it fails, and gives `m4_chdir` its own status byte; paths of up to 4 characters skip the `.CPR` test (see [Firmware CPC commands](internals.md#firmware-cpc-commands)) | the wrapper rewritten, the wide branches at `0x08008b7e` and `0x08008c88`, the header |
| `feat(web): …cartridge…` | `web/src/`, `esp8266-firmware/www/index.shtml` | Start on a `.cpr` in Files writes `/m4/cart.bas` (`\|CD`, `\|CTRUP`, `\|CTR`) and runs it (see [ESP web interface](internals.md#esp-web-interface)) | not a hand patch: the web page |
| `fix(stm32): …cartridge flag…` | `stm32-firmware/src/m4firm.s` | the CCTR flag at `0x10000414` is cleared when the bus loop enters cartridge mode, so it no longer survives an M4 reset (see [Firmware bus loop](internals.md#firmware-bus-loop)) | `b.w ctr_enter` at `0x0800e758`, `ctr_enter` appended, the header |
| `fix(stm32): …upload over the disc image…` | `stm32-firmware/src/m4firm.s` | an upload refused with `FR_LOCKED` inside an image leaves the image and opens again; `WRTE` skips handles that aren't open; `CLSE` answers 0xFF for them (see [ESP uploads](internals.md#esp-uploads)) | `f_open_unlocked`, `clse_check` appended, the handle check in `esp_msg_wrte_early`, the header |
| `fix(stm32): …READ and SEEK…` | `stm32-firmware/src/m4firm.s` | `READ` and `SEEK` only call FatFs for an open slot of the FIL table, else return `FR_INVALID_OBJECT` | `f_read_checked`, `f_lseek_checked` appended, the header |
| `fix(stm32): …list the disc image…` | `stm32-firmware/src/m4firm.s` | a listing refused with `FR_LOCKED` inside an image closes the M4's image FIL and reopens it after the listing (see [ESP web interface](internals.md#esp-web-interface)) | `f_open_listing`, `f_close_listing`, `image_reopen` appended, the header |
| `feat: …leave cartridge mode on a Run…` | `stm32-firmware/src/m4firm.s`, `web/src/`, `esp8266-firmware/www/index.shtml` | a Run (`RRUN`) in cartridge mode marks `[0x10000418]` = 2; its CPC reset (`CRES`) rebuilds the ROM table (`romconfig_load`, `roms_update`, `m4rom_on`) and the cartridge loop returns to the normal one; the web no longer resets the M4 before Run and Start (see [Firmware bus loop](internals.md#firmware-bus-loop)) | `bl rrun_note` at `0x0800c93e`, `b.w cres_leave_ctr` at `0x0800d856`, `b.w ctr_enter` at `0x0800e8c2`, `b.w ctr_reset` at `0x0800eaa0`, those appended, the header |
| `fix(stm32): …cartridge loop's hold…` | `stm32-firmware/src/m4firm.s` | the cartridge loop's hold waits for /BUSAK, drives /IORQ, /RD, /WR, /MREQ high and A0-A15 with the Z80's last address, and keeps them until /BUSAK goes high, like the normal loop (see [Firmware bus loop](internals.md#firmware-bus-loop)) | `b.w ctr_hold` at `0x0800ea6e`, `b.w ctr_release` at `0x0800ea92`, both appended, the header |
| `feat(esp): …web login…` | `esp8266-firmware/src/irom0.s`, `esp8266-firmware/src/iram0_3.s`, `esp8266-firmware/src/patches.s`, `web/src/`, `esp8266-firmware/www/index.shtml` | HTTP Basic auth while `/m4/webauth.txt` exists; Settings writes the file with a salted HMAC-SHA1 (see [ESP web login](internals.md#esp-web-login)) | the `call0 auth_gate` at `0x4023acb2`, the literal at `0x40106f2c` (`httpd_init_hook`), 3 instructions in `upload_close_checked`, `auth_gate` and its helpers appended, the header |
| `fix(stm32): …chunk twice…` | `stm32-firmware/src/m4firm.s` | `esp_msg_wrte_early` clears the `WRTE` frame's tag after the write, so a frame dropped during the write can't make the handler write the chunk again (see [ESP uploads](internals.md#esp-uploads)) | 8 bytes more in `esp_msg_wrte_early`, a literal, the header |
| `fix: …upload write errors…` | `stm32-firmware/src/m4firm.s`, `esp8266-firmware/src/irom0.s`, `esp8266-firmware/src/patches.s`, `esp8266-firmware/www/uploaderr.html`, `web/src/api.ts` | a failed or short SD write during an upload is kept in the file's `err` and reported at `CLSE`; the ESP then answers with `/uploaderr.html` and doesn't mark a ROM slot (see [ESP uploads](internals.md#esp-uploads)). **Update both firmwares together** | STM32: 20 bytes more in `esp_msg_wrte_early`, the `bl` at `0x0800c63c`, `f_close_upload` appended; ESP: the `call0` at `0x4023c145`, `upload_close_checked` appended, one more web page |
| `feat(esp): …web interface…` | `esp8266-firmware/src/irom0.s`, `esp8266-firmware/link.ld`, `esp8266-firmware/www/`, `web/` | new start page `index.shtml` built from `web/`, Duke's start page kept as `classic.shtml`, web file system moved behind the code (see [ESP web interface](internals.md#esp-web-interface), new web interface) | not a hand patch: the web file system is rebuilt and placed after irom0's code, the pointer at `0x402215e4`, the M4 header size and CRC |

New code goes into `src/patches.s`, in section `.irom0.text.patch`, which
`link.ld` places after the original irom0 code, so nothing else moves.
`make disasm` doesn't touch that file. It only drops the call to it in
`src/irom0.s`, which the commit re-applies.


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
