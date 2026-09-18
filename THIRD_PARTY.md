# Código de terceiros

Arquivos `camera_local/web/video-rtc.js`, `video-stream.js` e `stream.html` derivam de `AlexxIT/go2rtc`, tag `v1.9.14`.

Licença original: `camera_local/web/LICENSE-go2rtc` (MIT). Fonte: https://github.com/AlexxIT/go2rtc/tree/v1.9.14/www

Alterações locais:

- `video-rtc-stable.js`: cópia adaptada com reserva inicial, ajuste limitado de velocidade, limpeza atrás do playhead e recuperação baseada em intervalos reais.
- Remoção dos servidores STUN externos padrão.
- Remoção de ícones/manifest remotos na página de compatibilidade.

O binário go2rtc v1.9.14 é obtido da distribuição oficial e verificado por SHA-256. Não é incluído no Git.
