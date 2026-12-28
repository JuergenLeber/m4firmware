# M4 board ESP8266 firmware - rebuilt from disassembly
XTENSA  ?= $(HOME)/.platformio/packages/toolchain-xtensa/bin/xtensa-lx106-elf-
PYTHON  ?= python3
TOP     := ..
ORIG    := $(TOP)/m4hardware/ESPFIRM.BIN
VERSION ?= $(shell cat $(TOP)/VERSION)
# the version digits for the code (--defsym VMAJ/VMIN/VPAT); a stamp per
# version, so a different VERSION= rebuilds the objects
VPARTS  := $(subst ., ,$(VERSION))
VDEFS   := --defsym VMAJ=$(word 1,$(VPARTS)) --defsym VMIN=$(word 2,$(VPARTS)) --defsym VPAT=$(word 3,$(VPARTS))
VSTAMP  := build/version-$(VERSION)
BUILD   := build
# --no-transform: assemble exactly what is written (no relaxation, no
# instruction widening/narrowing, no automatic literal handling)
ASFLAGS := --no-transform -I $(BUILD) -I src $(VDEFS)

SRCS    := dram0_0 dram0_1 iram0_2 iram0_3 irom0 patches
OBJS    := $(SRCS:%=$(BUILD)/%.o)
WWW     := $(shell cat www/files.txt | grep -v '^\#' | sed 's|^|www/|')

all: $(BUILD)/ESPFIRM.BIN

# web pages -> built-in web file system blob (included by src/irom0.s)
$(BUILD)/webfs.bin: www/files.txt $(WWW) | $(BUILD)
	$(PYTHON) $(TOP)/tools/webfs.py pack www $@

$(BUILD)/irom0.o: $(BUILD)/webfs.bin

$(BUILD)/%.o: src/%.s $(VSTAMP) | $(BUILD)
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

$(VSTAMP): | $(BUILD)
	rm -f $(BUILD)/version-*
	touch $@

verify: $(BUILD)/ESPFIRM.BIN
	cmp $< $(ORIG) && echo "ESPFIRM.BIN: identical to original"

# regenerate src/ and www/ from the original binary (overwrites hand edits!)
# symbols.txt (hand-written) takes precedence over symbols-sdk.txt (generated)
disasm:
	$(TOP)/.venv/bin/python $(TOP)/tools/espdis.py --image $(ORIG) --skip 0x200 \
		--symbols symbols.txt --symbols symbols-sdk.txt --outdir src
	$(PYTHON) $(TOP)/tools/webfs.py unpack src/webfs.bin www && rm src/webfs.bin

# names of SDK functions/data, found by matching the SDK libraries the firmware
# was linked with: ESP8266_NONOS_SDK release/v2.2.x commit 86acbd8 = "2.2.1(cfd48f3)"
SDK_REPO   := https://github.com/espressif/ESP8266_NONOS_SDK.git
SDK_COMMIT := 86acbd8c5ead615b2729013ca4efb8e3fa0828b1
SDK_DIR    := $(TOP)/.sdk/nonos-221-cfd48f3
SDK_LIBS   := main pp phy net80211 wpa wpa2 wps crypto lwip c gcc driver json upgrade ssl smartconfig airkiss espnow pwm mbedtls

$(SDK_DIR)/lib/libmain.a:
	rm -rf $(SDK_DIR) && mkdir -p $(SDK_DIR)
	git -C $(SDK_DIR) init -q && git -C $(SDK_DIR) remote add origin $(SDK_REPO)
	git -C $(SDK_DIR) fetch -q --filter=blob:none origin release/v2.2.x
	git -C $(SDK_DIR) checkout -q $(SDK_COMMIT) -- lib

sdk-symbols: $(SDK_DIR)/lib/libmain.a
	$(PYTHON) $(TOP)/tools/sdkmatch.py --image $(ORIG) --skip 0x200 \
		$(foreach l,$(SDK_LIBS),--lib $(SDK_DIR)/lib/lib$(l).a) -o symbols-sdk.txt

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm sdk-symbols clean
