# M4 Browser: a CPC background ROM (|M4) that browses the M4's SD card and
# starts discs, files and cartridges. Needs SDCC's sdasz80/sdldz80/makebin.

AS = sdasz80
LD = sdldz80
BUILD = build

all verify: $(BUILD)/M4BROWSE.ROM

# hand-written source: nothing to disassemble
disasm:

clean:
	rm -rf $(BUILD)

$(BUILD):
	mkdir -p $@

$(BUILD)/m4browse.rel: src/m4browse.s | $(BUILD)
	$(AS) -l -o $@ $<

$(BUILD)/m4browse.ihx: $(BUILD)/m4browse.rel
	$(LD) -i $@ $<

# The ROM is the 16 KB at 0xC000.
$(BUILD)/M4BROWSE.ROM: $(BUILD)/m4browse.ihx
	makebin -s 65536 $< $(BUILD)/m4browse.64k
	dd if=$(BUILD)/m4browse.64k of=$@ bs=16384 skip=3 count=1 2>/dev/null
	@ls -l $@

.PHONY: all verify disasm clean
