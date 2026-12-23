#!/bin/sh
# stm32libs.sh - fetch and build the reference libraries used to name the
# library functions of the STM32 bootloader and firmware.
#
#   tools/stm32libs.sh [SDKDIR]        (default: .sdk/stm32 in the repo)
#
# Everything is pinned (commit hashes, archive digests), so the generated
# symbols-lib.txt files are reproducible. Prints nothing but errors; the
# result is
#   SDKDIR/gcc                 GNU Arm Embedded 10.3-2021.10 (newlib-nano, librdimon, libgcc)
#   SDKDIR/obj/spl/<opt>/*.o   STM32F4xx StdPeriph 1.8.0          (bootloader)
#   SDKDIR/obj/ll/<opt>/*.o    STM32CubeF4 LL drivers             (firmware)
#   SDKDIR/obj/ff013b/<opt>/*.o  FatFs R0.13b, firmware config    (firmware)
#   SDKDIR/obj/ff011a/<opt>/*.o  FatFs R0.11a, bootloader config  (bootloader)
# compiled with that GCC for -O1 -O2 -O3 -Os.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
SDK=${1:-$ROOT/.sdk/stm32}
mkdir -p "$SDK"
SDK=$(cd "$SDK" && pwd)
SRC=$SDK/src

GCC_VER=10.3-2021.10
GCC_URL=https://developer.arm.com/-/media/Files/downloads/gnu-rm/$GCC_VER
GCC_SHA256_MAC=fb613dacb25149f140f73fe9ff6c380bb43328e6bf813473986e9127e2bc283b

# ST's original StdPeriph zip (en.stm32f4_dsp_stdperiph_lib.zip, V1.8.0), mirrored on GitHub
SPL_REPO=https://github.com/kex2017/STM32F4xx_DSP_StdPeriph_Lib_V1.8.0.git
SPL_COMMIT=1b1772b6e4b55a01b176c44a2fc37afb5e98953a
SPL_SHA256=6c215f9847c2d7229ea6eeeb545ad27437fcc0d8c0d5a0e5d792c4aba08cbbb0

HAL_REPO=https://github.com/STMicroelectronics/stm32f4xx_hal_driver.git
HAL_COMMIT=fc6e7d820491b7bd42758024cdf07902caf4a9f8
DEV_REPO=https://github.com/STMicroelectronics/cmsis_device_f4.git
DEV_COMMIT=8c79dcf2f1d866d139a5d66240083ae6194b6dd1
CMSIS_REPO=https://github.com/ARM-software/CMSIS_5.git
CMSIS_COMMIT=55b19837f5703e418ca37894d5745b1dc05e4c91
# FatFs from elm-chan.org: R0.11a (bootloader), R0.13b (firmware)
FF011A_URL=https://elm-chan.org/fsw/ff/arc/ff11a.zip
FF011A_SHA256=505e60f416845754e2abd5d7eeabf6ee484e2e44539b53e23a570b318f16c7a5
FF013B_URL=https://elm-chan.org/fsw/ff/arc/ff13b.zip
FF013B_SHA256=43a577724e5595d73c643891cb2959919885b458149794a085a98254784f5a9b

OPTS="O1 O2 O3 Os"

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

# git_at DIR REPO COMMIT [sparse paths...]
git_at() {
    d=$1 repo=$2 commit=$3; shift 3
    [ -d "$d/.git" ] && [ "$(git -C "$d" rev-parse HEAD)" = "$commit" ] && return 0
    rm -rf "$d"
    git init -q "$d"
    git -C "$d" remote add origin "$repo"
    if [ $# -gt 0 ]; then
        git -C "$d" sparse-checkout set --no-cone "$@"
    fi
    git -C "$d" fetch -q --depth 1 --filter=blob:none origin "$commit"
    git -C "$d" checkout -q FETCH_HEAD
}

# --- toolchain ------------------------------------------------------------
if [ ! -x "$SDK/gcc/bin/arm-none-eabi-gcc" ]; then
    case "$(uname -s)-$(uname -m)" in
        Darwin-*)        tb=gcc-arm-none-eabi-$GCC_VER-mac.tar.bz2;           sum=$GCC_SHA256_MAC ;;
        Linux-x86_64)    tb=gcc-arm-none-eabi-$GCC_VER-x86_64-linux.tar.bz2;  sum= ;;
        Linux-aarch64)   tb=gcc-arm-none-eabi-$GCC_VER-aarch64-linux.tar.bz2; sum= ;;
        *) echo "stm32libs: no GNU Arm $GCC_VER build for $(uname -sm)" >&2; exit 1 ;;
    esac
    curl -fsSL -o "$SDK/$tb" "$GCC_URL/$tb"
    if [ -n "$sum" ] && [ "$(sha256 "$SDK/$tb")" != "$sum" ]; then
        echo "stm32libs: $tb: checksum mismatch" >&2; exit 1
    fi
    rm -rf "$SDK/gcc" "$SDK/gcc.tmp"
    mkdir -p "$SDK/gcc.tmp"
    tar -xjf "$SDK/$tb" -C "$SDK/gcc.tmp"
    mv "$SDK/gcc.tmp"/gcc-arm-none-eabi-* "$SDK/gcc"
    rm -rf "$SDK/gcc.tmp" "$SDK/$tb"
fi
CC=$SDK/gcc/bin/arm-none-eabi-gcc
CFLAGS="-mcpu=cortex-m4 -mthumb -mfloat-abi=soft"

# --- sources ----------------------------------------------------------------
mkdir -p "$SRC"
git_at "$SRC/spl-zip" "$SPL_REPO" "$SPL_COMMIT" /en.stm32f4_dsp_stdperiph_lib.zip
if [ ! -d "$SRC/spl" ]; then
    [ "$(sha256 "$SRC/spl-zip/en.stm32f4_dsp_stdperiph_lib.zip")" = "$SPL_SHA256" ] ||
        { echo "stm32libs: StdPeriph zip: checksum mismatch" >&2; exit 1; }
    rm -rf "$SRC/spl.tmp"; mkdir "$SRC/spl.tmp"
    (cd "$SRC/spl.tmp" && unzip -q "$SRC/spl-zip/en.stm32f4_dsp_stdperiph_lib.zip")
    mv "$SRC/spl.tmp"/STM32F4xx_DSP_StdPeriph_Lib_V1.8.0 "$SRC/spl"
    rm -rf "$SRC/spl.tmp"
fi
git_at "$SRC/hal" "$HAL_REPO" "$HAL_COMMIT"
git_at "$SRC/cmsis_device_f4" "$DEV_REPO" "$DEV_COMMIT"
git_at "$SRC/cmsis5" "$CMSIS_REPO" "$CMSIS_COMMIT" /CMSIS/Core/Include/
fetch_zip() {   # fetch_zip DIR URL SHA256
    [ -d "$SRC/$1" ] && return 0
    curl -fsSL -o "$SRC/$1.zip" "$2"
    [ "$(sha256 "$SRC/$1.zip")" = "$3" ] ||
        { echo "stm32libs: $2: checksum mismatch" >&2; exit 1; }
    rm -rf "$SRC/$1.tmp"; mkdir "$SRC/$1.tmp"
    (cd "$SRC/$1.tmp" && unzip -q "$SRC/$1.zip")
    mv "$SRC/$1.tmp" "$SRC/$1"
    rm -f "$SRC/$1.zip"
}
fetch_zip ff011a "$FF011A_URL" "$FF011A_SHA256"
fetch_zip ff013b "$FF013B_URL" "$FF013B_SHA256"

# --- objects ----------------------------------------------------------------
build() {   # build SET OPT SRC... -- CFLAGS...
    set_=$1 opt=$2; shift 2
    out=$SDK/obj/$set_/$opt
    mkdir -p "$out"
    files=
    while [ "$1" != "--" ]; do files="$files $1"; shift; done
    shift
    for c in $files; do
        o=$out/$(basename "$c" .c).o
        [ -f "$o" ] || $CC -c -"$opt" $CFLAGS "$@" -o "$o" "$c"
    done
}

SPL=$SRC/spl/Libraries
cp "$SRC/spl/Project/STM32F4xx_StdPeriph_Templates/stm32f4xx_conf.h" "$SPL/STM32F4xx_StdPeriph_Driver/inc/"
mkdir -p "$SDK/conf/hal"
cp "$SRC/hal/Inc/stm32f4xx_hal_conf_template.h" "$SDK/conf/hal/stm32f4xx_hal_conf.h"
# FatFs R0.11a as configured in the bootloader (deduced from the image:
# FATFS layout, f_findfirst/f_getlabel/f_gets present, f_gets drops '\r',
# no write path). ff.c includes "ff.h" with quotes, so it is copied next to
# the configuration.
mkdir -p "$SDK/conf/ff011a"
cp "$SRC"/ff011a/src/ff.c "$SRC"/ff011a/src/ff.h "$SRC"/ff011a/src/diskio.h \
   "$SRC"/ff011a/src/integer.h "$SDK/conf/ff011a/"
sed -e 's/^\(#define[[:space:]]*_FS_READONLY[[:space:]]*\)[0-9]/\11/' \
    -e 's/^\(#define[[:space:]]*_FS_MINIMIZE[[:space:]]*\)[0-9]/\11/' \
    -e 's/^\(#define[[:space:]]*_USE_STRFUNC[[:space:]]*\)[0-9]/\12/' \
    -e 's/^\(#define[[:space:]]*_USE_FIND[[:space:]]*\)[0-9]/\11/' \
    -e 's/^\(#define[[:space:]]*_USE_LABEL[[:space:]]*\)[0-9]/\11/' \
    -e 's/^\(#define[[:space:]]*_USE_LFN[[:space:]]*\)[0-9]/\10/' \
    -e 's/^\(#define[[:space:]]*_FS_RPATH[[:space:]]*\)[0-9]/\12/' \
    "$SRC/ff011a/src/ffconf.h" > "$SDK/conf/ff011a/ffconf.h"
# FatFs R0.13b as configured in the firmware (deduced from the image: code
# page 850 passed to ff_uni2oem, drive numbers 0..8, 10 lock slots, '\n' sent
# as "\r\n", f_forward, f_findfirst matching the short name too, f_chdir and
# f_getcwd, f_getlabel/f_setlabel, f_mkfs; long file names on the heap).
mkdir -p "$SDK/conf/ff013b"
cp "$SRC"/ff013b/source/ff.c "$SRC"/ff013b/source/ff.h "$SRC"/ff013b/source/diskio.h \
   "$SRC"/ff013b/source/integer.h "$SRC"/ff013b/source/ffunicode.c \
   "$SRC"/ff013b/source/ffsystem.c "$SDK/conf/ff013b/"
sed -e 's/^\(#define[[:space:]]*FF_USE_LFN[[:space:]]*\)[0-9]*/\13/' \
    -e 's/^\(#define[[:space:]]*FF_CODE_PAGE[[:space:]]*\)[0-9]*/\1850/' \
    -e 's/^\(#define[[:space:]]*FF_VOLUMES[[:space:]]*\)[0-9]*/\19/' \
    -e 's/^\(#define[[:space:]]*FF_FS_LOCK[[:space:]]*\)[0-9]*/\110/' \
    -e 's/^\(#define[[:space:]]*FF_FS_RPATH[[:space:]]*\)[0-9]*/\12/' \
    -e 's/^\(#define[[:space:]]*FF_USE_STRFUNC[[:space:]]*\)[0-9]*/\12/' \
    -e 's/^\(#define[[:space:]]*FF_USE_FIND[[:space:]]*\)[0-9]*/\12/' \
    -e 's/^\(#define[[:space:]]*FF_USE_MKFS[[:space:]]*\)[0-9]*/\11/' \
    -e 's/^\(#define[[:space:]]*FF_USE_LABEL[[:space:]]*\)[0-9]*/\11/' \
    -e 's/^\(#define[[:space:]]*FF_USE_FORWARD[[:space:]]*\)[0-9]*/\11/' \
    "$SRC/ff013b/source/ffconf.h" > "$SDK/conf/ff013b/ffconf.h"

for opt in $OPTS; do
    # stm32f4xx_fmc.c is for the F42x/F43x/F446/F469 parts only
    build spl "$opt" $(ls "$SPL"/STM32F4xx_StdPeriph_Driver/src/*.c | grep -v '/stm32f4xx_fmc\.c$') -- \
        -DSTM32F40_41xxx -DUSE_STDPERIPH_DRIVER -DHSE_VALUE=8000000 \
        -I"$SPL/STM32F4xx_StdPeriph_Driver/inc" -I"$SPL/CMSIS/Include" \
        -I"$SPL/CMSIS/Device/ST/STM32F4xx/Include"
    build ll "$opt" "$SRC"/hal/Src/stm32f4xx_ll_*.c -- \
        -DSTM32F407xx -DUSE_FULL_LL_DRIVER -DUSE_HAL_DRIVER -DHSE_VALUE=8000000 \
        -I"$SDK/conf/hal" -I"$SRC/hal/Inc" -I"$SRC/cmsis_device_f4/Include" \
        -I"$SRC/cmsis5/CMSIS/Core/Include"
    build ff013b "$opt" "$SDK/conf/ff013b/ff.c" "$SDK/conf/ff013b/ffunicode.c" \
        "$SDK/conf/ff013b/ffsystem.c" -- -w -I"$SDK/conf/ff013b"
    build ff011a "$opt" "$SDK/conf/ff011a/ff.c" -- -w -I"$SDK/conf/ff011a"
done
