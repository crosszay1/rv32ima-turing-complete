    addi x1, x0, 5
    addi x2, x0, 0
loop:
    add  x2, x2, x1
    addi x1, x1, -1
    bne  x1, x0, loop
    addi x10, x0, 21
    jal  x1, double
    addi x11, x10, 0
    ecall
double:
    add  x10, x10, x10
    ret