# Arquitetura

Navegador → painel Python em loopback → comandos ONVIF na câmera.

Navegador → go2rtc em loopback → fluxo RTSP autenticado da câmera.

- `install.sh`: checagem de pré-requisitos; instalação opcional de Python e certificados com APT.
- `runtime-files.json`: lista explícita do conteúdo distribuído.
- `install.py`: instalação por usuário, checksum do binário e geração de configuração privada.
- `camera_local/settings.py`: validação e leitura da configuração.
- `camera_local/control_server.py`: HTTP local, arquivos do painel, controles com parada temporizada e métricas limitadas em memória.
- `camera_local/abrir-camera`: início, parada e registro dos processos desta instalação.
- `camera_local/web/`: reprodutores oficiais do go2rtc e adaptação MSE local.
- `tests/`: testes sem câmera real.

## Particularidades observadas no firmware testado

O perfil `IPCProfilesToken1` e o caminho `/onvif/deviceio_service` funcionaram para movimento. A ordem `x`, `y`, `xmlns` nos atributos de `PanTilt` precisou ser preservada; pedidos com outra ordem retornaram sucesso sem movimento visível. As credenciais são usadas em WS-Security PasswordDigest.

`Stop` encerra a conexão sem corpo de resposta neste firmware. O painel informa envio, não confirmação física. Um timer independente envia Stop após 0,8 segundo e o envio é repetido ao finalizar o pedido, inclusive em caminhos de erro. Não há fila de movimentos; um movimento concorrente é rejeitado.

## Reprodução e diagnóstico

MSE recebe MP4 fragmentado por WebSocket. A adaptação inicia após dois segundos de conteúdo e remove dados somente quando há pelo menos dez segundos de margem atrás do playhead. Lacunas são tratadas usando os intervalos reais de `SourceBuffer.buffered`, porque a remoção pode arredondar até um keyframe.

O modo WebRTC usa apenas candidatos loopback. Permanece experimental, pois negociação de codec pode variar entre navegadores Linux. Métricas de readyState, quadros, buffer e conexão são encaminhadas ao painel por postMessage com validação de origem e janela; o servidor mantém até 100 amostras, sem persistência.

## Cadastro e descoberta

`catalog.py` valida o formato v2 e converte o formato anterior de uma câmera. `settings.json` é a fonte persistente; `stream_config.py` deriva a configuração privada do go2rtc. Na abertura do aplicativo, ela é regenerada para evitar divergência após uma interrupção. O instalador novo pode criar um catálogo vazio para primeiro uso no navegador.

`manager.py` mantém o cadastro, revisão otimista, instâncias ONVIF por câmera e resultados temporários da descoberta. Alterações de câmera regeneram os fluxos e reiniciam somente o vídeo através do launcher; mudar preferências de descoberta dispensa esse reinício. A API reporta se a configuração foi salva mas o vídeo não pôde reiniciar. Atualizações entre arquivos não constituem uma transação resistente a qualquer falha de energia.

`discovery.py` envia probes ONVIF WS-Discovery 2005/04 (NetworkVideoTransmitter), em uma interface Linux explícita, sem credenciais. Interfaces são enumeradas com ioctl da biblioteca padrão; não há dependência em nmap ou no comando ip. IPv6, descoberta entre VLANs, HTTPS para gerenciamento ONVIF e provisionamento de Wi-Fi não estão implementados. UUIDs são sugestões de identidade, nunca autorização automática para reenviar senhas.

Cada fonte é nomeada pelo ID interno da câmera; `_leve` identifica seu substream. O seletor de câmera é local a cada aba. Pedidos PTZ incluem o ID explícito. O cadastro fica bloqueado durante movimento para preservar o destino de Stop; movimentos concorrentes são recusados, e Stop permanece disponível. As particularidades do perfil Yoosee permanecem em `onvif.py`.
