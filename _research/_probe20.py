import sys
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\_scratch")
import evtops_img as I
def u32(a): return int.from_bytes(I.read(a,4),"little")
print("names arr @8987478:", [hex(u32(0x08987478+4*i)) for i in range(9)])
print("second arr @89874b4:", [hex(u32(0x089874b4+4*i)) for i in range(9)])
for a in [u32(0x08987478+4*i) for i in range(9)]:
    if 0x08800000 <= a < 0x08a00000:
        b = I.read(a, 32); print("1:", hex(a), b.split(b"\0")[0])
for a in [u32(0x089874b4+4*i) for i in range(9)]:
    if 0x08800000 <= a < 0x08a00000:
        b = I.read(a, 32); print("2:", hex(a), b.split(b"\0")[0])
print("08840808 u16:", int.from_bytes(I.read(0x08840808,2),"little"), "u32:", hex(u32(0x08840808)))
