# Clock speed problem & slow divider
TLDR: The main factor that will be controlling CPU speed will be the division unit.  The problem is that I designed it as a ripple array divider. In english, this means that just like a ripple-carry adder, it operates and scales in linear time. Meaning for each bit we add, we linearly increase the delay. For our 32-bit CPU, this means we have a very very very high delay. When we get things working, I intend to resolve this by constructing a carry-lookahead divider which operates in logarithm time, and will be significantly faster.
**This is something that will be resolved after the first version is compelte**

# Loose wires
TLDR: Pretty much everytime we use a loose wire, it's because it makes the circuit easier to understand. (Ex: Wire contains a note)
So we want to keep them.
