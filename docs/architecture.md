# Arquitetura

Navegador → painel Python em loopback → comandos ONVIF na câmera.

Navegador → go2rtc em loopback → fluxo RTSP autenticado da câmera.

- `install.sh`: checagem de pré-requisitos; instalação opcional de Python e certificados com APT.
- `runtime-files.json`: lista explícita do conteúdo distribuído.
- `install.py`: instalação por usuário, checksum do binário e geração de configuração privada.
- `camera_local/settings.py`: validação e leitura da configuração.
- `camera_local/control_server.py`: HTTP local, arquivos do painel, controles com parada temporizada, métricas e eventos por sessão.
- `camera_local/session_logs.py`: lista permitida de dados, registros JSONL, rotação, retenção e exportação ZIP privada.
- `camera_local/service_runner.py`: supervisiona o processo, drena stdout/stderr e grava apenas classificações permitidas, sem URLs ou erros brutos.
- `camera_local/abrir-camera`: início, parada e registro dos processos desta instalação.
- `camera_local/web/`: reprodutores oficiais do go2rtc e adaptação MSE local.
- `tests/`: testes sem câmera real.

## Particularidades observadas no firmware testado

O perfil `IPCProfilesToken1` e o caminho `/onvif/deviceio_service` funcionaram para movimento. A ordem `x`, `y`, `xmlns` nos atributos de `PanTilt` precisou ser preservada; pedidos com outra ordem retornaram sucesso sem movimento visível. As credenciais são usadas em WS-Security PasswordDigest.

`Stop` encerra a conexão sem corpo de resposta neste firmware. O painel informa envio, não confirmação física. Um timer independente envia Stop após 0,8 segundo e o envio é repetido ao finalizar o pedido, inclusive em caminhos de erro. Não há fila de movimentos; um movimento concorrente é rejeitado.

## Reprodução e diagnóstico

MSE recebe MP4 fragmentado por WebSocket. A adaptação inicia após dois segundos de conteúdo e remove dados somente quando há pelo menos dez segundos de margem atrás do playhead. Lacunas são tratadas usando os intervalos reais de `SourceBuffer.buffered`, porque a remoção pode arredondar até um keyframe.

O modo WebRTC usa apenas candidatos loopback. Permanece experimental, pois negociação de codec pode variar entre navegadores Linux. Métricas de readyState, quadros, buffer e conexão são encaminhadas ao painel por postMessage com validação de origem, janela e tentativa de reprodução. Há 100 amostras rápidas em memória e registros estruturados por sessão em disco, com amostras a cada 30 segundos e mudanças de estado imediatas. As sessões têm limite de 2 MiB, 10 sessões e 7 dias; os dois serviços têm até 2 MiB cada. A exportação ZIP exige o token local e não inclui configuração, URLs, texto bruto de erros, imagens ou áudio.

A recuperação reinicia o transporte e a mídia, cancelando tentativas pendentes. Um socket antigo não pode alterar o estado de um socket novo. O watchdog considera uma preparação travada mesmo quando o elemento de vídeo está pausado, mas respeita uma pausa intencional. A busca automática de rede é suspensa quando as amostras mostram vídeo avançando e, sem progresso recente, fica limitada a uma execução a cada cinco minutos; a busca manual não depende da telemetria.

O instalador calcula uma versão dos arquivos do runtime e a aplica às URLs do HTML do reprodutor e de seus módulos JavaScript. Isso evita misturar o painel atualizado com um módulo de vídeo antigo mantido no cache do navegador.

## Cadastro e descoberta

`catalog.py` valida o formato v2 e converte o formato anterior de uma câmera. `settings.json` é a fonte persistente; `stream_config.py` deriva a configuração privada do go2rtc. Na abertura do aplicativo, ela é regenerada para evitar divergência após uma interrupção. O instalador novo pode criar um catálogo vazio para primeiro uso no navegador.

`manager.py` mantém o cadastro, revisão otimista, instâncias ONVIF por câmera e resultados temporários da descoberta. Alterações de câmera regeneram os fluxos e reiniciam somente o vídeo através do launcher; mudar preferências de descoberta dispensa esse reinício. A API reporta se a configuração foi salva mas o vídeo não pôde reiniciar. Atualizações entre arquivos não constituem uma transação resistente a qualquer falha de energia.

`discovery.py` executa ONVIF e Yoosee em paralelo e depois consulta RTSP. `yoosee_discovery.py` implementa o probe UDP/8899 (28 bytes, campos little-endian e ID de 64 bits), limitado a LANs `/24`–`/30`. IDs ficam em strings para evitar perda de precisão no JavaScript. O catálogo versão 3 mantém `identity` e `yoosee_id` separados e importa os formatos anteriores.

`discovery.py` envia probes ONVIF WS-Discovery 2005/04 (NetworkVideoTransmitter), em uma interface Linux explícita, sem credenciais. Interfaces são enumeradas com ioctl da biblioteca padrão; não há dependência em nmap ou no comando ip. IPv6, descoberta entre VLANs, HTTPS para gerenciamento ONVIF e provisionamento de Wi-Fi não estão implementados. UUIDs e IDs Yoosee são sugestões de identidade, nunca autorização automática para reenviar senhas.

A descoberta também consulta RTSP com `OPTIONS` sem credenciais para encontrar aparelhos que não anunciam ONVIF. Usa até 254 endereços na LAN selecionada (ou no `/24` deste computador para redes maiores), porta 554 e a primeira porta RTSP diferente cadastrada, 32 workers e orçamento de sete segundos. A resposta precisa identificar o protocolo RTSP; portas apenas abertas não geram candidatos. Resultados ONVIF, Yoosee e RTSP no mesmo IP são mesclados, preservando ambos os identificadores. Contradições no mesmo IP ou IDs duplicados entre IPs tornam o resultado ambíguo e bloqueiam vinculação. A correspondência com um cadastro exige ao menos uma identidade igual e nenhuma diferente. Um resultado somente RTSP pode ser vinculado com confirmação explícita, removendo a identidade antiga que não foi observada naquele endereço. A busca periódica opcional usa o mesmo caminho. Na recuperação automática, se a busca geral não confirmar a porta cadastrada, o app também consulta essa porta no IP que anunciou o ID Yoosee correspondente. As consultas adicionais usam a mesma interface, sem senha, em paralelo e com orçamento de um segundo.

Cada fonte é nomeada pelo ID interno da câmera; `_leve` identifica seu substream. O seletor de câmera é local a cada aba. Pedidos PTZ incluem o ID explícito. O cadastro fica bloqueado durante movimento para preservar o destino de Stop; movimentos concorrentes são recusados, e Stop permanece disponível. As particularidades do perfil Yoosee permanecem em `onvif.py`.

## Gravações SD Yoosee

`yoosee_recording.py` implementa uma sessão LAN FILE_DOWNLOAD (tipo 6) independente, com IDs e chave aleatórios, userdata de 32 bytes contendo horário Unix em milissegundos e offset zero. A recepção ordena os fragmentos KCP, confirma duplicatas sem reescrever dados e decodifica incrementalmente o fluxo interno. DOWNLOAD_FILE_INFO precisa corresponder ao horário selecionado, ao tamanho limitado e à transferência completa; FILE_DATA não pode ultrapassar o total anunciado. A operação termina por tamanho exato e envia CLOSE mesmo após falha/cancelamento.

`recordings.py` só aceita seleções opacas emitidas pela listagem, vinculadas ao ID, host e ID Yoosee cadastrados. Mantém até 200 seleções durante dez minutos, uma transferência de até 64 MiB, arquivos 0600 em `recordings-cache/` 0700 e valida a estrutura/descrições de codec do MP4 antes de publicá-lo. O nome remoto nunca vira caminho local. Leitura de arquivo usa ID aleatório, O_NOFOLLOW, tamanho e tipo regular verificados. Tokens, nomes e mídia não são gravados no log de sessões.

POST `/api/sd-media` exige as mesmas verificações Host/origem/token dos outros controles. As ações start/export/status/cancel/release incluem a câmera. GET `/api/sd-file/{job}` exige o token e entrega apenas o arquivo concluído, com no-store e Content-Disposition. O frontend consulta o progresso, recebe o arquivo autenticado como Blob, libera o cache do servidor e usa uma URL revogável para vídeo/download. Mudanças de seleção ou rota descartam respostas atrasadas. O cache perde acesso após 15 segundos sem consulta. O worker cancela uma transferência abandonada e a rotina de limpeza remove arquivos prontos expirados.

A reprodução usa os MP4 originais e prepara até um arquivo à frente. Na exportação, `sd_export.py` monta o intervalo a partir do índice da câmera e recodifica com FFmpeg. A junção rejeita lacunas maiores que 250 ms, aparando sobreposições. O servidor limita o tamanho e o tempo do trabalho e remove os MP4 intermediários do cache privado. O cartão é acessado para leitura. A compatibilidade está limitada ao perfil e firmware testados.
