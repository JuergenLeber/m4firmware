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
	.word stm_send_sum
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
