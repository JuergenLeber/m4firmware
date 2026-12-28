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

# Busy-wait in sock_recv_cb (lwIP recv callback of the STM32's sockets).
# The original hands each pbuf to the STM32 in NDAT chunks and, when the
# socket's 4 KB buffer in the STM32 is full, waits in ets_delay_us(240000)
# steps until the CPC has read enough. Nothing else runs meanwhile (non-OS
# SDK): no Wi-Fi, no beacons, no pings, no TCP timers, for as long as the
# CPC doesn't read. sock_recv_nowait replaces it in the tcp_recv literal
# (dat_4023c7cc). It gives the STM32 what fits, moves the pbuf's payload
# past it, acknowledges it with tcp_recved, and returns ERR_MEM for the
# rest. lwIP keeps that pbuf as pcb->refused_data and offers it again from
# tcp_fasttmr (every 250 ms) or with the next segment, whose data it drops
# meanwhile (the sender repeats it). TCP's window does the flow control.
# lwIP 1.4.0 reports a FIN at once, even with data still held: the pbuf is
# then marked (flag 0x20, PBUF_FLAG_TCP_FIN in later lwIP) and the original
# close handling runs once that data is delivered.
	.align 4
lit_ndat:
	.ascii "TADN"                           # 'NDAT' (socket, len, data)
lit_npek:
	.ascii "KEPN"                           # 'NPEK' (socket): free space
lit_stm_send_sum:
	.word stm_send_sum_patched
lit_sock_recv_cb:
	.word sock_recv_cb

	.align 4
	.global sock_recv_nowait
	.type sock_recv_nowait, @function
sock_recv_nowait:                           # (arg, pcb, p, err)
	bnez a4, .Lrecv_data
	l32i a6, a3, 132                        # pcb->refused_data
	beqz a6, .Lrecv_close
	l8ui a7, a6, 13                         # FIN with data still held:
	movi a8, 0x20                           # mark it, close after delivery
	or a7, a7, a8
	s8i a7, a6, 13
	movi.n a2, 0                            # ERR_OK
	ret.n
.Lrecv_close:
	l32r a6, lit_sock_recv_cb               # the original close handling,
	jx a6                                   # returning straight to lwIP

.Lrecv_data:
	addi a1, a1, -48
	s32i a0, a1, 44
	s32i a12, a1, 40
	s32i a13, a1, 36
	s32i a14, a1, 32
	s32i a15, a1, 28
	mov.n a12, a2                           # arg: byte 0 = socket number
	mov.n a13, a3                           # pcb
	mov.n a14, a4                           # p
	mov.n a15, a4                           # q, the pbuf being sent
.Lrecv_pbuf:
	l16ui a2, a15, 10                       # q->len (what is left of it)
	beqz a2, .Lrecv_next
	call0 pp_soft_wdt_feed
	l8ui a2, a12, 0                         # header: socket, 0, 0
	s8i a2, a1, 0
	movi.n a2, 0
	s8i a2, a1, 1
	s8i a2, a1, 2
	l32r a2, lit_npek
	movi.n a3, 0
	movi.n a4, 0
	mov.n a5, a1
	l32r a0, lit_stm_send_sum
	callx0 a0                               # free space in the STM32
	beqz a2, .Lrecv_full
	l16ui a3, a15, 10
	movi a4, 1460
	bgeu a4, a3, 1f
	mov.n a3, a4                            # at most 1460 bytes
1:	bgeu a2, a3, 2f
	mov.n a3, a2                            # and at most the free space
2:	s8i a3, a1, 1                           # header: socket, len lo, len hi
	srli a4, a3, 8
	s8i a4, a1, 2
	l32r a2, lit_ndat
	l32i.n a4, a15, 4                       # q->payload
	mov.n a5, a1
	l32r a0, lit_stm_send_sum
	callx0 a0                               # bytes the STM32 took
	beqz a2, .Lrecv_full                    # none (e.g. checksum error)
	l32i.n a3, a15, 4
	add.n a3, a3, a2
	s32i.n a3, a15, 4                       # q->payload += n
	l16ui a3, a15, 10
	sub a3, a3, a2
	s16i a3, a15, 10                        # q->len -= n
	mov.n a4, a14
3:	l16ui a3, a4, 8
	sub a3, a3, a2
	s16i a3, a4, 8                          # tot_len -= n, from p to q
	beq a4, a15, 4f
	l32i.n a4, a4, 0
	j 3b
4:	mov.n a3, a2
	mov.n a2, a13
	call0 tcp_recved                        # open the window by n
	j .Lrecv_pbuf
.Lrecv_next:
	l32i.n a15, a15, 0                      # q = q->next
	bnez a15, .Lrecv_pbuf
	l8ui a15, a14, 13                       # all sent: p->flags
	mov.n a2, a14
	call0 pbuf_free
	bbci a15, 5, .Lrecv_ok                  # FIN pending (0x20)?
	movi.n a2, 0
	s32i a2, a13, 132                       # refused_data was just freed
	mov.n a2, a12
	mov.n a3, a13
	movi.n a4, 0
	movi.n a5, 0
	l32r a0, lit_sock_recv_cb
	callx0 a0                               # the original close handling
.Lrecv_ok:
	movi.n a2, 0                            # ERR_OK
	j .Lrecv_ret
.Lrecv_full:
	movi.n a2, -1                           # ERR_MEM: lwIP keeps the rest
.Lrecv_ret:
	l32i a0, a1, 44
	l32i a12, a1, 40
	l32i a13, a1, 36
	l32i a14, a1, 32
	l32i a15, a1, 28
	addi a1, a1, 48
	ret.n

# Summer time switch in tm_eu_dst. The EU switches at 01:00 UTC on the last
# Sundays of March and October. tm_eu_dst runs on local standard time (UTC
# plus the time zone in hours, config +136), and compared the seconds of
# that Sunday with fixed values: 7199 in March (right for UTC+1 only) and
# 3599 in October (right for UTC+0 only). So in Germany summer time ended
# an hour early, and in the UK it started an hour late. Both loads now call
# dst_switch_secs instead, which returns the last second before the switch
# in local standard time: (1 + tz) * 3600 - 1. Uses a3 and a4 only; a0 is
# saved by tm_eu_dst.
	.align 4
lit_config:
	.word 0x3ffefd58                        # network config (tz at +136)

	.align 4
	.global dst_switch_secs
	.type dst_switch_secs, @function
dst_switch_secs:
	l32r a3, lit_config
	l32i a3, a3, 136                        # time zone, hours
	addi.n a3, a3, 1                        # 01:00 UTC in local hours
	movi a4, 225
	slli a4, a4, 4                          # 3600
	mull a3, a3, a4
	addi.n a3, a3, -1
	ret.n

# stm_send_sum with a longer, time-based reply timeout and debug output.
# A copy of the IRAM original (iram0_3.s, 0x401075e4), which stays unused:
# every caller reaches it through the literal at 0x40220e74 or through
# lit_stm_send_sum above, and all of them run from flash themselves.
# The original gave up after 600000 polls for the STM32's 0x55 (roughly
# 0.3-0.6 s at the 40 MHz HSPI clock), read garbage as the reply, saw the
# wrong tag and sent the whole frame again. One slow SD write ('WRTE' does
# f_write in the STM32's EXTI4 handler) can take that long, so a chunk
# could be written twice, or the two sides could get out of step. Changes:
#  * the poll gives up after STM_REPLY_TIMEOUT_US (2 s, WDEV timer at
#    0x3ff20c00, 1 MHz), well below the hardware watchdog's ~6 s;
#  * before resending it prints why (no reply, or a wrong reply tag);
#  * a reply that took STM_REPLY_SLOW_US (100 ms) or more is printed too.
# The output goes to the ESP's UART0 (os_printf), test points TP1/TP2.
# Calls into IRAM (spi_xfer, ROM gpio_output_set, ets_delay_us) go through
# literals, since call0 can't reach them from flash.
	.set STM_REPLY_TIMEOUT_US, 2000000
	.set STM_REPLY_SLOW_US, 100000

	.align 4
lit_ss_gpio_out:
	.word 0x60000120                        # HSPI USER1 (0xe0000: 8-bit MOSI)
lit_ss_e0000:
	.word 0x000e0000
lit_ss_cs:
	.word 0x00008000                        # GPIO15 = HSPI CS (STM32 PA4)
lit_ss_gpio_output_set:
	.word 0x40004cd0                        # ROM gpio_output_set
lit_ss_delay_us:
	.word 0x40002ecc                        # ROM ets_delay_us
lit_ss_spi_xfer:
	.word spi_xfer
lit_ss_usr:
	.word 0x00040000                        # SPI_USR
lit_ss_spi_w0:
	.word 0x60000140                        # HSPI W0
lit_ss_spi_cmd:
	.word 0x60000100                        # HSPI CMD
lit_ss_wdev_now:
	.word 0x3ff20c00                        # WDEV timer, 1 MHz
lit_ss_timeout:
	.word STM_REPLY_TIMEOUT_US
lit_ss_slow:
	.word STM_REPLY_SLOW_US
lit_ss_wrte:
	.word 0x57525445                        # 'WRTE' (bytes "ETRW")
lit_ss_printf:
	.word os_printf_plus
lit_ss_fmt_timeout:
	.word fmt_ss_timeout
lit_ss_fmt_wrong:
	.word fmt_ss_wrong
lit_ss_fmt_slow:
	.word fmt_ss_slow
lit_ss_fmt_busy:
	.word fmt_ss_busy
lit_ss_fmt_waited:
	.word fmt_ss_waited

	.align 4
fmt_ss_timeout:
	.asciz "stm_send_sum: %c%c%c%c no reply after %d us (%d polls), resending\n"
	.align 4
fmt_ss_wrong:
	.asciz "stm_send_sum: %c%c%c%c wrong reply tag %x after %d us, resending\n"
	.align 4
fmt_ss_slow:
	.asciz "stm_send_sum: %c%c%c%c reply after %d us\n"
	.align 4
fmt_ss_busy:
	.asciz "stm_send_sum: %c%c%c%c STM32 still busy after %d us (%d polls), sending anyway\n"
	.align 4
fmt_ss_waited:
	.asciz "stm_send_sum: %c%c%c%c waited %d us (%d polls) for the STM32 to finish\n"

	.align 4
	.global stm_send_sum_patched
	.type stm_send_sum_patched, @function
stm_send_sum_patched:                       # (tag, len, data, hdr[3]) -> u16 reply
	addi a1, a1, -96                        # frame as in the original, plus:
	s32i a13, a1, 84                        #   +64 poll start (WDEV), +68 timed out
	s32i a14, a1, 80
	mov.n a13, a2
	extui a14, a3, 0, 16
	l32r a2, lit_ss_gpio_out
	l32r a3, lit_ss_e0000
	s32i a12, a1, 88
	s32i a15, a1, 76
	s32i a0, a1, 92
	s32i.n a4, a1, 32
	memw
	s32i.n a3, a2, 0
	extui a8, a13, 8, 8
	s32i.n a8, a1, 16
	extui a8, a8, 0, 16
	s32i.n a8, a1, 36
	extui a8, a13, 16, 8
	s32i.n a8, a1, 20
	extui a8, a8, 0, 16
	s32i.n a8, a1, 40
	addi.n a2, a14, 2
	extui a8, a13, 24, 8
	extui a2, a2, 8, 8
	s32i.n a8, a1, 24
	extui a8, a8, 0, 16
	s32i.n a8, a1, 44
	extui a8, a2, 0, 16
	mov.n a12, a5
	s32i.n a2, a1, 28
	s32i.n a8, a1, 48
	movi.n a15, 0
.Lss_send:                                  # loc_40107636: (re)send the frame
	l32r a2, lit_ss_cs
	movi.n a5, 0
	mov.n a4, a2
	or a3, a5, a5
	l32r a0, lit_ss_gpio_output_set
	callx0 a0                               # CS high: the STM32 holds the CPC
	# Only before an SD write: the STM32 is busy only while it writes
	# the previous WRTE chunk. Before other frames (NDAT, HDAT, NPEK) the
	# two extra bytes could eat into a request the STM32 has armed.
	l32r a2, lit_ss_wrte
	bne a13, a2, .Lss_idle_end
	# New: wait until the STM32 has finished the previous message. It
	# answers 0x01 while busy (the SD write after its early 'WRTE' reply,
	# or an esp_send it is preparing), and 0x00 otherwise. Its SPI1 handler
	# loads each answer one byte ahead, so the first answer still shows
	# the state at the end of the last transfer and is ignored. A byte
	# clocked while it's idle lands in its receive buffer, which GPIO0
	# rising below resets. Gives up after STM_REPLY_TIMEOUT_US and sends
	# anyway.
	l32r a9, lit_ss_wdev_now
	memw
	l32i a10, a9, 0
	s32i a10, a1, 64                        # wait start
	s32i a15, a1, 4                         # polls = 0
.Lss_idle:
	movi.n a2, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	extui a2, a2, 0, 8
	l32i a3, a1, 4
	addi.n a3, a3, 1
	s32i a3, a1, 4
	bltui a3, 2, .Lss_idle                  # 1st answer is from the last byte
	bnei a2, 1, .Lss_idle_done
	l32r a9, lit_ss_wdev_now
	memw
	l32i a2, a9, 0
	l32i a10, a1, 64
	sub a2, a2, a10
	l32r a6, lit_ss_timeout
	bgeu a6, a2, .Lss_idle
	call0 .Lss_tag_args                     # a3..a6 = tag chars, a7 = us
	l32i a2, a1, 4
	s32i a2, a1, 0                          # 6th arg: polls
	l32r a2, lit_ss_fmt_busy
	l32r a0, lit_ss_printf
	callx0 a0
	j .Lss_idle_end
.Lss_idle_done:
	l32i a2, a1, 4
	bltui a2, 3, .Lss_idle_end              # 2 polls: wasn't busy
	call0 .Lss_tag_args
	l32r a2, lit_ss_slow
	bltu a7, a2, .Lss_idle_end              # print waits of 100 ms or more
	l32i a2, a1, 4
	s32i a2, a1, 0
	l32r a2, lit_ss_fmt_waited
	l32r a0, lit_ss_printf
	callx0 a0
.Lss_idle_end:
	movi.n a5, 0
	movi.n a4, 1
	mov.n a3, a5
	or a2, a4, a4
	l32r a0, lit_ss_gpio_output_set
	callx0 a0                               # GPIO0 high
	movi.n a2, 1
	l32r a0, lit_ss_delay_us
	callx0 a0
	extui a3, a13, 0, 8
	or a2, a3, a3
	s32i a3, a1, 60
	l32r a0, lit_ss_spi_xfer
	callx0 a0                               # tag
	l32i.n a2, a1, 16
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l32i a2, a1, 20
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l32i a2, a1, 24
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	addi.n a4, a14, 2
	extui a2, a4, 0, 8
	s32i.n a4, a1, 56
	l32r a0, lit_ss_spi_xfer
	callx0 a0                               # len + 2
	l32i.n a2, a1, 28
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l8ui a2, a12, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0                               # hdr[0..2]
	l8ui a5, a12, 0
	l8ui a2, a12, 1
	s32i.n a5, a1, 52
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l8ui a2, a12, 1
	l32i.n a5, a1, 52
	add.n a5, a5, a2
	l8ui a2, a12, 2
	s32i.n a5, a1, 52
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l32i.n a5, a1, 52
	l8ui a2, a12, 2
	l32i.n a4, a1, 56
	add.n a2, a5, a2
	l32i.n a8, a1, 44
	extui a4, a4, 0, 8
	add.n a4, a2, a4
	l32i.n a3, a1, 60
	add.n a4, a8, a4
	l32i.n a8, a1, 36
	add.n a3, a4, a3
	add.n a3, a8, a3
	l32i.n a8, a1, 40
	l32r a5, lit_ss_usr
	add.n a3, a8, a3
	l32i.n a8, a1, 48
	memw
	s32i.n a15, a1, 4
	add.n a3, a8, a3
	extui a3, a3, 0, 16                     # sum so far
	l32r a6, lit_ss_spi_w0
	l32r a4, lit_ss_spi_cmd
	mov.n a7, a5
	j .Lss_data_test
.Lss_data:                                  # loc_401076e1: data bytes
	memw
	l32i.n a2, a1, 4
	l32i.n a8, a1, 32
	add.n a2, a8, a2
	l8ui a2, a2, 0
	memw
	s32i.n a2, a6, 0
	memw
	s32i.n a5, a4, 0
	memw
	l32i.n a2, a1, 4
	add a2, a8, a2
	l8ui a2, a2, 0
	add a3, a3, a2
	extui a3, a3, 0, 16
.Lss_data_busy:
	memw
	l32i.n a2, a4, 0
	bany a2, a7, .Lss_data_busy
	memw
	l32i.n a2, a1, 4
	addi.n a2, a2, 1
	memw
	s32i.n a2, a1, 4
.Lss_data_test:
	memw
	l32i.n a2, a1, 4
	blt a2, a14, .Lss_data
	extui a2, a3, 0, 8
	s32i.n a3, a1, 60
	l32r a0, lit_ss_spi_xfer
	callx0 a0                               # sum lo
	l32i.n a3, a1, 60
	srli a2, a3, 8
	l32r a0, lit_ss_spi_xfer
	callx0 a0                               # sum hi
	l32r a3, lit_ss_e0000
	l32r a2, lit_ss_gpio_out
	movi.n a5, 0
	movi.n a4, 1
	memw
	s32i.n a3, a2, 0
	mov.n a3, a4
	mov.n a2, a5
	l32r a0, lit_ss_gpio_output_set
	callx0 a0                               # GPIO0 low
	movi.n a2, 1
	l32r a0, lit_ss_delay_us
	callx0 a0
	l32r a2, lit_ss_spi_w0
	l32r a5, lit_ss_usr
	memw
	s32i.n a15, a2, 0
	memw
	s32i.n a15, a1, 4                       # polls = 0
	l32r a9, lit_ss_wdev_now
	memw
	l32i a10, a9, 0
	s32i a10, a1, 64                        # poll start
	s32i a15, a1, 68                        # not timed out
	l32r a6, lit_ss_timeout
	l32r a4, lit_ss_spi_cmd
	mov.n a7, a5
	mov.n a3, a2
	movi.n a8, 85
	j .Lss_poll_test
.Lss_poll:                                  # loc_40107774: one byte, 0x55?
	memw
	s32i.n a5, a4, 0
.Lss_poll_busy:
	memw
	l32i.n a2, a4, 0
	bany a2, a7, .Lss_poll_busy
	memw
	l32i.n a2, a3, 0
	beq a2, a8, .Lss_reply
	j .Lss_poll_next
.Lss_reply:                                 # loc_4010778c: tag, value
	movi.n a2, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	memw
	s32i a2, a1, 0
	movi.n a2, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	memw
	l32i.n a3, a1, 0
	slli a2, a2, 8
	or a3, a2, a3
	movi.n a2, 0
	memw
	s32i.n a3, a1, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	memw
	l32i a3, a1, 0
	slli a2, a2, 16
	or a3, a2, a3
	movi.n a2, 0
	memw
	s32i a3, a1, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	memw
	l32i.n a3, a1, 0
	slli a2, a2, 24
	or a3, a2, a3
	movi.n a2, 0
	memw
	s32i.n a3, a1, 0                        # reply tag
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	extui a2, a2, 0, 16
	memw
	s16i a2, a1, 8
	movi a2, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	l16ui a3, a1, 8
	slli a2, a2, 8
	extui a3, a3, 0, 16
	or a3, a2, a3
	extui a3, a3, 0, 16
	memw
	s16i a3, a1, 8                          # reply value
	l32r a3, lit_ss_cs
	movi.n a5, 0
	mov.n a2, a5
	mov.n a4, a3
	l32r a0, lit_ss_gpio_output_set
	callx0 a0                               # CS low: the CPC runs again
	memw
	l32i.n a2, a1, 0
	bne a13, a2, .Lss_resend
	j .Lss_done
.Lss_poll_next:                             # loc_4010781c
	memw
	l32i.n a2, a1, 4
	addi.n a2, a2, 1
	memw
	s32i.n a2, a1, 4
.Lss_poll_test:                             # timeout by time, not by polls
	memw
	l32i a2, a9, 0
	l32i a10, a1, 64
	sub a2, a2, a10
	bltu a6, a2, .Lss_timeout
	j .Lss_poll
.Lss_timeout:
	movi.n a2, 1
	s32i a2, a1, 68
	j .Lss_reply                            # as the original: read, compare
.Lss_resend:                                # loc_40107836, now with a message
	call0 .Lss_tag_args                     # a3..a6 = tag chars, a7 = us
	l32i a2, a1, 68
	beqz a2, 1f
	l32i a2, a1, 4
	s32i a2, a1, 0                          # 6th arg: polls (a7 = us)
	l32r a2, lit_ss_fmt_timeout
	j 2f
1:	mov.n a8, a7
	l32i a7, a1, 0                          # 5th arg: the reply tag
	s32i a8, a1, 0                          # 6th arg: us
	l32r a2, lit_ss_fmt_wrong
2:	l32r a0, lit_ss_printf
	callx0 a0
	movi.n a2, 1
	l32r a0, lit_ss_delay_us
	callx0 a0
	j .Lss_send
.Lss_done:                                  # loc_40107841
	call0 .Lss_tag_args
	l32r a2, lit_ss_slow
	bltu a7, a2, 4f
	l32r a2, lit_ss_fmt_slow
	l32r a0, lit_ss_printf
	callx0 a0
4:	l16ui a2, a1, 8
	l32i a0, a1, 92
	extui a2, a2, 0, 16
	l32i a12, a1, 88
	l32i a13, a1, 84
	l32i a14, a1, 80
	l32i a15, a1, 76
	addi a1, a1, 96
	ret.n

	# a3..a6 = the tag's characters in reading order, a7 = us since the
	# poll started. Leaf, called with call0 from inside the frame above.
	.align 4
.Lss_tag_args:
	extui a3, a13, 24, 8
	extui a4, a13, 16, 8
	extui a5, a13, 8, 8
	extui a6, a13, 0, 8
	l32r a8, lit_ss_wdev_now
	memw
	l32i a7, a8, 0
	l32i a8, a1, 64
	sub a7, a7, a8
	ret.n

# Upload write errors (docs/internals.md "ESP uploads"). The STM32 replies to
# each WRTE before it writes, so a failed or short f_write can't show in
# that reply. It records the error in the file and reports it in the CLSE
# reply instead, which stm_file_close turns into a non-zero result. The
# original httpd_post_finished ignored that result. Its first close
# (0x4023c145) now calls upload_close_checked: on an error it answers the
# POST with /uploaderr.html instead of the upload's page, and clears the
# upload mode, so a failed ROM upload doesn't mark its slot for flashing.
	.align 4
lit_uc_uri:
	.word 0x3fff0748                        # the POST's response URI (128 bytes)
lit_uc_err:
	.word uploaderr_uri
lit_uc_strcpy:
	.word 0x40002a88                        # ROM copy, as post_begin uses it
lit_uc_state:
	.word 0x3fff07e4                        # upload state: mode, slot, ...
uploaderr_uri:
	.asciz "/uploaderr.html"
	.align 4
	.global upload_close_checked
upload_close_checked:
	addi a1, a1, -16
	s32i.n a0, a1, 12
	call0 stm_file_close
	beqz a2, 1f
	l32r a2, lit_uc_uri
	l32r a3, lit_uc_err
	l32r a0, lit_uc_strcpy
	callx0 a0
	l32r a2, lit_uc_state
	movi.n a3, 0
	s32i.n a3, a2, 0                        # mode 0: no ROM slot entry
1:	l32i.n a0, a1, 12
	addi a1, a1, 16
	ret.n

# CLSE waits for the STM32 (docs/internals.md "ESP uploads"). The STM32
# replies to a WRTE before it writes the chunk; a frame sent during that
# write is dropped. stm_send_sum_patched waits before WRTE frames, but
# stm_file_close sends CLSE with stm_send_wait, which doesn't, so the close
# after the last chunk landed in its write. A 3.0.0 STM32 then wrote that
# chunk a second time (3.0.1 clears the frame instead and the ESP resends).
# This hit web uploads and |UPGRADE / |HTTPGET to a file (http_get writes
# with OPEN/WRTE/CLSE), so a 3.0.0 board's upgrade got an M4FIRM.BIN with
# its last chunk repeated, which the bootloader skips. stm_file_close now
# calls stm_send_wait_idle: CS high, then single bytes until the answer
# isn't 0x01 (the first answer is from the last transfer), at most
# STM_REPLY_TIMEOUT_US, then stm_send_wait as before (args a2..a5).
	.align 4
lit_ci_send_wait:
	.word stm_send_wait
lit_ci_wdt_stop:
	.word pp_soft_wdt_stop
	.align 4
	.global stm_send_wait_idle
stm_send_wait_idle:
	addi a1, a1, -32
	s32i a0, a1, 28
	s32i a2, a1, 0
	s32i a3, a1, 4
	s32i a4, a1, 8
	s32i a5, a1, 12
	s32i a12, a1, 16
	s32i a13, a1, 20
	l32r a0, lit_ci_wdt_stop
	callx0 a0                               # as stm_send_wait does first
	l32r a2, lit_ss_gpio_out
	l32r a3, lit_ss_e0000
	memw
	s32i.n a3, a2, 0                        # 8-bit transfers
	l32r a2, lit_ss_cs
	movi.n a5, 0
	mov.n a4, a2
	mov.n a3, a5
	l32r a0, lit_ss_gpio_output_set
	callx0 a0                               # CS high: the STM32 holds the CPC
	l32r a9, lit_ss_wdev_now
	memw
	l32i a13, a9, 0                         # wait start
	movi.n a12, 0                           # polls
1:	movi.n a2, 0
	l32r a0, lit_ss_spi_xfer
	callx0 a0
	extui a2, a2, 0, 8
	addi.n a12, a12, 1
	bltui a12, 2, 1b                        # 1st answer is from the last byte
	bnei a2, 1, 2f
	l32r a9, lit_ss_wdev_now
	memw
	l32i a2, a9, 0
	sub a2, a2, a13
	l32r a6, lit_ss_timeout
	bgeu a6, a2, 1b
2:	l32i a2, a1, 0
	l32i a3, a1, 4
	l32i a4, a1, 8
	l32i a5, a1, 12
	l32i a12, a1, 16
	l32i a13, a1, 20
	l32i a0, a1, 28
	addi a1, a1, 32
	l32r a6, lit_ci_send_wait
	jx a6                                   # returns to stm_file_close
