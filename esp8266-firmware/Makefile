# M4 board ESP8266 firmware - rebuilt from disassembly
XTENSA  ?= $(HOME)/.platformio/packages/toolchain-xtensa/bin/xtensa-lx106-elf-
PYTHON  ?= python3
TOP     := ..
ORIG    := $(TOP)/m4hardware/ESPFIRM.BIN
VERSION ?= 2.0.8
BUILD   := build
# --no-transform: assemble exactly what is written (no relaxation, no
# instruction widening/narrowing, no automatic literal handling)
ASFLAGS := --no-transform -I $(BUILD) -I src

SRCS    := dram0_0 dram0_1 iram0_2 iram0_3 irom0
OBJS    := $(SRCS:%=$(BUILD)/%.o)
WWW     := $(shell cat www/files.txt | grep -v '^\#' | sed 's|^|www/|')

all: $(BUILD)/ESPFIRM.BIN

# web pages -> built-in web file system blob (included by src/irom0.s)
$(BUILD)/webfs.bin: www/files.txt $(WWW) | $(BUILD)
	$(PYTHON) $(TOP)/tools/webfs.py pack www $@

$(BUILD)/irom0.o: $(BUILD)/webfs.bin

$(BUILD)/%.o: src/%.s | $(BUILD)
	$(XTENSA)as $(ASFLAGS) -o $@ $<

$(BUILD)/espfirm.elf: $(OBJS) link.ld
	$(XTENSA)ld -T link.ld -Map $(BUILD)/espfirm.map -o $@ $(OBJS)

# ESP image (flash 0x0) + irom0 (flash 0x10000)
$(BUILD)/espfirm.bin: $(BUILD)/espfirm.elf
	$(PYTHON) $(TOP)/tools/espimg.py --elf $< \
		--segments .dram0.seg0,.dram0.seg1,.iram0.seg2,.iram0.seg3 --irom .irom0.text \
		--flash-mode 0 --flash-size-freq 0x40 -o $@

# M4 container header (version, size, CRC) - flashed to the ESP by the STM32
$(BUILD)/ESPFIRM.BIN: $(BUILD)/espfirm.bin
	$(PYTHON) $(TOP)/tools/m4img.py pack --version $(VERSION) $< $@

$(BUILD):
	mkdir -p $@

verify: $(BUILD)/ESPFIRM.BIN
	cmp $< $(ORIG) && echo "ESPFIRM.BIN: identical to original"

# regenerate src/ and www/ from the original binary (overwrites hand edits!)
disasm:
	$(TOP)/.venv/bin/python $(TOP)/tools/espdis.py --image $(ORIG) --skip 0x200 \
		--symbols symbols.txt --outdir src
	$(PYTHON) $(TOP)/tools/webfs.py unpack src/webfs.bin www && rm src/webfs.bin

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm clean
