# M4 board bootloader (STM32F407) - rebuilt from disassembly
PREFIX  ?= arm-none-eabi-
TOP     := ..
ORIG    := $(TOP)/m4hardware/m4board_bootloader.bin
BUILD   := build
ASFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -I src

all: $(BUILD)/m4board_bootloader.bin

$(BUILD)/%.o: src/%.s | $(BUILD)
	$(PREFIX)as $(ASFLAGS) -o $@ $<

$(BUILD)/bootloader.elf: $(BUILD)/bootloader.o link.ld
	$(PREFIX)ld -T link.ld -Map $(BUILD)/bootloader.map -o $@ $(BUILD)/bootloader.o

$(BUILD)/m4board_bootloader.bin: $(BUILD)/bootloader.elf
	$(PREFIX)objcopy -O binary $< $@

$(BUILD):
	mkdir -p $@

# byte-for-byte comparison with Duke's release
verify: $(BUILD)/m4board_bootloader.bin
	cmp $< $(ORIG) && echo "bootloader: identical to original"

# regenerate src/ from the original binary (overwrites hand edits!)
disasm:
	$(TOP)/.venv/bin/python $(TOP)/tools/armdis.py --image $(ORIG) --base 0x08000000 \
		--symbols symbols.txt --symbols symbols-lib.txt --out src/bootloader.s

# regenerate symbols-lib.txt: newlib/libgcc by exact match, StdPeriph 1.8.0
# and FatFs R0.11a by similarity + link order (see tools/stm32libs.sh, docs/internals.md)
SDK    := $(TOP)/.sdk/stm32
GCCLIB := $(SDK)/gcc/arm-none-eabi/lib/thumb/v7e-m/nofp
LIBGCC := $(SDK)/gcc/lib/gcc/arm-none-eabi/10.3.1/thumb/v7e-m/nofp/libgcc.a
PY     := $(TOP)/.venv/bin/python
lib-symbols: | $(BUILD)
	$(TOP)/tools/stm32libs.sh $(SDK)
	$(PY) $(TOP)/tools/armmatch.py --image $(ORIG) --base 0x08000000 \
		--lib $(GCCLIB)/libc_nano.a --lib $(GCCLIB)/librdimon_nano.a --lib $(LIBGCC) -o $(BUILD)/newlib.syms
	$(PY) $(TOP)/tools/armfuzzy.py --image $(ORIG) --base 0x08000000 \
		$(foreach o,O1 O2 O3 Os,--set '$(o):$(SDK)/obj/spl/$(o)/*.o') -o $(BUILD)/stdperiph.syms
	$(PY) $(TOP)/tools/armfuzzy.py --image $(ORIG) --base 0x08000000 --thresh 0.4 --min-sim 0.45 \
		$(foreach o,O1 O2 O3 Os,--set '$(o):$(SDK)/obj/ff011a/$(o)/*.o') -o $(BUILD)/fatfs.syms
	$(PY) $(TOP)/tools/symmerge.py -o symbols-lib.txt $(BUILD)/newlib.syms $(BUILD)/stdperiph.syms \
		$(BUILD)/fatfs.syms

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm lib-symbols clean
