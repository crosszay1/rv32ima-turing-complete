    # 0x10000005 = stauts (1 if event_waiting, else it's 0)
    lui x5, 65536            # x5 = 0x10000000, the UART
    loop:
    lbu x6, 5(x5) # x6 = x5 (pointer) + 5
    andi x6, x6, 1 # x6 = x6 & 1
    beq x6, x0, loop # jmp to loop if x6 = 0 (no keyboard input)
    lbu x7, 0(x5)# read zeh key
    sb x7, 0(x5) # store zeh key into MMIO
    j loop # jmp to loop