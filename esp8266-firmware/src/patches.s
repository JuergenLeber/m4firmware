# Hand-written fixes, linked after the original irom0 code (see link.ld).
# This file is not generated: make disasm leaves it alone.

	.section .irom0.text.patch, "ax"

# Oversized ROM upload (httpd_post_receive_data, loc_4023bfe2).
# A ROM upload (mode 1) larger than 0x4080 bytes is saved as the plain file
# /<filename> instead of going to romslots.bin, but the original left the
# mode at 1, so httpd_post_finished still marked the slot "new" (status 2)
# in romconfig.bin and the STM32 flashed the stale slot data under the new
# name. Called in place of the two instructions it ends with; a15 holds the
# upload state 0x3fff07e4 on every path to loc_4023bfe2.
	.align 4
	.global upload_as_file
upload_as_file:
	movi.n a3, 0
	s32i.n a3, a15, 0                       # mode = 0: plain file upload
	movi a3, 10                             # FA_CREATE_ALWAYS | FA_WRITE
	or a2, a1, a1                           # "/<filename>" on the caller's stack
	ret.n
