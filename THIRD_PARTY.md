# Código de terceiros

Arquivos `camera_local/web/video-rtc.js`, `video-stream.js` e `stream.html` derivam de `AlexxIT/go2rtc`, tag `v1.9.14`.

Licença original: `camera_local/web/LICENSE-go2rtc` (MIT). Fonte: https://github.com/AlexxIT/go2rtc/tree/v1.9.14/www

Alterações locais:

- `video-rtc-stable.js`: cópia adaptada com reserva inicial, ajuste limitado de velocidade, limpeza atrás do playhead e recuperação baseada em intervalos reais.
- Remoção dos servidores STUN externos padrão.
- Remoção de ícones/manifest remotos na página de compatibilidade.

O binário go2rtc v1.9.14 é obtido da distribuição oficial e verificado por SHA-256. Não é incluído no Git.

## Instalador Windows x64

O instalador inclui componentes distribuídos sob suas próprias licenças. As versões e hashes estão em `tools/build_windows.py`.

- [Python 3.14.11 embarcado](https://www.python.org/ftp/python/3.14.11/) com licenças em `LICENSE.txt`.
- [go2rtc 1.9.14](https://github.com/AlexxIT/go2rtc/releases/tag/v1.9.14) com licença em `web/LICENSE-go2rtc`.
- [OpenCORE AMR 0.1.6](https://packages.msys2.org/packages/mingw-w64-x86_64-opencore-amr) com licença Apache 2.0 em `LICENSE-opencore-amr.txt`.
- [FFmpeg e FFprobe 9.1 Essentials](https://github.com/GyanD/codexffmpeg/releases/tag/9.1), executáveis independentes para exportação. Licença e informações da compilação em `media-tools/LICENSE` e `media-tools/README.txt`. [Código-fonte do FFmpeg](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz).
