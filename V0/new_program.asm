    addi x1, x0, 10        # x1 = 0 + 10 = 10
    addi x2, x0, 25        # x2 = 0 + 25 = 25
    addi x3, x0, 5         # x3 = 0 + 5  = 5


    add  x4, x1, x2        # x4 = x1 + x2 (10 + 25 = 35)
    sub  x5, x4, x3        # x5 = x4 - x3 (35 - 5 = 30)
    mul x6, x5, x4         # x6 = x5*x4 (30*35 = 1050)
    nop
    nop
    nop
    