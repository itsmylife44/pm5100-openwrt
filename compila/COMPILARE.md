# Compilare l'immagine

Serve Linux con i [pacchetti richiesti da OpenWrt](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem) e circa 30 GB liberi. `crea_immagine.py` cerca le cartelle in `~/pm5100`.

1. Scarica kernel e OpenWrt:

```sh
mkdir -p ~/pm5100 && cd ~/pm5100
git clone --depth 1 -b pm5100-t1 https://github.com/itsmylife44/airoha_kernel.git linux
git clone --depth 1 -b pm5100-t1 https://github.com/itsmylife44/openwrt.git openwrt
git clone https://github.com/itsmylife44/pm5100-openwrt.git
```

2. Prendi i pacchetti alle versioni usate per l'immagine pubblicata:

```sh
cd ~/pm5100/openwrt
./scripts/feeds update -a
git -C feeds/luci fetch --unshallow; git -C feeds/luci checkout ff50f328bfa7de48669c3605274138ad77923eb0
git -C feeds/packages fetch --unshallow; git -C feeds/packages checkout 52bca58ce374ae12de7295c3539c77574a4b5589
git -C feeds/luci apply ~/pm5100/pm5100-openwrt/compila/luci.patch
./scripts/feeds update -i && ./scripts/feeds install -a
```

3. Compila, indicando dove si trova il kernel:

```sh
cp ~/pm5100/pm5100-openwrt/compila/config .config
sed -i "s#^CONFIG_EXTERNAL_KERNEL_TREE=.*#CONFIG_EXTERNAL_KERNEL_TREE=\"$HOME/pm5100/linux\"#" .config
make defconfig && make -j$(nproc)
```

4. Crea il file nel formato che il bootloader Zyxel accetta:

```sh
python3 ~/pm5100/pm5100-openwrt/compila/crea_immagine.py /tmp ~/pm5100/pm5100-openwrt-zyxel.bin
```

Se pubblichi un'immagine diversa, aggiorna `SHA256` in `installa_openwrt.py`: l'installatore accetta solo il file indicato lì.

Questi passaggi non sono ancora stati ripetuti da zero su un altro computer.
