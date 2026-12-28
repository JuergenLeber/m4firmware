# M4 board main firmware (STM32F407) - rebuilt from disassembly
PREFIX  ?= arm-none-eabi-
PYTHON  ?= python3
TOP     := ..
ORIG    := $(TOP)/m4hardware/M4FIRM.BIN
VERSION ?= $(shell cat $(TOP)/VERSION)
# the version digits for the code (--defsym VMAJ/VMIN/VPAT); a stamp per
# version, so a different VERSION= rebuilds the objects
VPARTS  := $(subst ., ,$(VERSION))
VDEFS   := --defsym VMAJ=$(word 1,$(VPARTS)) --defsym VMIN=$(word 2,$(VPARTS)) --defsym VPAT=$(word 3,$(VPARTS))
VSTAMP  := build/version-$(VERSION)
BUILD   := build
ASFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -I src $(VDEFS)

all: $(BUILD)/M4FIRM.BIN

$(BUILD)/%.o: src/%.s $(wildcard src/*.bin) $(VSTAMP) | $(BUILD)
	$(PREFIX)as $(ASFLAGS) -o $@ $<

$(BUILD)/m4firm.elf: $(BUILD)/m4firm.o link.ld
	$(PREFIX)ld -T link.ld -Map $(BUILD)/m4firm.map -o $@ $(BUILD)/m4firm.o

$(BUILD)/m4firm.bin: $(BUILD)/m4firm.elf
	$(PREFIX)objcopy -O binary $< $@

# 0x200 byte header with version, size and CRC (see tools/m4img.py)
$(BUILD)/M4FIRM.BIN: $(BUILD)/m4firm.bin
	$(PYTHON) $(TOP)/tools/m4img.py pack --version $(VERSION) $< $@

$(BUILD):
	mkdir -p $@

$(VSTAMP): | $(BUILD)
	rm -f $(BUILD)/version-*
	touch $@

verify: $(BUILD)/M4FIRM.BIN
	cmp $< $(ORIG) && echo "M4FIRM.BIN: identical to original"

disasm:
	$(TOP)/.venv/bin/python $(TOP)/tools/armdis.py --image $(ORIG) --skip 0x200 --base 0x08008200 \
		--symbols symbols.txt --symbols symbols-lib.txt --out src/m4firm.s

# regenerate symbols-lib.txt: newlib/libgcc by exact match, names shared with
# the bootloader by masked match, Cube LL drivers, StdPeriph 1.8.0 and FatFs
# R0.13b by similarity + link order (see tools/stm32libs.sh, docs/internals.md)
SDK    := $(TOP)/.sdk/stm32
GCCLIB := $(SDK)/gcc/arm-none-eabi/lib/thumb/v7e-m/nofp
LIBGCC := $(SDK)/gcc/lib/gcc/arm-none-eabi/10.3.1/thumb/v7e-m/nofp/libgcc.a
PY     := $(TOP)/.venv/bin/python
IMG    := --image $(ORIG) --skip 0x200 --base 0x08008200
lib-symbols: | $(BUILD)
	$(TOP)/tools/stm32libs.sh $(SDK)
	$(PY) $(TOP)/tools/armmatch.py $(IMG) \
		--lib $(GCCLIB)/libc_nano.a --lib $(GCCLIB)/librdimon_nano.a --lib $(LIBGCC) -o $(BUILD)/newlib.syms
	$(PY) $(TOP)/tools/armxfer.py --src $(TOP)/m4hardware/m4board_bootloader.bin --src-base 0x08000000 \
		--src-symbols ../stm32-bootloader/symbols.txt --src-symbols ../stm32-bootloader/symbols-lib.txt \
		--dst $(ORIG) --dst-skip 0x200 --dst-base 0x08008200 -o $(BUILD)/bootloader.syms
	$(PY) $(TOP)/tools/armfuzzy.py $(IMG) \
		$(foreach o,O1 O2 O3 Os,--set '$(o):$(SDK)/obj/ll/$(o)/*.o' --set '$(o):$(SDK)/obj/spl/$(o)/*.o') \
		-o $(BUILD)/drivers.syms
	$(PY) $(TOP)/tools/armfuzzy.py $(IMG) --thresh 0.4 --min-sim 0.45 \
		$(foreach o,O1 O2 O3 Os,--set '$(o):$(SDK)/obj/ff013b/$(o)/*.o') -o $(BUILD)/fatfs.syms
	$(PY) $(TOP)/tools/symmerge.py -o symbols-lib.txt $(BUILD)/newlib.syms $(BUILD)/bootloader.syms \
		$(BUILD)/drivers.syms $(BUILD)/fatfs.syms

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm lib-symbols clean
