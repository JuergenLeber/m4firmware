# M4 board main firmware (STM32F407) - rebuilt from disassembly
PREFIX  ?= arm-none-eabi-
PYTHON  ?= python3
TOP     := ..
ORIG    := $(TOP)/m4hardware/M4FIRM.BIN
VERSION ?= 2.0.8
BUILD   := build
ASFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -I src

all: $(BUILD)/M4FIRM.BIN

$(BUILD)/%.o: src/%.s $(wildcard src/*.bin) | $(BUILD)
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

verify: $(BUILD)/M4FIRM.BIN
	cmp $< $(ORIG) && echo "M4FIRM.BIN: identical to original"

disasm:
	$(TOP)/.venv/bin/python $(TOP)/tools/armdis.py --image $(ORIG) --skip 0x200 --base 0x08008200 \
		--symbols symbols.txt --out src/m4firm.s

clean:
	rm -rf $(BUILD)

.PHONY: all verify disasm clean
