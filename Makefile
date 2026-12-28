# M4 board firmware - top level
SUBDIRS := stm32-bootloader stm32-firmware esp8266-firmware cpc-rom
VERSION ?= $(shell cat VERSION)
DIST    := dist/cpc

all verify clean disasm:
	@for d in $(SUBDIRS); do $(MAKE) -C $$d $@ || exit 1; done

# files for the online upgrade (C_UPGRADE), to serve as http://<host>/cpc/
dist:
	$(MAKE) -C cpc-rom
	@cmp cpc-rom/build/M4BROWSE.ROM esp8266-firmware/www/m4browse.rom || \
		{ echo "esp8266-firmware/www/m4browse.rom is stale: run make -C cpc-rom install"; exit 1; }
	$(MAKE) -C stm32-firmware VERSION=$(VERSION)
	$(MAKE) -C esp8266-firmware VERSION=$(VERSION)
	mkdir -p $(DIST)
	cp stm32-firmware/build/M4FIRM.BIN esp8266-firmware/build/ESPFIRM.BIN cpc-rom/build/M4BROWSE.ROM $(DIST)/
	python3 tools/versionbin.py --m4 $(VERSION) --esp $(VERSION) -o $(DIST)/version.bin

# regenerate the generated name lists (downloads pinned SDKs/libraries into .sdk/)
symbols:
	$(MAKE) -C stm32-bootloader lib-symbols
	$(MAKE) -C stm32-firmware lib-symbols
	$(MAKE) -C esp8266-firmware sdk-symbols

# python environment for the disassemblers (capstone)
venv:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.PHONY: all verify clean disasm symbols venv dist
