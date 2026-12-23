# M4 board firmware - top level
SUBDIRS := stm32-bootloader stm32-firmware esp8266-firmware

all verify clean disasm:
	@for d in $(SUBDIRS); do $(MAKE) -C $$d $@ || exit 1; done

# regenerate the generated name lists (downloads pinned SDKs/libraries into .sdk/)
symbols:
	$(MAKE) -C stm32-bootloader lib-symbols
	$(MAKE) -C stm32-firmware lib-symbols
	$(MAKE) -C esp8266-firmware sdk-symbols

# python environment for the disassemblers (capstone)
venv:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.PHONY: all verify clean disasm symbols venv
