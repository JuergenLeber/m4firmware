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
		--symbols symbols.txt --out src/bootloader.s

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm clean
