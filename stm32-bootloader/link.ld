/* M4 board bootloader: STM32F407VG, flash sectors 0+1 (2 x 16 KB). */
MEMORY
{
  FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 32K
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
