; M4 Browser: a CPC background ROM for the M4 Board.
;
; |M4 shows the M4's current folder in mode 2 (folders first, then files)
; and lets you move through the SD card, into disc images, and start what
; you pick. It reserves 160 bytes and keeps no folder in RAM, so it runs on
; a CPC 464 too (slots 1-7 there; 0-15 on a 664/6128). Keys and actions:
;   folder        Enter opens it, DEL goes up
;   .DSK          Enter opens it with the likely loader selected,
;                 S starts that loader at once
;   .CPR          Enter or S writes it to the M4's cartridge flash and boots it
;   other files   Enter or S run them (BASIC, binaries, .SNA)
;   ESC           back to BASIC
;
; It talks to the M4 with the M4 ROM's command packets (DATAPORT/ACKPORT,
; see docs/internals.md "Firmware CPC commands"). The M4's answers appear
; at 0xE800 inside the M4 ROM, which this ROM can't see from its own slot,
; so a small routine in the workspace (stub) selects the M4 ROM, copies the
; answer to the workspace and selects this ROM again.
;
; Folders aren't kept in RAM: a page is read from the M4 when it is drawn
; (C_DIRSETARGS, then C_READDIR until status 2), once for the folders and
; once for the files. A file is started like the web interface's Run:
; C_CMDRBTRUN stores its name and resets the CPC, and the M4 ROM runs it at
; start-up from the M4's current folder (which can be a disc image).

			.module	m4browse
			.area	_HEADER (ABS)
			.org	0xC000

; ---- firmware ----------------------------------------------------------------
KM_WAIT_KEY		= 0xBB18
TXT_OUTPUT		= 0xBB5A
TXT_SET_CURSOR		= 0xBB75		; H = column, L = row (from 1)
TXT_INVERSE		= 0xBB9C
SCR_SET_MODE		= 0xBC0E
SCR_GET_MODE		= 0xBC11
SCR_CLEAR		= 0xBC14
KL_FIND_COMMAND		= 0xBCD4
KL_ROM_RESTORE		= 0xB90C
KL_ROM_SELECT		= 0xB90F
KL_CURR_SELECTION	= 0xB912

; ---- M4 -----------------------------------------------------------------------
DATAPORT		= 0xFE00
ACKPORT			= 0xFC00
M4_RESPONSE		= 0xE800		; in the M4 ROM: <status> <cmd lo> <cmd hi> <data>

C_READDIR		= 0x4306
C_CD			= 0x4308
C_GETPATH		= 0x4313
C_DIRSETARGS		= 0x4325
C_CMDRBTRUN		= 0x432D
C_CTRBOOT		= 0x432E
C_CTRUPLOAD		= 0x432F

; ---- layout -------------------------------------------------------------------
TOP			= 3			; first row of the list
ROWS			= 21			; rows of the list
NAMELEN			= 64			; longest name C_READDIR gives
SIZECOL			= 70			; column of a file's size

; ---- workspace (IY, reserved at start-up) -------------------------------------
V_M4			= 0			; the M4 ROM's number
V_SEL			= 1			; selected row
V_CNT			= 2			; rows on this page
V_PAGE			= 3			; first entry of this page (16 bits)
V_TOTAL			= 5			; entries in the folder (16 bits)
V_MODE			= 7			; screen mode to go back to
V_K			= 8			; walk: entry number (16 bits)
V_PASS			= 10			; walk: 0 folders, 1 files
V_WMODE			= 11			; walk: 0 draw, 1 find V_TGT, 2 guess
V_TGT			= 12			; walk: wanted entry (16 bits)
V_GUESS			= 14			; guess: named loader (16 bits)
V_BEST			= 16			; guess: its score, 0 = none
V_NBAS			= 17			; guess: number of .BAS files
V_IBAS			= 18			;        the last one (16 bits)
V_NBIN			= 20			; guess: number of .BIN files
V_IBIN			= 21			;        the last one (16 bits)
V_NFIL			= 23			; guess: number of files
V_IFIL			= 24			;        the last one (16 bits)
V_RANK			= 26			; guess: 0 no extension, 1 BAS, 2 BIN, 3 other
V_ROW			= 27			; draw: screen row
STUB			= 28			; RAM routine (stub_src), up to BUF
BUF			= 64			; the M4's last answer, BUFLEN bytes
BUFLEN			= 96
WS			= BUF+BUFLEN

; ---- ROM header -------------------------------------------------------------
			.db	1			; background ROM
			.db	1, 0, 0			; version 1.0.0
			.dw	rsx_names
			jp	init
			jp	m4_main

; The title must not start with "M4": |M4 then ran the title's entry
; (init), as the firmware matched only the typed name's length.
rsx_names:		.ascis	"BROWSER M4"
			.ascis	"M4"
			.db	0

; Start-up: reserve the workspace at the top of memory.
init:			push	de
			push	hl
			ld	hl,#s_signon
			call	print
			pop	hl
			pop	de
			ld	bc,#-WS
			add	hl,bc
			scf
			ret

; The workspace: copy the stub, find the M4 ROM. Carry if found.
setup:			push	iy
			pop	de
			ld	hl,#STUB
			add	hl,de
			ex	de,hl
			ld	hl,#stub_src
			ld	bc,#stub_end-stub_src
			ldir
			call	bufp
			ex	de,hl
			ld	hl,#find_name
			ld	bc,#find_name_end-find_name
			ldir
			call	bufp
			call	KL_FIND_COMMAND
			ret	nc
			ld	V_M4(iy),c
			ld	STUB+stub_m4-stub_src(iy),c	; patch the stub
			call	KL_CURR_SELECTION	; this ROM
			ld	STUB+stub_rom-stub_src(iy),a
			scf
			ret

; ---- |M4 ----------------------------------------------------------------------
m4_main:		call	setup
			jr	c,1$
			ld	hl,#s_nom4
			jp	print
1$:			call	SCR_GET_MODE
			ld	V_MODE(iy),a
			ld	a,#2
			call	SCR_SET_MODE
			call	go_top
main_draw:		call	draw_all
main_loop:		call	KM_WAIT_KEY
			cp	#0xF0
			jp	z,k_up
			cp	#0xF1
			jp	z,k_down
			cp	#0xF2
			jp	z,k_left
			cp	#0xF3
			jp	z,k_right
			cp	#0x0D			; RETURN
			jp	z,k_enter
			cp	#0x8B			; small ENTER
			jp	z,k_enter
			cp	#0xE0			; COPY
			jp	z,k_enter
			cp	#0x7F			; DEL
			jp	z,k_parent
			cp	#0xFC			; ESC
			jr	z,k_esc
			and	#0xDF
			cp	#'S
			jp	z,k_start
			jp	main_loop

k_esc:			ld	a,V_MODE(iy)
			jp	SCR_SET_MODE		; and back to BASIC

k_up:			ld	a,V_SEL(iy)
			or	a
			jr	z,1$
			call	unmark
			dec	V_SEL(iy)
			call	mark
			jp	main_loop
1$:			call	page_hl
			ld	a,h
			or	l
			jr	z,main_loop		; first page
			ld	de,#-ROWS
			add	hl,de
			call	set_page
			ld	V_SEL(iy),#ROWS-1
			jp	main_draw

k_down:			ld	a,V_SEL(iy)
			inc	a
			cp	V_CNT(iy)
			jr	nc,1$
			call	unmark
			inc	V_SEL(iy)
			call	mark
			jp	main_loop
1$:			call	next_page		; HL = next page, carry if there is one
			jp	nc,main_loop
			call	set_page
			ld	V_SEL(iy),#0
			jp	main_draw

k_left:			call	page_hl
			ld	a,h
			or	l
			jr	nz,1$
			call	unmark			; first page: to the first row
			ld	V_SEL(iy),#0
			call	mark
			jp	main_loop
1$:			ld	de,#-ROWS
			add	hl,de
			call	set_page
			jp	main_draw

k_right:		call	next_page
			jr	nc,1$
			call	set_page
			jp	main_draw
1$:			ld	a,V_CNT(iy)		; last page: to the last row
			or	a
			jp	z,main_loop
			call	unmark
			ld	a,V_CNT(iy)
			dec	a
			ld	V_SEL(iy),a
			call	mark
			jp	main_loop

k_parent:		ld	hl,#s_dotdot
			ld	de,#C_CD
			call	cmd_str
			call	fetch
			call	go_top
			jp	main_draw

; Enter: open a folder or a disc, or start the file.
k_enter:		call	get_selected
			jp	nc,main_loop
			call	is_folder
			jr	nz,1$
			call	bufp			; folder: "> name"
			ld	bc,#4
			add	hl,bc
			call	cd_hl
			jp	nc,main_loop
			call	go_top
			jp	main_draw
1$:			call	classify
			cp	#1
			jr	nz,start_file
			call	open_disc
			jp	main_draw

; S: like Enter, but a disc is started at once with its likely loader.
k_start:		call	get_selected
			jp	nc,main_loop
			call	is_folder
			jp	z,main_loop
			call	classify
			cp	#1
			jr	nz,start_file
			call	open_disc
			ld	a,h			; no loader found: show the disc
			and	l
			inc	a
			jp	z,main_draw
			call	find_hl
			jp	nc,main_draw
			jr	run_buf

; The file in BUF: a cartridge goes to the flash, anything else runs.
start_file:		cp	#2
			jr	nz,run_buf
			ld	hl,#s_flash
			call	message
			call	name_hl
			ld	de,#C_CTRUPLOAD
			call	cmd_str
			call	fetch
			ld	a,BUF+3(iy)		; "Successfully flashed." or "Error occurred!"
			cp	#'S
			jr	nz,1$
			ld	de,#C_CTRBOOT
			call	cmd0
			jr	.			; the M4 resets the CPC
1$:			call	bufp
			ld	bc,#3
			add	hl,bc
			call	message
			jp	main_loop

run_buf:		call	name_hl
			ld	de,#C_CMDRBTRUN
			call	cmd_str
			jr	.			; the M4 resets the CPC and runs it

; ---- pages ------------------------------------------------------------------
go_top:			ld	hl,#0
			call	set_page
			ld	V_SEL(iy),#0
			ret

page_hl:		ld	l,V_PAGE(iy)
			ld	h,V_PAGE+1(iy)
			ret

set_page:		ld	V_PAGE(iy),l
			ld	V_PAGE+1(iy),h
			ret

; HL = the next page's first entry; carry if there are entries there.
next_page:		call	page_hl
			ld	de,#ROWS
			add	hl,de
			ld	e,V_TOTAL(iy)
			ld	d,V_TOTAL+1(iy)
			ex	de,hl
			or	a
			sbc	hl,de			; total - next
			ex	de,hl
			ret	z
			ccf
			ret	nc			; next > total
			scf
			ret

; Selects entry HL: its page and row.
select_hl:		ld	de,#0
1$:			push	hl
			ld	bc,#-ROWS
			add	hl,bc
			jr	nc,2$
			pop	bc
			ex	de,hl
			ld	bc,#ROWS
			add	hl,bc
			ex	de,hl
			jr	1$
2$:			pop	hl
			ld	V_SEL(iy),l
			ex	de,hl
			jp	set_page

; Reads the selected entry into BUF; carry if there is one.
get_selected:		ld	a,V_CNT(iy)
			or	a
			ret	z			; nothing here (carry is clear)
			call	page_hl
			ld	e,V_SEL(iy)
			ld	d,#0
			add	hl,de
; Reads entry HL into BUF; carry if found.
find_hl:		ld	V_TGT(iy),l
			ld	V_TGT+1(iy),h
			ld	V_WMODE(iy),#1
			jp	walk

; ---- drawing ----------------------------------------------------------------
draw_all:		call	SCR_CLEAR
			ld	hl,#0x0101
			call	TXT_SET_CURSOR
			call	TXT_INVERSE
			ld	hl,#s_title
			call	print
			call	TXT_INVERSE
			ld	a,#0x20
			call	TXT_OUTPUT
			ld	de,#C_GETPATH
			call	cmd0
			call	fetch
			call	bufp
			ld	bc,#3
			add	hl,bc
			call	print
			ld	hl,#0x0119
			call	TXT_SET_CURSOR
			ld	hl,#s_help
			call	print
			ld	V_WMODE(iy),#0
			call	walk
			; rows on this page: min(ROWS, total - page)
			ld	l,V_TOTAL(iy)
			ld	h,V_TOTAL+1(iy)
			ld	e,V_PAGE(iy)
			ld	d,V_PAGE+1(iy)
			or	a
			sbc	hl,de
			ld	a,#0
			jr	c,1$
			ld	a,h
			or	a
			ld	a,#ROWS
			jr	nz,1$
			ld	a,l
			cp	#ROWS
			jr	c,1$
			ld	a,#ROWS
1$:			ld	V_CNT(iy),a
			or	a
			jr	z,3$
			ld	b,a
			ld	a,V_SEL(iy)
			cp	b
			jr	c,2$
			ld	a,b
			dec	a
			ld	V_SEL(iy),a
2$:			jp	mark
3$:			ld	V_SEL(iy),#0
			ld	hl,#0x0300+TOP
			call	TXT_SET_CURSOR
			ld	hl,#s_empty
			jp	print

; Draws the entry in BUF if V_K is on this page.
draw_entry:		ld	l,V_K(iy)
			ld	h,V_K+1(iy)
			ld	e,V_PAGE(iy)
			ld	d,V_PAGE+1(iy)
			or	a
			sbc	hl,de
			ret	c
			ld	a,h
			or	a
			ret	nz
			ld	a,l
			cp	#ROWS
			ret	nc
			add	a,#TOP
			ld	V_ROW(iy),a
			ld	l,a
			ld	h,#3
			call	TXT_SET_CURSOR
			call	is_folder
			jr	nz,1$
			call	bufp
			ld	bc,#4
			add	hl,bc
			call	print
			ld	a,#'/
			jp	TXT_OUTPUT
1$:			call	name_hl
			call	print			; HL: the size after the name
			push	hl
			ld	l,V_ROW(iy)
			ld	h,#SIZECOL
			call	TXT_SET_CURSOR
			pop	hl
			jp	print

mark:			ld	c,#'>
			jr	mark_c
unmark:			ld	c,#0x20
mark_c:			ld	a,V_SEL(iy)
			add	a,#TOP
			ld	l,a
			ld	h,#1
			call	TXT_SET_CURSOR
			ld	a,c
			jp	TXT_OUTPUT

; Shows HL on row 24.
message:		push	hl
			ld	hl,#0x0118
			call	TXT_SET_CURSOR
			pop	hl
			jp	print

; ---- the folder ---------------------------------------------------------------
; Goes through the folder, folders first, then files. V_WMODE:
;   0 draws the entries of this page
;   1 stops at entry V_TGT with it in BUF, carry set
;   2 looks for a disc's loader (guess)
; Sets V_TOTAL when it reaches the end (carry clear).
walk:			xor	a
			ld	V_K(iy),a
			ld	V_K+1(iy),a
			ld	V_PASS(iy),a
w_pass:			ld	hl,#s_none
			ld	de,#C_DIRSETARGS
			call	cmd_str
w_next:			call	readdir
			ld	a,BUF(iy)
			cp	#2
			jr	z,w_endpass
			call	is_folder
			ld	a,V_PASS(iy)
			jr	z,1$
			or	a			; a file: only in pass 1
			jr	z,w_next
			jr	w_take
1$:			or	a			; a folder: only in pass 0
			jr	nz,w_next
w_take:			ld	a,V_WMODE(iy)
			or	a
			jr	nz,1$
			call	draw_entry
			jr	w_inc
1$:			dec	a
			jr	nz,2$
			ld	l,V_K(iy)
			ld	h,V_K+1(iy)
			ld	e,V_TGT(iy)
			ld	d,V_TGT+1(iy)
			or	a
			sbc	hl,de
			jr	nz,w_inc
			scf
			ret
2$:			call	guess_one
w_inc:			inc	V_K(iy)
			jr	nz,w_next
			inc	V_K+1(iy)
			jr	w_next
w_endpass:		ld	a,V_PASS(iy)
			or	a
			jr	nz,1$
			inc	V_PASS(iy)
			jr	w_pass
1$:			ld	a,V_K(iy)
			ld	V_TOTAL(iy),a
			ld	a,V_K+1(iy)
			ld	V_TOTAL+1(iy),a
			or	a
			ret

; Z if the entry in BUF is a folder (C_READDIR puts '>' before its name).
is_folder:		ld	a,BUF+3(iy)
			cp	#'>
			ret

; HL = the name in BUF.
name_hl:		call	bufp
			ld	bc,#3
			add	hl,bc
			ret

; HL = BUF.
bufp:			push	iy
			pop	hl
			ld	bc,#BUF
			add	hl,bc
			ret

; ---- discs ------------------------------------------------------------------
; Changes into the disc in BUF and selects its likely loader.
; HL = that entry, or 0xFFFF.
open_disc:		call	name_hl
			call	cd_hl
			ld	hl,#0xFFFF
			ret	nc
			xor	a
			ld	V_BEST(iy),a
			ld	V_NBAS(iy),a
			ld	V_NBIN(iy),a
			ld	V_NFIL(iy),a
			ld	V_WMODE(iy),#2
			call	walk
			; the web interface's order: DISC, DISK, a menu name, the only
			; .BAS, the only .BIN, the only file
			ld	a,V_BEST(iy)
			or	a
			jr	z,1$
			ld	l,V_GUESS(iy)
			ld	h,V_GUESS+1(iy)
			jr	5$
1$:			ld	a,V_NBAS(iy)
			dec	a
			jr	nz,2$
			ld	l,V_IBAS(iy)
			ld	h,V_IBAS+1(iy)
			jr	5$
2$:			ld	a,V_NBIN(iy)
			dec	a
			jr	nz,3$
			ld	l,V_IBIN(iy)
			ld	h,V_IBIN+1(iy)
			jr	5$
3$:			ld	a,V_NFIL(iy)
			dec	a
			jr	nz,4$
			ld	l,V_IFIL(iy)
			ld	h,V_IFIL+1(iy)
			jr	5$
4$:			call	go_top
			ld	hl,#0xFFFF
			ret
5$:			push	hl
			call	select_hl
			pop	hl
			ret

; Notes the file in BUF (entry V_K) for open_disc.
guess_one:		call	is_folder
			ret	z
			call	name_hl
			push	hl
			call	find_ext
			ld	de,#ext_skip
			call	in_list
			jr	nz,1$
			pop	hl			; not a program
			ret
1$:			ld	c,#0
			ld	a,(hl)
			or	a
			jr	z,2$
			ld	de,#ext_bas
			call	word_eq
			ld	c,#1
			jr	z,2$
			ld	de,#ext_bin
			call	word_eq
			ld	c,#2
			jr	z,2$
			ld	c,#3
2$:			ld	V_RANK(iy),c
			ld	a,V_K(iy)
			ld	V_IFIL(iy),a
			ld	a,V_K+1(iy)
			ld	V_IFIL+1(iy),a
			inc	V_NFIL(iy)
			ld	a,c
			cp	#1
			jr	nz,3$
			inc	V_NBAS(iy)
			ld	a,V_K(iy)
			ld	V_IBAS(iy),a
			ld	a,V_K+1(iy)
			ld	V_IBAS+1(iy),a
3$:			ld	a,c
			cp	#2
			jr	nz,4$
			inc	V_NBIN(iy)
			ld	a,V_K(iy)
			ld	V_IBIN(iy),a
			ld	a,V_K+1(iy)
			ld	V_IBIN+1(iy),a
4$:			pop	hl			; the name
			ld	a,c
			cp	#3
			ret	nc
			ld	de,#names_loader
			ld	b,#200
			call	match_list
			ld	de,#names_menu
			ld	b,#100
			jp	match_list

; HL = name, DE = word list, B = score of its first word (each next one 4
; less). A better score than V_BEST makes V_K the guess.
match_list:		ld	a,(de)
			or	a
			ret	z
			call	word_eq
			jr	nz,2$
			ld	a,b
			sub	V_RANK(iy)
			cp	V_BEST(iy)
			jr	c,2$
			jr	z,2$
			ld	V_BEST(iy),a
			ld	a,V_K(iy)
			ld	V_GUESS(iy),a
			ld	a,V_K+1(iy)
			ld	V_GUESS+1(iy),a
2$:			ld	a,(de)			; to the next word
			inc	de
			or	a
			jr	nz,2$
			ld	a,b
			sub	#4
			ld	b,a
			jr	match_list

; Z if HL's word (up to '.', ' ' or the end) is in the list DE.
in_list:		ld	a,(de)
			or	a
			jr	z,2$
			call	word_eq
			ret	z
1$:			ld	a,(de)
			inc	de
			or	a
			jr	nz,1$
			jr	in_list
2$:			inc	a			; NZ
			ret

; Z if HL's word, in any case, is the word at DE (upper case, ends with 0).
; HL is kept, DE ends inside the word. Uses A, C.
word_eq:		push	hl
1$:			ld	a,(de)
			or	a
			jr	z,2$
			ld	c,a
			ld	a,(hl)
			call	upper
			cp	c
			jr	nz,3$
			inc	hl
			inc	de
			jr	1$
2$:			ld	a,(hl)
			or	a
			jr	z,3$
			cp	#'.
			jr	z,3$
			cp	#0x20
3$:			pop	hl
			ret

upper:			cp	#'a
			ret	c
			cp	#'z+1
			ret	nc
			sub	#32
			ret

; HL = name -> HL = after its last '.', or its end.
find_ext:		ld	de,#0
1$:			ld	a,(hl)
			or	a
			jr	z,2$
			inc	hl
			cp	#'.
			jr	nz,1$
			ld	d,h
			ld	e,l
			jr	1$
2$:			ld	a,d
			or	e
			ret	z
			ex	de,hl
			ret

; A = 1 for a .DSK in BUF, 2 for a .CPR, else 0.
classify:		call	name_hl
			call	find_ext
			ld	a,(hl)
			or	a
			ret	z
			ld	de,#ext_dsk
			call	word_eq
			ld	a,#1
			ret	z
			ld	de,#ext_cpr
			call	word_eq
			ld	a,#2
			ret	z
			xor	a
			ret

; ---- M4 commands --------------------------------------------------------------
; C_CD to HL; carry if the M4 changed there.
cd_hl:			ld	de,#C_CD
			call	cmd_str
			call	fetch
			ld	a,BUF+3(iy)
			cp	#0xFF
			scf
			ret	nz
			ld	hl,#s_nocd
			call	message
			or	a
			ret

; Command DE without data.
cmd0:			ld	bc,#DATAPORT
			ld	a,#2
			out	(c),a
			out	(c),e
			out	(c),d
			ld	bc,#ACKPORT
			out	(c),c
			ret

; Command DE with the string HL (sent with its 0).
cmd_str:		push	hl
			ld	c,#0
1$:			ld	a,(hl)
			or	a
			jr	z,2$
			inc	hl
			inc	c
			jr	1$
2$:			pop	hl
			ld	a,c
			add	a,#3
			ld	bc,#DATAPORT
			out	(c),a
			out	(c),e
			out	(c),d
3$:			ld	a,(hl)
			out	(c),a
			inc	hl
			or	a
			jr	nz,3$
			ld	bc,#ACKPORT
			out	(c),c
			ret

; Next folder entry into BUF.
readdir:		call	readdir_send
			jp	fetch
readdir_send:		ld	bc,#DATAPORT
			ld	a,#3
			out	(c),a
			ld	a,#<C_READDIR
			out	(c),a
			ld	a,#>C_READDIR
			out	(c),a
			ld	a,#NAMELEN
			out	(c),a
			ld	bc,#ACKPORT
			out	(c),c
			ret
; The M4's answer into BUF, through the stub.
fetch:			call	bufp
			ex	de,hl
			push	iy
			pop	hl
			ld	bc,#STUB
			add	hl,bc
			jp	(hl)

; Copied to the workspace: DE = where to copy the answer to.
; After KL ROM RESTORE the M4 doesn't always serve this ROM again at once:
; returning then ran the M4 ROM's code at the return address (its |VERSION
; at 0xC060). So the stub checks a byte of this ROM's header before it
; returns, and selects this ROM again itself until it is there.
stub_src:		push	de
stub_m4 = . + 1
			ld	c,#0			; the M4 ROM (patched)
			call	KL_ROM_SELECT		; BC = the previous ROM state
			pop	de
			push	bc
			ld	hl,#M4_RESPONSE
			ld	bc,#BUFLEN
			ldir
			pop	bc
			call	KL_ROM_RESTORE
stub_check:		ld	a,(0xC004)		; this ROM's name table, low byte
			cp	#<rsx_names
			ret	z
stub_rom = . + 1
			ld	bc,#0xDF00		; this ROM (patched)
			out	(c),c
			jr	stub_check
stub_end:

; ---- text -------------------------------------------------------------------
print:			ld	a,(hl)
			inc	hl
			or	a
			ret	z
			call	TXT_OUTPUT
			jr	print

find_name:		.ascis	"CTRUP"			; one of the M4 ROM's commands
find_name_end:

s_signon:		.ascii	" M4 Browser 1.0 (|M4)"
			.db	13, 10, 13, 10, 0
s_title:		.asciz	" M4 Browser "
s_help:			.asciz	"Cursor keys: move   ENTER: open/run   S: start disc   DEL: up   ESC: quit"
s_nom4:			.ascii	"M4 ROM not found."
			.db	13, 10, 0
s_empty:		.asciz	"(empty)"
s_nocd:			.asciz	"Can't open that."
s_flash:		.asciz	"Writing the cartridge to the flash..."
s_dotdot:		.asciz	".."
s_none:			.db	0

ext_dsk:		.asciz	"DSK"
ext_cpr:		.asciz	"CPR"
ext_bas:		.asciz	"BAS"
ext_bin:		.asciz	"BIN"
ext_skip:		.asciz	"$$$"
			.asciz	"BAK"
			.asciz	"SUB"
			.asciz	"COM"
			.asciz	"SYS"
			.db	0
names_loader:		.asciz	"DISC"
			.asciz	"DISK"
			.db	0
names_menu:		.asciz	"MENU"
			.asciz	"START"
			.asciz	"RUN"
			.asciz	"LOADER"
			.asciz	"BOOT"
			.asciz	"GO"
			.db	0
