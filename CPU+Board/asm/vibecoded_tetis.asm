# ============================================================================
#  TETRIS for CPU+Board (RV32IM, single cycle)
#
#  TO RUN: open CPU+Board in the game, paste this into its program, and run it.
#          Reset the board before every run: the program assumes that the screen
#          cursor starts in the top left corner.
#
#  KEYS:   A D move      W rotate right   Q or Z rotate left   S soft drop
#          SPACE drop    C hold           P pause              R restart
#          (the arrow keys work too)
#
#  TOO FAST OR TOO SLOW? Find BASE_DELAY (in set_delay) and change the 300 there.
#          Bigger = slower. One text row takes about 200 ticks, so 300 means a level 1
#          piece falls one cell every 60,000 ticks or so.
#
#  HOW IT WORKS
#  * A store to the UART prints at the cursor, and the cursor only ever moves one
#    cell forward (wrapping after 96 x 40). So the main loop redraws the screen
#    forever, one text row at a time, and between two rows it reads one key and
#    runs the game.
#  * The board has no timer. Every row takes about the same number of
#    instructions, and one instruction is one tick, so the game counts rows.
#  * A cell of the playing field is 4 characters wide and 2 rows high. The grid
#    stores, for each cell, the ADDRESS OF THE CODE that prints it (cell_* below).
#  * Everything, stack included, is inside the program image. All addresses are
#    PC-relative, so it doesn't matter where in memory the program is loaded.
# ============================================================================

# Only instructions from spec.isa are used. Constants are written as numbers, with
# their name in the comment.
#
# REGISTERS that never change: tp = UART (0x10000000), gp = vars, sp = stack, and
# the characters of the playing field: s0 SPACE, s1 FULL, s2 DARK, s3 MEDIUM, s4 TL, s5 HORIZ, s6 TR,
#   s7 BL, s8 BR, s9 UPPER, s10 LOWER, s11 DOT, a5 WALL, a6 LBRACK, a7 RBRACK
# Everything else (t0-t6, a0-a4) is scratch.
#
# VARIABLES (offset from gp):
#   0 ROW, 4 STATE, 8 MESSAGE, 12 PIECE, 16 ROT, 20 PX, 24 PY
#   28 GHOST_Y, 32 NEXT, 36 HOLD, 40 HELD, 44 SCORE, 48 LINES, 52 LEVEL
#   56 BEST, 60 TIMER, 64 DELAY, 68 SEED, 72 BAG_POS, 76 EMPTY, 80 BAG
#   96 PREVIEW, 160 GRID
# STATE: 0 title, 1 playing, 2 paused, 3 game over. PIECE: 0-6 = I O T S Z J L

# ============================================================================
#  Start
# ============================================================================
start:
    la gp, vars
    la sp, stack_top
    li tp, 0x10000000           # UART
    li s0, 0x20                 # SPACE
    li s1, 0xDB                 # FULL
    li s2, 0xB2                 # DARK
    li s3, 0xB1                 # MEDIUM
    li s4, 0xC9                 # TL
    li s5, 0xCD                 # HORIZ
    li s6, 0xBB                 # TR
    li s7, 0xC8                 # BL
    li s8, 0xBC                 # BR
    li s9, 0xDF                 # UPPER
    li s10, 0xDC                # LOWER
    li s11, 0xFA                # DOT
    li a5, 0xBA                 # WALL
    li a6, 0x5B                 # LBRACK
    li a7, 0x5D                 # RBRACK

# ---------- Build the tables ----------
# spec.isa has no data directives, so the tables at the end of the file start out as
# nops and are filled in here, 4 bytes at a time.
    la a1, shapes
    li t0, 0x13121110
    sw t0, 0(a1)
    li t0, 0x32221202
    sw t0, 4(a1)
    li t0, 0x23222120
    sw t0, 8(a1)
    li t0, 0x31211101
    sw t0, 12(a1)
    li t0, 0x12110201
    sw t0, 16(a1)
    sw t0, 20(a1)
    sw t0, 24(a1)
    sw t0, 28(a1)
    li t0, 0x12111001
    sw t0, 32(a1)
    li t0, 0x21121101
    sw t0, 36(a1)
    li t0, 0x21121110
    sw t0, 40(a1)
    li t0, 0x21111001
    sw t0, 44(a1)
    li t0, 0x11100201
    sw t0, 48(a1)
    li t0, 0x22121101
    sw t0, 52(a1)
    li t0, 0x21201211
    sw t0, 56(a1)
    li t0, 0x21111000
    sw t0, 60(a1)
    li t0, 0x12110100
    sw t0, 64(a1)
    li t0, 0x21121102
    sw t0, 68(a1)
    li t0, 0x22211110
    sw t0, 72(a1)
    li t0, 0x20111001
    sw t0, 76(a1)
    li t0, 0x12111000
    sw t0, 80(a1)
    li t0, 0x21110201
    sw t0, 84(a1)
    li t0, 0x22121110
    sw t0, 88(a1)
    li t0, 0x21201101
    sw t0, 92(a1)
    li t0, 0x12111002
    sw t0, 96(a1)
    li t0, 0x22211101
    sw t0, 100(a1)
    li t0, 0x20121110
    sw t0, 104(a1)
    li t0, 0x21110100
    sw t0, 108(a1)
    la a1, kicks
    li t0, 0x00FF0000
    sw t0, 0(a1)
    li t0, 0xFF000001
    sw t0, 4(a1)
    li t0, 0xFF01FFFF
    sw t0, 8(a1)
    li t0, 0x000200FE
    sw t0, 12(a1)
    la a1, row_points
    li t0, 0x00640000
    sw t0, 0(a1)
    li t0, 0x01F4012C
    sw t0, 4(a1)
    li t0, 0x00000320
    sw t0, 8(a1)
    la a1, speeds
    li t0, 0x252D3640
    sw t0, 0(a1)
    li t0, 0x1115191E
    sw t0, 4(a1)
    li t0, 0x080A0C0E
    sw t0, 8(a1)
    li t0, 0x00050607
    sw t0, 12(a1)
    la a1, arrow_keys
    li t0, 0x73647700
    sw t0, 0(a1)
    li t0, 0x00000061
    sw t0, 4(a1)
    la a1, left_rows
    li t0, 0x01000000
    sw t0, 0(a1)
    li t0, 0x00000302
    sw t0, 4(a1)
    li t0, 0x05040000
    sw t0, 8(a1)
    li t0, 0x07060000
    sw t0, 12(a1)
    li t0, 0x09080000
    sw t0, 16(a1)
    li t0, 0x0B0A0000
    sw t0, 20(a1)
    li t0, 0x00000000
    sw t0, 24(a1)
    sw t0, 28(a1)
    sw t0, 32(a1)
    sw t0, 36(a1)
    la a1, right_rows
    li t0, 0x0C000000
    sw t0, 0(a1)
    li t0, 0x82818000
    sw t0, 4(a1)
    li t0, 0x00000083
    sw t0, 8(a1)
    li t0, 0x8584000D
    sw t0, 12(a1)
    li t0, 0x00008786
    sw t0, 16(a1)
    li t0, 0x000E0000
    sw t0, 20(a1)
    li t0, 0x1211100F
    sw t0, 24(a1)
    li t0, 0x16151413
    sw t0, 28(a1)
    li t0, 0x00001700
    sw t0, 32(a1)
    li t0, 0x00000000
    sw t0, 36(a1)
    la a1, texts
    li t0, 0x20202020      # "    "
    sw t0, 0(a1)
    sw t0, 4(a1)
    li t0, 0x20452054      # "T E "
    sw t0, 8(a1)
    li t0, 0x20522054      # "T R "
    sw t0, 12(a1)
    li t0, 0x20532049      # "I S "
    sw t0, 16(a1)
    li t0, 0x20202020      # "    "
    sw t0, 20(a1)
    sw t0, 24(a1)
    sw t0, 28(a1)
    sw t0, 32(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 36(a1)
    sw t0, 40(a1)
    li t0, 0x20CDCDCD      # "... "
    sw t0, 44(a1)
    li t0, 0x20202020      # "    "
    sw t0, 48(a1)
    sw t0, 52(a1)
    sw t0, 56(a1)
    li t0, 0x6F662020      # "  fo"
    sw t0, 60(a1)
    li t0, 0x68742072      # "r th"
    sw t0, 64(a1)
    li t0, 0x56522065      # "e RV"
    sw t0, 68(a1)
    li t0, 0x4D493233      # "32IM"
    sw t0, 72(a1)
    li t0, 0x20202041      # "A   "
    sw t0, 76(a1)
    li t0, 0x20202020      # "    "
    sw t0, 80(a1)
    sw t0, 84(a1)
    li t0, 0x524F4353      # "SCOR"
    sw t0, 88(a1)
    li t0, 0x20202045      # "E   "
    sw t0, 92(a1)
    li t0, 0x20202020      # "    "
    sw t0, 96(a1)
    sw t0, 100(a1)
    sw t0, 104(a1)
    sw t0, 108(a1)
    sw t0, 112(a1)
    li t0, 0x30303030      # "0000"
    sw t0, 116(a1)
    li t0, 0x20303030      # "000 "
    sw t0, 120(a1)
    li t0, 0x20202020      # "    "
    sw t0, 124(a1)
    sw t0, 128(a1)
    sw t0, 132(a1)
    sw t0, 136(a1)
    sw t0, 140(a1)
    li t0, 0x454E494C      # "LINE"
    sw t0, 144(a1)
    li t0, 0x20202053      # "S   "
    sw t0, 148(a1)
    li t0, 0x20202020      # "    "
    sw t0, 152(a1)
    sw t0, 156(a1)
    sw t0, 160(a1)
    sw t0, 164(a1)
    sw t0, 168(a1)
    li t0, 0x30303030      # "0000"
    sw t0, 172(a1)
    li t0, 0x20202020      # "    "
    sw t0, 176(a1)
    sw t0, 180(a1)
    sw t0, 184(a1)
    sw t0, 188(a1)
    sw t0, 192(a1)
    sw t0, 196(a1)
    li t0, 0x4556454C      # "LEVE"
    sw t0, 200(a1)
    li t0, 0x2020204C      # "L   "
    sw t0, 204(a1)
    li t0, 0x20202020      # "    "
    sw t0, 208(a1)
    sw t0, 212(a1)
    sw t0, 216(a1)
    sw t0, 220(a1)
    sw t0, 224(a1)
    li t0, 0x20203130      # "01  "
    sw t0, 228(a1)
    li t0, 0x20202020      # "    "
    sw t0, 232(a1)
    sw t0, 236(a1)
    sw t0, 240(a1)
    sw t0, 244(a1)
    sw t0, 248(a1)
    sw t0, 252(a1)
    li t0, 0x54534542      # "BEST"
    sw t0, 256(a1)
    li t0, 0x20202020      # "    "
    sw t0, 260(a1)
    sw t0, 264(a1)
    sw t0, 268(a1)
    sw t0, 272(a1)
    sw t0, 276(a1)
    sw t0, 280(a1)
    li t0, 0x30303030      # "0000"
    sw t0, 284(a1)
    li t0, 0x20303030      # "000 "
    sw t0, 288(a1)
    li t0, 0x20202020      # "    "
    sw t0, 292(a1)
    sw t0, 296(a1)
    sw t0, 300(a1)
    sw t0, 304(a1)
    sw t0, 308(a1)
    li t0, 0x58454E20      # " NEX"
    sw t0, 312(a1)
    li t0, 0x20202054      # "T   "
    sw t0, 316(a1)
    li t0, 0x20202020      # "    "
    sw t0, 320(a1)
    sw t0, 324(a1)
    sw t0, 328(a1)
    sw t0, 332(a1)
    sw t0, 336(a1)
    li t0, 0x4C4F4820      # " HOL"
    sw t0, 340(a1)
    li t0, 0x20202044      # "D   "
    sw t0, 344(a1)
    li t0, 0x20202020      # "    "
    sw t0, 348(a1)
    sw t0, 352(a1)
    sw t0, 356(a1)
    sw t0, 360(a1)
    sw t0, 364(a1)
    li t0, 0x544E4F43      # "CONT"
    sw t0, 368(a1)
    li t0, 0x534C4F52      # "ROLS"
    sw t0, 372(a1)
    li t0, 0x20202020      # "    "
    sw t0, 376(a1)
    sw t0, 380(a1)
    sw t0, 384(a1)
    sw t0, 388(a1)
    sw t0, 392(a1)
    li t0, 0x20442041      # "A D "
    sw t0, 396(a1)
    li t0, 0x6D202020      # "   m"
    sw t0, 400(a1)
    li t0, 0x2065766F      # "ove "
    sw t0, 404(a1)
    li t0, 0x20202020      # "    "
    sw t0, 408(a1)
    sw t0, 412(a1)
    sw t0, 416(a1)
    sw t0, 420(a1)
    li t0, 0x20202057      # "W   "
    sw t0, 424(a1)
    li t0, 0x72202020      # "   r"
    sw t0, 428(a1)
    li t0, 0x7461746F      # "otat"
    sw t0, 432(a1)
    li t0, 0x69722065      # "e ri"
    sw t0, 436(a1)
    li t0, 0x20746867      # "ght "
    sw t0, 440(a1)
    li t0, 0x20202020      # "    "
    sw t0, 444(a1)
    sw t0, 448(a1)
    li t0, 0x20202051      # "Q   "
    sw t0, 452(a1)
    li t0, 0x72202020      # "   r"
    sw t0, 456(a1)
    li t0, 0x7461746F      # "otat"
    sw t0, 460(a1)
    li t0, 0x656C2065      # "e le"
    sw t0, 464(a1)
    li t0, 0x20207466      # "ft  "
    sw t0, 468(a1)
    li t0, 0x20202020      # "    "
    sw t0, 472(a1)
    sw t0, 476(a1)
    li t0, 0x20202053      # "S   "
    sw t0, 480(a1)
    li t0, 0x73202020      # "   s"
    sw t0, 484(a1)
    li t0, 0x2074666F      # "oft "
    sw t0, 488(a1)
    li t0, 0x706F7264      # "drop"
    sw t0, 492(a1)
    li t0, 0x20202020      # "    "
    sw t0, 496(a1)
    sw t0, 500(a1)
    sw t0, 504(a1)
    li t0, 0x43415053      # "SPAC"
    sw t0, 508(a1)
    li t0, 0x68202045      # "E  h"
    sw t0, 512(a1)
    li t0, 0x20647261      # "ard "
    sw t0, 516(a1)
    li t0, 0x706F7264      # "drop"
    sw t0, 520(a1)
    li t0, 0x20202020      # "    "
    sw t0, 524(a1)
    sw t0, 528(a1)
    sw t0, 532(a1)
    li t0, 0x20202043      # "C   "
    sw t0, 536(a1)
    li t0, 0x68202020      # "   h"
    sw t0, 540(a1)
    li t0, 0x20646C6F      # "old "
    sw t0, 544(a1)
    li t0, 0x20202020      # "    "
    sw t0, 548(a1)
    sw t0, 552(a1)
    sw t0, 556(a1)
    sw t0, 560(a1)
    li t0, 0x20202050      # "P   "
    sw t0, 564(a1)
    li t0, 0x70202020      # "   p"
    sw t0, 568(a1)
    li t0, 0x65737561      # "ause"
    sw t0, 572(a1)
    li t0, 0x20202020      # "    "
    sw t0, 576(a1)
    sw t0, 580(a1)
    sw t0, 584(a1)
    sw t0, 588(a1)
    li t0, 0x20202052      # "R   "
    sw t0, 592(a1)
    li t0, 0x72202020      # "   r"
    sw t0, 596(a1)
    li t0, 0x61747365      # "esta"
    sw t0, 600(a1)
    li t0, 0x20207472      # "rt  "
    sw t0, 604(a1)
    li t0, 0x20202020      # "    "
    sw t0, 608(a1)
    sw t0, 612(a1)
    sw t0, 616(a1)
    li t0, 0x7520726F      # "or u"
    sw t0, 620(a1)
    li t0, 0x74206573      # "se t"
    sw t0, 624(a1)
    li t0, 0x61206568      # "he a"
    sw t0, 628(a1)
    li t0, 0x776F7272      # "rrow"
    sw t0, 632(a1)
    li t0, 0x79656B20      # " key"
    sw t0, 636(a1)
    li t0, 0x20202073      # "s   "
    sw t0, 640(a1)
    la a1, msg_title
    li t0, 0xCDC92020      # "  .."
    sw t0, 0(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 4(a1)
    sw t0, 8(a1)
    sw t0, 12(a1)
    sw t0, 16(a1)
    sw t0, 20(a1)
    sw t0, 24(a1)
    sw t0, 28(a1)
    sw t0, 32(a1)
    li t0, 0x2020BBCD      # "..  "
    sw t0, 36(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 40(a1)
    li t0, 0x20202020      # "    "
    sw t0, 44(a1)
    sw t0, 48(a1)
    sw t0, 52(a1)
    sw t0, 56(a1)
    sw t0, 60(a1)
    sw t0, 64(a1)
    sw t0, 68(a1)
    sw t0, 72(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 76(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 80(a1)
    li t0, 0x20202020      # "    "
    sw t0, 84(a1)
    li t0, 0x52502020      # "  PR"
    sw t0, 88(a1)
    li t0, 0x20535345      # "ESS "
    sw t0, 92(a1)
    li t0, 0x43415053      # "SPAC"
    sw t0, 96(a1)
    li t0, 0x4F542045      # "E TO"
    sw t0, 100(a1)
    li t0, 0x41545320      # " STA"
    sw t0, 104(a1)
    li t0, 0x20205452      # "RT  "
    sw t0, 108(a1)
    li t0, 0x20202020      # "    "
    sw t0, 112(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 116(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 120(a1)
    li t0, 0x20202020      # "    "
    sw t0, 124(a1)
    sw t0, 128(a1)
    sw t0, 132(a1)
    sw t0, 136(a1)
    sw t0, 140(a1)
    sw t0, 144(a1)
    sw t0, 148(a1)
    sw t0, 152(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 156(a1)
    li t0, 0xCDC82020      # "  .."
    sw t0, 160(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 164(a1)
    sw t0, 168(a1)
    sw t0, 172(a1)
    sw t0, 176(a1)
    sw t0, 180(a1)
    sw t0, 184(a1)
    sw t0, 188(a1)
    sw t0, 192(a1)
    li t0, 0x2020BCCD      # "..  "
    sw t0, 196(a1)
    la a1, msg_pause
    li t0, 0xCDC92020      # "  .."
    sw t0, 0(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 4(a1)
    sw t0, 8(a1)
    sw t0, 12(a1)
    sw t0, 16(a1)
    sw t0, 20(a1)
    sw t0, 24(a1)
    sw t0, 28(a1)
    sw t0, 32(a1)
    li t0, 0x2020BBCD      # "..  "
    sw t0, 36(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 40(a1)
    li t0, 0x20202020      # "    "
    sw t0, 44(a1)
    sw t0, 48(a1)
    sw t0, 52(a1)
    sw t0, 56(a1)
    sw t0, 60(a1)
    sw t0, 64(a1)
    sw t0, 68(a1)
    sw t0, 72(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 76(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 80(a1)
    li t0, 0x50202020      # "   P"
    sw t0, 84(a1)
    li t0, 0x45535541      # "AUSE"
    sw t0, 88(a1)
    li t0, 0x202D2044      # "D - "
    sw t0, 92(a1)
    li t0, 0x53455250      # "PRES"
    sw t0, 96(a1)
    li t0, 0x20502053      # "S P "
    sw t0, 100(a1)
    li t0, 0x52204F54      # "TO R"
    sw t0, 104(a1)
    li t0, 0x4D555345      # "ESUM"
    sw t0, 108(a1)
    li t0, 0x20202045      # "E   "
    sw t0, 112(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 116(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 120(a1)
    li t0, 0x20202020      # "    "
    sw t0, 124(a1)
    sw t0, 128(a1)
    sw t0, 132(a1)
    sw t0, 136(a1)
    sw t0, 140(a1)
    sw t0, 144(a1)
    sw t0, 148(a1)
    sw t0, 152(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 156(a1)
    li t0, 0xCDC82020      # "  .."
    sw t0, 160(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 164(a1)
    sw t0, 168(a1)
    sw t0, 172(a1)
    sw t0, 176(a1)
    sw t0, 180(a1)
    sw t0, 184(a1)
    sw t0, 188(a1)
    sw t0, 192(a1)
    li t0, 0x2020BCCD      # "..  "
    sw t0, 196(a1)
    la a1, msg_over
    li t0, 0xCDC92020      # "  .."
    sw t0, 0(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 4(a1)
    sw t0, 8(a1)
    sw t0, 12(a1)
    sw t0, 16(a1)
    sw t0, 20(a1)
    sw t0, 24(a1)
    sw t0, 28(a1)
    sw t0, 32(a1)
    li t0, 0x2020BBCD      # "..  "
    sw t0, 36(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 40(a1)
    li t0, 0x20202020      # "    "
    sw t0, 44(a1)
    li t0, 0x47202020      # "   G"
    sw t0, 48(a1)
    li t0, 0x4D204120      # " A M"
    sw t0, 52(a1)
    li t0, 0x20204520      # " E  "
    sw t0, 56(a1)
    li t0, 0x56204F20      # " O V"
    sw t0, 60(a1)
    li t0, 0x52204520      # " E R"
    sw t0, 64(a1)
    li t0, 0x20202020      # "    "
    sw t0, 68(a1)
    sw t0, 72(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 76(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 80(a1)
    li t0, 0x20202020      # "    "
    sw t0, 84(a1)
    sw t0, 88(a1)
    sw t0, 92(a1)
    sw t0, 96(a1)
    sw t0, 100(a1)
    sw t0, 104(a1)
    sw t0, 108(a1)
    sw t0, 112(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 116(a1)
    li t0, 0x20BA2020      # "  . "
    sw t0, 120(a1)
    li t0, 0x50202020      # "   P"
    sw t0, 124(a1)
    li t0, 0x53534552      # "RESS"
    sw t0, 128(a1)
    li t0, 0x41505320      # " SPA"
    sw t0, 132(a1)
    li t0, 0x54204543      # "CE T"
    sw t0, 136(a1)
    li t0, 0x4C50204F      # "O PL"
    sw t0, 140(a1)
    li t0, 0x41205941      # "AY A"
    sw t0, 144(a1)
    li t0, 0x4E494147      # "GAIN"
    sw t0, 148(a1)
    li t0, 0x20202020      # "    "
    sw t0, 152(a1)
    li t0, 0x2020BA20      # " .  "
    sw t0, 156(a1)
    li t0, 0xCDC82020      # "  .."
    sw t0, 160(a1)
    li t0, 0xCDCDCDCD      # "...."
    sw t0, 164(a1)
    sw t0, 168(a1)
    sw t0, 172(a1)
    sw t0, 176(a1)
    sw t0, 180(a1)
    sw t0, 184(a1)
    sw t0, 188(a1)
    sw t0, 192(a1)
    li t0, 0x2020BCCD      # "..  "
    sw t0, 196(a1)
    mv t1, gp                   # all variables start at 0
    la t2, stack_top
clear_vars:
    sw x0, (t1)
    addi t1, t1, 4
    bne t1, t2, clear_vars

    la t0, cell_empty
    sw t0, 76(gp)               # EMPTY
    jal clear_grid
    li a0, -1
    li a1, 0
    jal draw_preview            # blank NEXT box
    li a0, -1
    li a1, 32
    jal draw_preview            # blank HOLD box
    la t0, msg_title
    sw t0, 8(gp)                # MESSAGE: STATE is already ST_TITLE

# ============================================================================
#  Main loop: draw one text row, read one key, advance the clock
# ============================================================================
main_loop:
    lw a0, 0(gp)                # ROW

    la a1, left_rows            # columns 0-26
    jal draw_panel
    sb a5, (tp)                 # WALL

    # The field, columns 28-67: a message box line, or 10 cells
    lw t1, 8(gp)                # MESSAGE
    beqz t1, field_cells
    addi t2, a0, -17            # MSG_ABOVE
    li t3, 5                    # MSG_ROWS
    bgeu t2, t3, field_cells    # unsigned, so rows above the box also skip it
    li t3, 40
    mul t2, t2, t3
    add t1, t1, t2
    addi t2, t1, 40
msg_char:
    lbu t0, 0(t1)
    sb t0, (tp)
    lbu t0, 1(t1)
    sb t0, (tp)
    addi t1, t1, 2
    bne t1, t2, msg_char
    j field_done

field_cells:
    srli t1, a0, 1              # two text rows per grid row
    li t2, 40                   # ROW_BYTES
    mul t1, t1, t2
    add t1, t1, gp
    addi t1, t1, 160            # GRID
    andi t2, a0, 1
    bnez t2, field_bottom
    lw t0, 0(t1)
    jalr ra, 0(t0)
    lw t0, 4(t1)
    jalr ra, 0(t0)
    lw t0, 8(t1)
    jalr ra, 0(t0)
    lw t0, 12(t1)
    jalr ra, 0(t0)
    lw t0, 16(t1)
    jalr ra, 0(t0)
    lw t0, 20(t1)
    jalr ra, 0(t0)
    lw t0, 24(t1)
    jalr ra, 0(t0)
    lw t0, 28(t1)
    jalr ra, 0(t0)
    lw t0, 32(t1)
    jalr ra, 0(t0)
    lw t0, 36(t1)
    jalr ra, 0(t0)
    j field_done
field_bottom:
    lw t0, 0(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 4(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 8(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 12(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 16(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 20(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 24(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 28(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 32(t1)
    jalr ra, 20(t0)             # HALF
    lw t0, 36(t1)
    jalr ra, 20(t0)             # HALF
field_done:
    sb a5, (tp)                 # WALL

    la a1, right_rows           # columns 69-95
    jal draw_panel

    addi a0, a0, 1              # next row, 39 wraps to 0
    li t0, 40
    bne a0, t0, row_ok
    li a0, 0
row_ok:
    sw a0, 0(gp)                # ROW

    lbu t0, 5(tp)               # status bit 0: is a key waiting?
    andi t0, t0, 1
    beqz t0, no_key
    lbu a0, 0(tp)               # reading the key also removes it
    jal handle_key
no_key:

    lw t0, 68(gp)               # SEED: time spent waiting makes the pieces random
    addi t0, t0, 1
    sw t0, 68(gp)               # SEED

    lw t0, 4(gp)                # STATE
    li t1, 1                    # ST_PLAY
    bne t0, t1, main_loop
    lw t0, 60(gp)               # TIMER
    addi t0, t0, -1
    sw t0, 60(gp)               # TIMER
    bgtz t0, main_loop
    jal fall
    j main_loop

# ---------- draw_panel: print 27 characters of a side panel ----------
# a0 = text row (kept), a1 = left_rows or right_rows.
# The table has a code per row: 0 = blank, 1-127 = that line of `texts`,
# 128-135 = one row of the NEXT (128-131) or HOLD (132-135) box.
draw_panel:
    add t0, a1, a0
    lbu t0, (t0)
    beqz t0, print_blank
    li t1, 128
    bgeu t0, t1, print_preview
    addi t0, t0, -1
    li t1, 28
    mul t0, t0, t1
    la a1, texts
    add a1, a1, t0
    lbu t0, 0(a1)
    sb t0, (tp)
    lbu t0, 1(a1)
    sb t0, (tp)
    lbu t0, 2(a1)
    sb t0, (tp)
    lbu t0, 3(a1)
    sb t0, (tp)
    lbu t0, 4(a1)
    sb t0, (tp)
    lbu t0, 5(a1)
    sb t0, (tp)
    lbu t0, 6(a1)
    sb t0, (tp)
    lbu t0, 7(a1)
    sb t0, (tp)
    lbu t0, 8(a1)
    sb t0, (tp)
    lbu t0, 9(a1)
    sb t0, (tp)
    lbu t0, 10(a1)
    sb t0, (tp)
    lbu t0, 11(a1)
    sb t0, (tp)
    lbu t0, 12(a1)
    sb t0, (tp)
    lbu t0, 13(a1)
    sb t0, (tp)
    lbu t0, 14(a1)
    sb t0, (tp)
    lbu t0, 15(a1)
    sb t0, (tp)
    lbu t0, 16(a1)
    sb t0, (tp)
    lbu t0, 17(a1)
    sb t0, (tp)
    lbu t0, 18(a1)
    sb t0, (tp)
    lbu t0, 19(a1)
    sb t0, (tp)
    lbu t0, 20(a1)
    sb t0, (tp)
    lbu t0, 21(a1)
    sb t0, (tp)
    lbu t0, 22(a1)
    sb t0, (tp)
    lbu t0, 23(a1)
    sb t0, (tp)
    lbu t0, 24(a1)
    sb t0, (tp)
    lbu t0, 25(a1)
    sb t0, (tp)
    lbu t0, 26(a1)
    sb t0, (tp)
    ret
print_blank:
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    ret
print_preview:
    mv a2, ra                   # the cell code returns through ra
    andi t1, t0, 1
    li t2, 20                   # HALF
    mul t2, t1, t2              # t2 = 0 for the top half, HALF for the bottom
    andi t1, t0, 6
    slli t1, t1, 3              # 16 bytes per row of 4 cells
    add a1, gp, t1
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    lw t0, 96(a1)               # 96 = PREVIEW
    add t0, t0, t2
    jalr ra, 0(t0)
    lw t0, 100(a1)
    add t0, t0, t2
    jalr ra, 0(t0)
    lw t0, 104(a1)
    add t0, t0, t2
    jalr ra, 0(t0)
    lw t0, 108(a1)
    add t0, t0, t2
    jalr ra, 0(t0)
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    jr a2

# ---------- Cell drawing code ----------
# 10 instructions each: 5 for the top half, 5 for the bottom half. The order
# matters: piece p uses number p + 1. They only change ra.
cell_styles:
cell_empty:         # 0: empty cell (a faint dot grid)
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    ret
    sb s11, (tp)                # DOT
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    ret
cell_I:             # 1: I
    sb s4, (tp)                 # TL
    sb s5, (tp)                 # HORIZ
    sb s5, (tp)                 # HORIZ
    sb s6, (tp)                 # TR
    ret
    sb s7, (tp)                 # BL
    sb s5, (tp)                 # HORIZ
    sb s5, (tp)                 # HORIZ
    sb s8, (tp)                 # BR
    ret
cell_O:             # 2: O
    sb s1, (tp)                 # FULL
    sb s9, (tp)                 # UPPER
    sb s9, (tp)                 # UPPER
    sb s1, (tp)                 # FULL
    ret
    sb s1, (tp)                 # FULL
    sb s10, (tp)                # LOWER
    sb s10, (tp)                # LOWER
    sb s1, (tp)                 # FULL
    ret
cell_T:             # 3: T
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    ret
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    sb s2, (tp)                 # DARK
    ret
cell_S:             # 4: S
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    ret
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    sb s3, (tp)                 # MEDIUM
    ret
cell_Z:             # 5: Z
    sb s9, (tp)                 # UPPER
    sb s9, (tp)                 # UPPER
    sb s9, (tp)                 # UPPER
    sb s9, (tp)                 # UPPER
    ret
    sb s10, (tp)                # LOWER
    sb s10, (tp)                # LOWER
    sb s10, (tp)                # LOWER
    sb s10, (tp)                # LOWER
    ret
cell_J:             # 6: J
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    ret
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    ret
cell_L:             # 7: L
    sb s2, (tp)                 # DARK
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s2, (tp)                 # DARK
    ret
    sb s2, (tp)                 # DARK
    sb s1, (tp)                 # FULL
    sb s1, (tp)                 # FULL
    sb s2, (tp)                 # DARK
    ret
cell_ghost:         # 8: landing preview
    sb a6, (tp)                 # LBRACK
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb a7, (tp)                 # RBRACK
    ret
    sb a6, (tp)                 # LBRACK
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb a7, (tp)                 # RBRACK
    ret
cell_blank:         # 9: background of the NEXT/HOLD boxes
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    ret
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    sb s0, (tp)                 # SPACE
    ret

# ============================================================================
#  Keys
# ============================================================================
handle_key:                     # a0 = key
    addi sp, sp, -4
    sw ra, 0(sp)
    lw t0, 68(gp)               # SEED: mix the moment of the key press into the seed
    slli t1, t0, 7
    xor t0, t0, t1
    add t0, t0, a0
    sw t0, 68(gp)               # SEED

    li t0, 5                    # arrow keys are 1-4: turn them into W D S A
    bgeu a0, t0, not_arrow
    la t0, arrow_keys
    add t0, t0, a0
    lbu a0, (t0)
not_arrow:
    li t0, 65
    bltu a0, t0, key_ready
    ori a0, a0, 0x20            # upper case to lower case
key_ready:
    li t0, 114                  # R
    beq a0, t0, key_restart
    lw t1, 4(gp)                # STATE
    li t0, 1                    # ST_PLAY
    beq t1, t0, key_playing
    li t0, 2                    # ST_PAUSE
    beq t1, t0, key_paused

    li t0, 32                   # title or game over: SPACE or ENTER starts
    beq a0, t0, key_restart
    li t0, 13
    beq a0, t0, key_restart
    li t0, 10
    beq a0, t0, key_restart
    j key_done
key_restart:
    jal new_game
    j key_done

key_paused:
    li t0, 112                  # P
    bne a0, t0, key_done
    li t0, 1                    # ST_PLAY
    sw t0, 4(gp)                # STATE
    sw x0, 8(gp)                # MESSAGE
    j key_done

key_playing:
    li t0, 97                   # A
    beq a0, t0, key_left
    li t0, 100                  # D
    beq a0, t0, key_right
    li t0, 119                  # W
    beq a0, t0, key_cw
    li t0, 115                  # S
    beq a0, t0, key_soft
    li t0, 32                   # SPACE
    beq a0, t0, key_hard
    li t0, 113                  # Q
    beq a0, t0, key_ccw
    li t0, 122                  # Z
    beq a0, t0, key_ccw
    li t0, 99                   # C
    beq a0, t0, key_hold
    li t0, 112                  # P
    bne a0, t0, key_done
    li t0, 2                    # ST_PAUSE
    sw t0, 4(gp)                # STATE
    la t0, msg_pause
    sw t0, 8(gp)                # MESSAGE
    j key_done

key_left:
    li a0, -1
    li a1, 0
    jal move
    j key_done
key_right:
    li a0, 1
    li a1, 0
    jal move
    j key_done
key_cw:
    li a0, 1
    jal rotate
    j key_done
key_ccw:
    li a0, 3
    jal rotate
    j key_done

key_soft:
    li a0, 0
    li a1, 1
    jal move
    bnez t0, key_done           # already on the ground
    lw t0, 64(gp)               # DELAY
    sw t0, 60(gp)               # TIMER
    li a0, 1                    # 1 point per cell
    jal add_score
    j key_done

key_hard:
    jal erase_piece
    lw t0, 28(gp)               # GHOST_Y
    lw t1, 24(gp)               # PY
    sw t0, 24(gp)               # PY
    sub a0, t0, t1
    slli a0, a0, 1              # 2 points per cell
    jal add_score
    jal show_piece
    jal lock_piece
    j key_done

key_hold:
    lw t0, 40(gp)               # HELD
    bnez t0, key_done           # only once per piece
    jal erase_piece
    lw a0, 36(gp)               # HOLD
    lw t0, 12(gp)               # PIECE
    sw t0, 36(gp)               # HOLD
    bgez a0, hold_swap
    jal take_next               # nothing held yet: play the next piece
    j hold_drawn
hold_swap:
    jal spawn
hold_drawn:
    li t0, 1
    sw t0, 40(gp)               # HELD
    lw a0, 36(gp)               # HOLD
    li a1, 32
    jal draw_preview
key_done:
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ============================================================================
#  Game rules
# ============================================================================
new_game:
    addi sp, sp, -4
    sw ra, 0(sp)
    jal clear_grid
    sw x0, 44(gp)               # SCORE
    sw x0, 48(gp)               # LINES
    sw x0, 40(gp)               # HELD
    sw x0, 8(gp)                # MESSAGE
    li t0, 1
    sw t0, 52(gp)               # LEVEL
    li t0, 1                    # ST_PLAY
    sw t0, 4(gp)                # STATE
    li t0, 7
    sw t0, 72(gp)               # BAG_POS
    jal set_delay
    li a0, -1
    sw a0, 36(gp)               # HOLD
    li a1, 32
    jal draw_preview
    jal random_piece
    sw a0, 32(gp)               # NEXT
    jal take_next
    jal write_numbers
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- fall: one gravity step ----------
fall:
    addi sp, sp, -4
    sw ra, 0(sp)
    lw t0, 64(gp)               # DELAY
    sw t0, 60(gp)               # TIMER
    li a0, 0
    li a1, 1
    jal move
    beqz t0, fall_done
    jal lock_piece              # it was on the ground for a whole step
fall_done:
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- lock_piece: the piece becomes part of the grid ----------
# It is already painted there, so what's left is full rows, points and a new piece.
lock_piece:
    addi sp, sp, -4
    sw ra, 0(sp)
    jal clear_rows              # a0 = number of rows cleared
    beqz a0, lock_next
    la t0, row_points
    slli t1, a0, 1
    add t0, t0, t1
    lhu t0, (t0)
    lw t1, 52(gp)               # LEVEL
    lw t2, 48(gp)               # LINES
    add t2, t2, a0
    sw t2, 48(gp)               # LINES
    mul a0, t0, t1              # points x level (the level before this clear)
    li t3, 10
    divu t2, t2, t3
    addi t2, t2, 1
    sw t2, 52(gp)               # LEVEL: one level per 10 lines
    jal add_score
    jal set_delay
lock_next:
    sw x0, 40(gp)               # HELD
    jal take_next
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- clear_rows: remove full rows. Returns a0 = how many ----------
# Copies rows downwards from the bottom, leaving out the full ones.
clear_rows:
    lw t6, 76(gp)               # EMPTY
    addi t0, gp, 160            # GRID: t0 = first row
    addi t1, t0, 760            # t1 = row being checked, starts at row 19
    mv t2, t1                   # t2 = where it moves to
    li a0, 0
check_row:
    mv t3, t1
    addi t4, t1, 40             # ROW_BYTES
check_cell:
    lw t5, (t3)
    beq t5, t6, keep_row        # a gap: this row stays
    addi t3, t3, 4
    bne t3, t4, check_cell
    addi a0, a0, 1              # full: skip it, so t2 stays behind
    j row_checked
keep_row:
    beq t1, t2, row_moved       # nothing cleared below it yet
    mv t3, t1
    mv t5, t2
copy_cell:
    lw a1, (t3)
    sw a1, (t5)
    addi t3, t3, 4
    addi t5, t5, 4
    bne t3, t4, copy_cell
row_moved:
    addi t2, t2, -40            # ROW_UP
row_checked:
    addi t1, t1, -40            # ROW_UP
    bgeu t1, t0, check_row
    beqz a0, clear_done
    addi t2, t2, 40             # ROW_BYTES: empty the rows left over at the top
fill_top:
    sw t6, (t0)
    addi t0, t0, 4
    bltu t0, t2, fill_top
clear_done:
    ret

clear_grid:
    lw t6, 76(gp)               # EMPTY
    addi t0, gp, 160            # GRID
    addi t2, t0, 800
    j fill_top

# ---------- take_next: play the NEXT piece and pick a new one ----------
take_next:
    addi sp, sp, -4
    sw ra, 0(sp)
    jal random_piece
    lw t0, 32(gp)               # NEXT
    sw a0, 32(gp)               # NEXT
    sw t0, 12(gp)               # PIECE
    li a1, 0
    jal draw_preview
    lw a0, 12(gp)               # PIECE
    jal spawn
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- spawn: put piece a0 at the top. No room = game over ----------
spawn:
    addi sp, sp, -4
    sw ra, 0(sp)
    sw a0, 12(gp)               # PIECE
    sw x0, 16(gp)               # ROT
    li t0, 3
    sw t0, 20(gp)               # PX
    seqz t0, a0                 # the I piece has a blank first row in its box,
    neg t0, t0                  # so it starts one row higher
    sw t0, 24(gp)               # PY
    lw t0, 64(gp)               # DELAY
    sw t0, 60(gp)               # TIMER
    lw a0, 20(gp)               # PX
    lw a1, 24(gp)               # PY
    li a2, 0
    jal collide
    bnez t0, game_over
    jal show_piece
    j spawn_done
game_over:
    li t0, 3                    # ST_OVER
    sw t0, 4(gp)                # STATE
    la t0, msg_over
    sw t0, 8(gp)                # MESSAGE
    lw t0, 44(gp)               # SCORE
    lw t1, 56(gp)               # BEST
    bleu t0, t1, spawn_done
    sw t0, 56(gp)               # BEST
    jal write_numbers
spawn_done:
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- move: shift the piece by a0, a1 if possible. t0 = 0 if it moved ----------
move:
    addi sp, sp, -16
    sw ra, 0(sp)
    sw a0, 4(sp)
    sw a1, 8(sp)
    jal erase_piece
    lw a0, 4(sp)
    lw t0, 20(gp)               # PX
    add a0, a0, t0
    lw a1, 8(sp)
    lw t0, 24(gp)               # PY
    add a1, a1, t0
    lw a2, 16(gp)               # ROT
    jal collide
    sw t0, 12(sp)
    bnez t0, move_blocked
    sw a0, 20(gp)               # PX
    sw a1, 24(gp)               # PY
move_blocked:
    jal show_piece
    lw t0, 12(sp)
    lw ra, 0(sp)
    addi sp, sp, 16
    ret

# ---------- rotate: a0 = 1 for right, 3 for left ----------
# If the turned piece doesn't fit, try it at the nearby spots in `kicks`.
rotate:
    addi sp, sp, -12
    sw ra, 0(sp)
    lw t0, 16(gp)               # ROT
    add t0, t0, a0
    andi t0, t0, 3
    sw t0, 4(sp)                # new rotation
    jal erase_piece
    li t0, 0
rotate_try:
    sw t0, 8(sp)                # which kick
    la t1, kicks
    slli t0, t0, 1
    add t1, t1, t0
    lb a0, 0(t1)
    lb a1, 1(t1)
    lw t0, 20(gp)               # PX
    add a0, a0, t0
    lw t0, 24(gp)               # PY
    add a1, a1, t0
    lw a2, 4(sp)
    jal collide
    beqz t0, rotate_fits
    lw t0, 8(sp)
    addi t0, t0, 1
    li t1, 8
    bne t0, t1, rotate_try
    j rotate_done
rotate_fits:
    sw a0, 20(gp)               # PX
    sw a1, 24(gp)               # PY
    sw a2, 16(gp)               # ROT
rotate_done:
    jal show_piece
    lw ra, 0(sp)
    addi sp, sp, 12
    ret

# ---------- collide: would PIECE at x = a0, y = a1, rotation = a2 hit something? ----------
# Returns t0 = 0 if it fits, 1 if not. Keeps a0-a2. The falling piece must be
# erased from the grid first.
collide:
    lw t1, 12(gp)               # PIECE
    slli t1, t1, 4
    slli t2, a2, 2
    add t1, t1, t2
    la t2, shapes
    add t1, t1, t2              # t1 = the 4 cells, one byte each: y * 16 + x
    addi t2, t1, 4
    lw t6, 76(gp)               # EMPTY
    li t0, 1
collide_cell:
    lbu t3, (t1)
    srli t4, t3, 4
    andi t3, t3, 15
    add t3, t3, a0
    add t4, t4, a1
    li t5, 10                   # COLS
    bgeu t3, t5, collide_done   # a side wall (unsigned, so also x < 0)
    li t5, 20                   # ROWS
    bge t4, t5, collide_done    # the floor
    bltz t4, collide_ok         # above the field is always free
    li t5, 40                   # ROW_BYTES
    mul t4, t4, t5
    slli t3, t3, 2
    add t4, t4, t3
    add t4, t4, gp
    lw t4, 160(t4)              # GRID
    bne t4, t6, collide_done
collide_ok:
    addi t1, t1, 1
    bne t1, t2, collide_cell
    li t0, 0
collide_done:
    ret

# ---------- paint: write a0 into the grid cells of the piece, with its box at y = a1 ----------
paint:
    lw t1, 12(gp)               # PIECE
    slli t1, t1, 4
    lw t2, 16(gp)               # ROT
    slli t2, t2, 2
    add t1, t1, t2
    la t2, shapes
    add t1, t1, t2
    addi t2, t1, 4
    lw t6, 20(gp)               # PX
paint_cell:
    lbu t3, (t1)
    srli t4, t3, 4
    andi t3, t3, 15
    add t3, t3, t6
    add t4, t4, a1
    bltz t4, paint_skip         # above the field
    li t5, 40                   # ROW_BYTES
    mul t4, t4, t5
    slli t3, t3, 2
    add t4, t4, t3
    add t4, t4, gp
    sw a0, 160(t4)              # GRID
paint_skip:
    addi t1, t1, 1
    bne t1, t2, paint_cell
    ret

erase_piece:                    # remove the piece and its landing preview
    addi sp, sp, -4
    sw ra, 0(sp)
    lw a0, 76(gp)               # EMPTY
    lw a1, 28(gp)               # GHOST_Y
    jal paint
    lw a1, 24(gp)               # PY
    jal paint
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

show_piece:                     # find where it would land, then draw both
    addi sp, sp, -4
    sw ra, 0(sp)
    lw a0, 20(gp)               # PX
    lw a1, 24(gp)               # PY
    lw a2, 16(gp)               # ROT
ghost_down:
    addi a1, a1, 1
    jal collide
    beqz t0, ghost_down
    addi a1, a1, -1
    sw a1, 28(gp)               # GHOST_Y
    la a0, cell_ghost
    jal paint
    lw t0, 12(gp)               # PIECE
    addi t0, t0, 1
    li t1, 40                   # STYLE
    mul t0, t0, t1
    la a0, cell_styles
    add a0, a0, t0
    lw a1, 24(gp)               # PY: the piece goes on top of the preview
    jal paint
    lw ra, 0(sp)
    addi sp, sp, 4
    ret

# ---------- draw_preview: piece a0 (-1 = none) into box a1 (0 = NEXT, 32 = HOLD) ----------
draw_preview:
    add a1, a1, gp
    addi a1, a1, 96             # PREVIEW
    la t0, cell_blank
    mv t1, a1
    addi t2, a1, 32
preview_clear:
    sw t0, (t1)
    addi t1, t1, 4
    bne t1, t2, preview_clear
    bltz a0, preview_done
    addi t0, a0, 1
    li t1, 40                   # STYLE
    mul t0, t0, t1
    la t1, cell_styles
    add t0, t0, t1
    slli t1, a0, 4
    la t2, shapes
    add t1, t1, t2
    addi t2, t1, 4
preview_cell:
    lbu t3, (t1)
    andi t4, t3, 15
    slli t4, t4, 2              # x * 4
    andi t3, t3, 0xF0           # y * 16
    add t3, t3, t4
    add t3, t3, a1
    sw t0, (t3)
    addi t1, t1, 1
    bne t1, t2, preview_cell
preview_done:
    ret

# ---------- random_piece: returns a0 = 0-6 ----------
# Shuffles all 7 pieces into a "bag" and hands them out one by one, so no piece
# stays away for long.
random_piece:
    lw t0, 72(gp)               # BAG_POS
    li t1, 7
    bltu t0, t1, bag_take
    addi t0, gp, 80             # BAG
    li t1, 0
    li t2, 7
bag_fill:                       # 0, 1, 2, 3, 4, 5, 6
    add t3, t0, t1
    sb t1, (t3)
    addi t1, t1, 1
    bne t1, t2, bag_fill
    li t1, 7                    # then swap each with a random one before it
bag_shuffle:
    lw t2, 68(gp)               # SEED: xorshift32
    bnez t2, seed_ok
    li t2, 0x2545F491           # it would stay stuck at 0
seed_ok:
    slli t3, t2, 13
    xor t2, t2, t3
    srli t3, t2, 17
    xor t2, t2, t3
    slli t3, t2, 5
    xor t2, t2, t3
    sw t2, 68(gp)               # SEED
    srli t2, t2, 8
    remu t2, t2, t1
    add t2, t2, t0
    addi t1, t1, -1
    add t3, t0, t1
    lbu t4, (t2)
    lbu t5, (t3)
    sb t5, (t2)
    sb t4, (t3)
    bnez t1, bag_shuffle
    li t0, 0
bag_take:
    addi t1, t0, 1
    sw t1, 72(gp)               # BAG_POS
    add t0, t0, gp
    lbu a0, 80(t0)              # BAG
    ret

# ---------- set_delay: DELAY = BASE_DELAY * speeds[LEVEL - 1] / 64 ----------
set_delay:
    lw t0, 52(gp)               # LEVEL
    li t1, 15
    bleu t0, t1, level_ok
    mv t0, t1                   # level 15 is the top speed
level_ok:
    la t1, speeds
    add t1, t1, t0
    lbu t1, -1(t1)
    li t2, 300                  # BASE_DELAY
    mul t1, t1, t2
    srli t1, t1, 6
    sw t1, 64(gp)               # DELAY
    ret

# ---------- Numbers in the left panel ----------
add_score:                      # a0 = points
    lw t0, 44(gp)               # SCORE
    add t0, t0, a0
    sw t0, 44(gp)               # SCORE
write_numbers:
    mv a4, ra
    lw a0, 44(gp)               # SCORE
    la a1, texts
    addi a1, a1, 122            # SCORE_END
    li a2, 7
    jal write_number
    lw a0, 48(gp)               # LINES
    la a1, texts
    addi a1, a1, 175            # LINES_END
    li a2, 4
    jal write_number
    lw a0, 52(gp)               # LEVEL
    la a1, texts
    addi a1, a1, 229            # LEVEL_END
    li a2, 2
    jal write_number
    lw a0, 56(gp)               # BEST
    la a1, texts
    addi a1, a1, 290            # BEST_END
    li a2, 7
    jal write_number
    jr a4

write_number:                   # a0 = value, a1 = address of the last digit, a2 = digits
    li t0, 10
next_digit:
    remu t1, a0, t0
    divu a0, a0, t0
    addi t1, t1, 48
    sb t1, (a1)
    addi a1, a1, -1
    addi a2, a2, -1
    bnez a2, next_digit
    ret

# ============================================================================
#  Data
# ============================================================================
# 4 rotations per piece, 4 cells per rotation: y * 16 + x inside a 4x4 box
# 4 rotations per piece x 4 cells: y * 16 + x inside a 4x4 box
shapes:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
# x, y offsets to try when rotating
kicks:
    nop
    nop
    nop
    nop
# points for 0-4 rows at once (halfwords)
row_points:
    nop
    nop
    nop
# fall delay of levels 1-15, in 64ths of the base delay
speeds:
    nop
    nop
    nop
    nop
# keys 0-4 (none, up, right, down, left) as letters
arrow_keys:
    nop
    nop
# what each text row shows in the left panel (see draw_panel)
left_rows:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
# the same for the right panel
right_rows:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
# panel lines, 28 bytes each (27 shown)
texts:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
# message boxes, 5 lines of 40 characters
msg_title:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
msg_pause:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
msg_over:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
# variables, grid and stack
vars:
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
stack_top:
    nop
