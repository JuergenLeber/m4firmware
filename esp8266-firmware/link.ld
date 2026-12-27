/* M4 board ESP8266 firmware (ESP-12F, non-OS SDK 2.2.1 layout).
 *
 * The RAM segments keep their original addresses: code and SDK refer to
 * .bss/heap (above 0x3ffe959c) by absolute address, so the DRAM segments
 * must not grow. New code belongs in .irom0.text (flash, mapped at
 * 0x40210000); IRAM is nearly full (0x785c of 0x8000 used). */
ENTRY(call_user_start)

MEMORY
{
  dram0 (rw) : ORIGIN = 0x3FFE8000, LENGTH = 0x159c   /* original .data + .rodata only */
  iram1 (rx) : ORIGIN = 0x40100000, LENGTH = 0x8000
  irom0 (rx) : ORIGIN = 0x40210000, LENGTH = 0xF0000  /* flash 0x10000..0xFFFFF */
}

SECTIONS
{
  .dram0.seg0 : { KEEP(*(.dram0.seg0)) } > dram0
  .dram0.seg1 ALIGN(16) : { KEEP(*(.dram0.seg1)) } > dram0
  .iram0.seg2 : { KEEP(*(.iram0.seg2)) } > iram1
  .iram0.seg3 : { KEEP(*(.iram0.seg3)) } > iram1
  .irom0.text :
  {
    KEEP(*(.irom0.text))      /* disassembled original, must stay first */
    *(.irom0.text.*)          /* new code */
    . = ALIGN(16);
    KEEP(*(.irom0.webfs))     /* web file system, last so it can grow */
    . = ALIGN(4);
  } > irom0
}
