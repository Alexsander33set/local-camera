# Câmera local

**Suas câmeras IP no navegador, no Linux e no Windows.** Assista ao vivo, encontre uma gravação e salve só o trecho que importa. Tudo pela sua rede local, sem precisar abrir o aplicativo do fabricante no dia a dia.

[Guia de uso](docs/guia.md) · [Compatibilidade](docs/guia.md#requisitos-e-compatibilidade) · [Segurança](SECURITY.md) · [Licença MIT](LICENSE)

## Um painel para até 16 câmeras

- **Ao vivo** — alterne entre câmeras, ouça o áudio e volte à transmissão atual com um clique.
- **Busca na rede** — encontre câmeras RTSP, ONVIF e Yoosee e recupere a conexão quando o IP mudar.
- **Cartão SD** — escolha o horário e exporte um MP4, mesmo quando o trecho atravessa várias gravações.

A visualização requer RTSP habilitado. Cartão SD, movimento, luz e interfone dependem do modelo. Alguns recursos exigem vínculo local com a Yoosee. O interfone é experimental.

## Windows x64 · Beta

[Baixe o instalador para Windows x64](https://github.com/Alexsander33set/local-camera/releases/download/v0.3.0/CameraLocal-0.3.0-Setup-x64.exe) e abra **Câmera local** pelo menu Iniciar. [Instalação e primeiros passos](docs/guia.md#windows-x64).

## Linux

Use Ubuntu 22.04+, Debian 12+ ou Zorin OS 17+ com Git. O instalador prepara as dependências, incluindo Python 3.10 ou superior.

```sh
git clone https://github.com/Alexsander33set/local-camera.git
cd local-camera
sh install.sh --install-deps
```

Abra **Câmera local** no menu de aplicativos e cadastre sua primeira câmera na mesma rede. Use um navegador com suporte a H.264 e MSE.

O painel é exclusivo deste computador. Use uma rede de confiança e mantenha as portas fechadas para a internet.

## Contribua

Encontrou um problema? [Abra uma issue](https://github.com/Alexsander33set/local-camera/issues) com o modelo e o comportamento observado. Oculte senhas, IDs e imagens privadas. Para contribuir com código, consulte o [guia de desenvolvimento](docs/guia.md#desenvolvimento).
