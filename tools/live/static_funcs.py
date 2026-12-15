import sys, struct
sys.path.insert(0,'C:/Users/Mikey/AppData/Local/Temp/claude/s/536586969683/scratchpad')
from xref import ex, v2f, secs
import capstone
pe=struct.unpack_from("<I",ex,0x3C)[0]
opt=pe+24
dd=struct.unpack_from("<II",ex,opt+112+3*8)   # exception directory
rva,size=dd
fo=v2f(0x140000000+rva)
tab=[struct.unpack_from("<III",ex,fo+i*12) for i in range(size//12)]
def find(va):
    r=va-0x140000000
    for b,e,u in tab:
        if b<=r<e: return 0x140000000+b,0x140000000+e
if __name__=="__main__":
    va=int(sys.argv[1],16)
    s,e=find(va); print(hex(s),hex(e),e-s)
    if len(sys.argv)>2:
        md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64)
        f=v2f(s)
        for i in md.disasm(ex[f:f+(e-s)],s):
            if i.mnemonic=="call" or (len(sys.argv)>3): print(hex(i.address),i.mnemonic,i.op_str)
