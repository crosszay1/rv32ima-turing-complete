# Prints "Hello, RISC-V!" to the UART, then halts.
# A store to 0x10000000 prints the low byte.

    lui x5, 65536            # x5 = 0x10000000, the UART
    addi x6, x0, 72          # H
    sb x6, 0(x5)
    addi x6, x0, 101         # e
    sb x6, 0(x5)
    addi x6, x0, 108         # l
    sb x6, 0(x5)
    addi x6, x0, 108         # l
    sb x6, 0(x5)
    addi x6, x0, 111         # o
    sb x6, 0(x5)
    addi x6, x0, 44          # ,
    sb x6, 0(x5)
    addi x6, x0, 32          # space
    sb x6, 0(x5)
    addi x6, x0, 82          # R
    sb x6, 0(x5)
    addi x6, x0, 73          # I
    sb x6, 0(x5)
    addi x6, x0, 83          # S
    sb x6, 0(x5)
    addi x6, x0, 67          # C
    sb x6, 0(x5)
    addi x6, x0, 45          # -
    sb x6, 0(x5)
    addi x6, x0, 86          # V
    sb x6, 0(x5)
    addi x6, x0, 33          # !
    sb x6, 0(x5)
    ecall                    # halt