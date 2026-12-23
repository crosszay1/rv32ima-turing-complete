    lui x5, 65536            # x5 = 0x10000000, the UART
    loop:
    andi x6, x6, 1 # x6 = x6 & 1
    beq x6, x0, loop # jmp to loop if x6 = 0
    lbu x7, 0(x5)# read zeh key
    j loop # jmp to loop