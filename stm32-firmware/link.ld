/* M4 board main firmware: STM32F407VG (1 MB flash, 128 KB SRAM, 64 KB CCM).
 * The bootloader writes M4FIRM.BIN (0x200 byte header + this image) to
 * 0x08008000, so the image itself starts at 0x08008200.
 * The firmware itself uses flash from 0x08040000 (sector 6) upwards for data
 * (0x08040000, 0x08044000, 0x08060000, 0x08080000, 0x080c0000 are referenced),
 * so the image must end below 0x08040000. */
MEMORY
{
  FLASH (rx)  : ORIGIN = 0x08008200, LENGTH = 0x08040000 - 0x08008200
}

SECTIONS
{
  .text :
  {
    KEEP(*(.text))          /* disassembled original, must stay first */
    *(.text.*)              /* new code */
    *(.rodata .rodata.*)
  } > FLASH
}
