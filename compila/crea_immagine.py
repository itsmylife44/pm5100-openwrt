# Crea l'immagine OpenWrt nel formato Zyxel HDR2, con la struttura che U-Boot pretende
import struct,zlib,os,subprocess,sys
P,out=sys.argv[1:3]; W=os.path.expanduser('~/pm5100/ras'); os.makedirs(W,exist_ok=True)
MK=os.path.expanduser('~/pm5100/openwrt/staging_dir/host/bin/mkimage'); DI=[MK.replace('mkimage','dumpimage')]
src=os.path.expanduser('~/pm5100/openwrt/bin/targets/airoha/en7523/openwrt-airoha-en7523-zyxel_pm5100-t1-initramfs-kernel.bin')
b=open(src,'rb').read()
def u(o): return struct.unpack('>I',b[o:o+4])[0]
# estrae i dati dalle proprieta' "data" del FIT
so,sn=u(8),u(12); p=so; path=[]; data={}
while True:
    t=u(p); p+=4
    if t==1:
        e=b.index(b'\0',p); path.append(b[p:e].decode()); p=(e+4)&~3
    elif t==2: path.pop()
    elif t==3:
        n,no=u(p),u(p+4); nm=b[sn+no:b.index(b'\0',sn+no)].decode(); 
        if nm=='data': data[path[-1]]=b[p+8:p+8+n]
        p=(p+8+n+3)&~3
    elif t==9: break
print({k:len(v) for k,v in data.items()})
os.chdir(W); open('k.gz','wb').write(data['kernel-1']); open('d.dtb','wb').write(data['fdt-1'])
open('fs.bin','wb').write(b'OpenWrt PM5100: rootfs nel kernel (initramfs)\n'.ljust(65536,b'\0'))
open('ras.its','w').write('''/dts-v1/;
/ {
 description = "OpenWrt PM5100-T1"; #address-cells = <1>;
 images {
  fdt@1 { description = "OpenWrt PM5100-T1 device tree"; data = /incbin/("d.dtb"); type = "flat_dt"; arch = "arm"; compression = "none"; };
  kernel@1 { description = "OpenWrt Linux"; data = /incbin/("k.gz"); type = "kernel"; arch = "arm"; os = "linux"; compression = "gzip"; load = <0x80208000>; entry = <0x80208000>; hash@1 { algo = "sha1"; }; };
  filesystem@1 { description = "segnaposto"; data = /incbin/("fs.bin"); type = "filesystem"; compression = "none"; };
 };
 configurations { default = "conf@1"; conf@1 { description = "Boot OpenWrt"; kernel = "kernel@1"; fdt = "fdt@1"; }; };
};
''')
r=subprocess.run([MK,'-f','ras.its','ras.itb'],capture_output=True,text=True,env=dict(os.environ,PATH=os.path.dirname(MK)+':'+os.path.expanduser('~/pm5100/linux/scripts/dtc')+':'+os.environ['PATH']))
if r.returncode: sys.exit(r.stdout+r.stderr)
f=open('ras.itb','rb').read()
crc=lambda d:(~zlib.crc32(d))&0xffffffff
# campi fissi dell'intestazione Zyxel per questo modello
stock=bytearray(372); stock[0x10:0x30]=b'7.3.267.1\n'.ljust(32,b'\0'); stock[0x100:0x110]=b'en7523'.ljust(16,b'\0'); stock[0x118:0x11c]=bytes.fromhex('04050f04')
h=bytearray(372); h[0:4]=b'HDR2'; struct.pack_into('<III',h,4,372,372+len(f),crc(f)); h[0x10:0x30]=stock[0x10:0x30]
struct.pack_into('<II',h,0x50,len(data['kernel-1']),65536); h[0x100:0x110]=stock[0x100:0x110]; h[0x118:0x11c]=stock[0x118:0x11c]
h[0x124:0x124+7]=b'OpenWrt'; h[0x144:0x144+7]=b'OpenWrt'
struct.pack_into('<II',h,0x164,crc(data['kernel-1']),crc(open('fs.bin','rb').read()))
struct.pack_into('<I',h,368,crc(bytes(h)))
open(out,'wb').write(bytes(h)+f); print('totale',372+len(f))
subprocess.run([MK,'-l','ras.itb'])
