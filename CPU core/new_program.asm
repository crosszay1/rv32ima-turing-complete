    addi x10, x0, 1024       # x10 = address A (0x400)
    addi x11, x0, 1028       # x11 = address B (0x404)
    addi x31, x0, 0          # x31 = failure mask
    addi x5, x0, -5          # start value in memory
    addi x6, x0, 3           # rs2 for every AMO
    sw x5, 0(x10)
    amoadd.w x7, x6, (x10)   # rd = -5, mem = -2
    lw x8, 0(x10)
    addi x9, x0, -2
    beq x7, x5, ok1
    ori x31, x31, 1          # bit 0: rd is not the old value
ok1: beq x8, x9, ok2
    ori x31, x31, 2          # bit 1: memory is not old + rs2
ok2: sw x5, 0(x10)
    amomin.w x0, x6, (x10)   # signed: -5 stays
    lw x8, 0(x10)
    beq x8, x5, ok3
    ori x31, x31, 4          # bit 2: signed min
ok3: amominu.w x0, x6, (x10)  # unsigned: 3 is smaller
    lw x8, 0(x10)
    beq x8, x6, ok4
    ori x31, x31, 8          # bit 3: unsigned min
ok4: sw x5, 0(x10)
    lr.w x7, (x10)
    sc.w x8, x6, (x10)       # reserved: succeeds
    lw x9, 0(x10)
    beq x8, x0, ok5
    ori x31, x31, 16         # bit 4: SC should return 0
ok5: beq x9, x6, ok6
    ori x31, x31, 32         # bit 5: SC should store
ok6: sc.w x8, x5, (x10)       # reservation used up: fails
    lw x9, 0(x10)
    bne x8, x0, ok7
    ori x31, x31, 64         # bit 6: second SC should fail
ok7: beq x9, x6, ok8
    ori x31, x31, 128        # bit 7: failed SC must not store
ok8: sw x6, 0(x11)
    lr.w x7, (x10)
    sc.w x8, x5, (x11)       # reserved A, stored to B: fails
    lw x9, 0(x11)
    bne x8, x0, ok9
    ori x31, x31, 256        # bit 8: wrong-address SC should fail
ok9: beq x9, x6, ok10
    ori x31, x31, 512        # bit 9: and must not store
ok10: ecall                   # pass when x31 = 0