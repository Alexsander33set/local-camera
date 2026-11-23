# Yoosee: engenharia reversa e operação local

Investigação de 14/11/2026. Escopo: instalação Windows do Yoosee fornecida pelo usuário, código atual do camera-local e consultas na LAN. Nenhum firmware, senha, configuração de rede ou posição física foi alterado. Não foi executado o cliente Windows nem feito login na nuvem.

## Resultado e limites

Foi reconstruída e validada a **descoberta proprietária UDP**, inclusive a leitura do identificador de 64 bits da câmera. Ela encontrou o mesmo aparelho que respondeu a RTSP, apesar de a descoberta WS-Discovery/ONVIF não obter resposta nesta rodada. O identificador coincide com o nome de uma pasta de snapshots já existente na instalação Yoosee. Isso é uma correlação local, não autenticação nem teste de estabilidade após reinicialização.

Uma câmera foi observada na LAN selecionada. Não se conclui que não existam outras: equipamentos desligados, em outra VLAN, com isolamento Wi-Fi, NVR desativado ou protocolos diferentes não estão cobertos. **Não foi concluída a reimplementação da sessão P2P nem o controle de todas as funcionalidades/modelos.**

O caminho viável é combinar descoberta ONVIF, descoberta Yoosee e identificação RTSP, seguido de um inventário de capacidades por aparelho/firmware. O suporte a uma função deve depender de resposta válida e teste funcional, não somente do nome Yoosee.

## Evidência dos arquivos

Origem: `~/.wine/drive_c/Program Files (x86)/Yoosee/`. Análise estática com `objdump`, strings e `llvm-pdbutil` 18.1.3, extraído em `/tmp` de pacote Ubuntu, sem instalar pacotes no sistema. Os GUIDs e Ages dos PDBs abaixo correspondem aos registros RSDS dos respectivos executáveis.

| Arquivo | SHA-256 |
| --- | --- |
| `Yoosee.exe` | `ee6a499befe3d4ad62f79f9dd103f783a560852e6ed629629ba9c23e6727e333` |
| `Yoosee.pdb` | `2817ae177fd32f9fd83b292676350eb5cbdeae8563b8ae3ae155768a1d5c6456` |
| `IOT_LIB.dll` | `ec07cb4b98bc486e8bdb058c8695d16f0fb2c524be50dd8c9d0f0cfa87fa0990` |
| `IOT_LIB.pdb` | `f9aa2415dfbe86a647f517cddcdf53a0a5cace427bb07984d35bacc82f4dd680` |
| `GW_LIB.dll` | `548f0d9946ebc871536eb9e5b6931da83efd3c8d8bf928df6023888300333b50` |
| `GWPlayerLibV1.dll` | `622e31d0428182d53edbabeb53aab7e095ac944053a1b90ff9d379cc8b75c2d2` |

- IOT: GUID `1F279E81-EB18-4BC7-9EC6-537AE4073C17`, Age 2.
- Yoosee: GUID `D4F9079D-A0F1-40DC-8E5D-B88389272D2A`, Age 98.
- `Yoosee.exe`: interface Qt, organização das câmeras, reprodução, comandos e integração com conta/nuvem.
- `IOT_LIB.dll`: descoberta, conexão local/P2P, sessões e mensagens; símbolos como `get_lan_device_info`, `iv_lan_device_connectable`, `iv_start_av_link`, `iv_send_user_data`, `iv_send_passthrough_msg`, `iv_reset_network`.
- `GWPlayerLibV1.dll` e bibliotecas FFmpeg: reprodução, áudio e gravação. A presença de um codec na biblioteca não prova que a câmera o transmita.
- `configs/sqlData/commSql.db`: esquema `LanDeviceTable(devid, passwrd)`; credencial LAN é um conceito separado da conta. Nenhuma senha foi exportada para este relatório. A associação do ID observado foi confirmada pela pasta de snapshots, não por uma linha desse banco.

Os nomes de funções demonstram capacidades do software, não uma API HTTP pública. Em particular, `iv_reset_network` é uma função interna do SDK; não deve ser confundida com um comando seguro para reconfigurar a câmera.

## Descoberta proprietária reconstruída

Evidência estática em `IOT_LIB.dll`, endereços virtuais no ImageBase preferido `0x180000000` (RVA = VA menos ImageBase):

| Função | VA | Evidência |
| --- | --- | --- |
| `broadcast_fd_init` | `0x180134da0` | Socket UDP; listener inicia em 8900 e tenta outras portas se ocupada |
| `send_loop` | `0x180135870` | Monta 28 bytes, destino UDP 8899, contador e porta de resposta |
| `send_msg` | `0x180135d20` | Envio IPv4 por `sendto` |
| `recv_loop` | `0x180135670` | Recepção limitada a 1024 bytes e encaminhamento a callback |
| `get_lan_device_info` | `0x180126c70` | Retorna a lista mantida pelo SDK |

O SDK alterna broadcast limitado e derivado da rede, além de conter um caminho IPv6. A ferramenta desta investigação implementa **somente broadcast IPv4 na interface selecionada**, em redes privadas /24 a /30. Não implementa IPv6 nem atravessa roteadores.

### Requisição observada: 28 bytes, little-endian

| Offset | Bytes | Valor / interpretação |
| --- | --- | --- |
| 0 | 2 | `0x0270` (wire: `70 02`), tipo de busca |
| 2 | 2 | 28, tamanho total |
| 4 | 8 | Zeros |
| 12 | 4 | Contador inicialmente aleatório, incrementado no SDK |
| 16 | 6 | Zeros |
| 22 | 1 | `01`, flags; significado completo não estabelecido |
| 23 | 1 | `02`, flags; significado completo não estabelecido |
| 24 | 2 | `0x000a` no teste; SDK combina tipo de cliente nos 3 bits baixos com bit 3 |
| 26 | 2 | Porta UDP local de resposta, little-endian |

Exemplo sintético com contador `0x12345678`, porta de resposta 8900:

```text
70021c0000000000000000007856341200000000000001020a00c422
```

Foram obtidas respostas tanto com porta local 8900 quanto com porta efêmera anunciada no pacote. A porta de origem da resposta não foi 8899; não se deve filtrá-la exigindo esse número.

### Resposta observada: 102 bytes

| Offset | Bytes | Interpretação validada / limite |
| --- | --- | --- |
| 0 | 2 | `0x0370` (wire: `70 03`) |
| 2 | 2 | Comprimento total, 102 no aparelho testado |
| 12 e 16 | 4 cada | Não repetiram o contador enviado em testes com valores diferentes; sem semântica estabelecida |
| 28 | 8 | ID do dispositivo, little-endian, confirmado contra a pasta de snapshot do Yoosee |
| Demais | variável | Não decodificado; não inferir senha, firmware, MAC ou capacidade |

O IP correto para o resultado é o remetente UDP, não bytes internos cujo significado não foi estabelecido. Um ID de 64 bits deve ser guardado como **string decimal** no JSON, evitando perda de precisão em JavaScript.

O parser aceita mensagens desse tipo com 36–1024 bytes, comprimento consistente, ID não zero e remetente na sub-rede selecionada. **Só a variante de 102 bytes foi validada em hardware.** A janela de recepção e a sub-rede limitam o escopo, mas não correlacionam criptograficamente uma resposta com uma requisição. IDs duplicados são sinalizados. Nunca reutilizar automaticamente credenciais com base apenas nesse anúncio.

### Ferramenta entregue

```sh
python3 tools/yoosee_lan_probe.py --list-interfaces
python3 tools/yoosee_lan_probe.py --interface enp4s0
python3 -m unittest discover -s tests -p test_yoosee_lan_probe.py -v
```

Dois datagramas por execução, quatro segundos por padrão, até 256 respostas. Não envia credenciais, não abre vídeo e não altera o cadastro. O JSON contém identificadores privados da rede: revisar antes de compartilhar. Atualização após a análise mobile: o núcleo foi movido para `camera_local/yoosee_discovery.py` e integrado à busca do painel e ao instalador; este CLI reutiliza o mesmo código. O campo de saída é `yoosee_id`.

## Vídeo, autenticação e ONVIF: comportamento real

Câmera observada: `Technology / IPC`, firmware `37.00.14`. Portas TCP 554 e 5000 acessíveis. Não houve conexão nas portas 80, 443, 8080, 8899, 34567 e 8000 testadas. Isso não classifica UDP nem constitui varredura completa de portas.

| Operação | Resultado nesta investigação |
| --- | --- |
| WS-Discovery na LAN | Sem resposta em uma rodada, embora SOAP funcione diretamente |
| RTSP OPTIONS | Serviço identificado sem credenciais |
| `GetDeviceInformation` | Fabricante, modelo e firmware retornados |
| `GetNetworkInterfaces` | DHCP ativo; endereço atual retornado; `PrefixLength=1` incompatível com a LAN /24 observada |
| `GetServices` | Lista incompleta: apenas namespace de eventos |
| `GetCapabilities` | Endereços e serviços inconsistentes; DeviceIO aponta para outro IP |
| `GetProfiles`, `GetVideoSources` | Principal 2304×1296, secundário 640×360, H.264; valores anunciados |
| `GetVideoEncoderConfigurations` | Contradiz os perfis: 1280×720 e 640×480, 15 fps |
| `GetStreamUri` com `IPCProfilesToken0` | `/onvif1` |
| `GetStreamUri` com `IPCProfilesToken1` | `/onvif2` |
| `GetSystemDateAndTime`, `GetNTP` | Conexão encerrada sem resposta SOAP |
| `GetAudioSources`, `GetAudioEncoderConfigurations` | Conexão encerrada |
| PTZ `GetNodes`, `GetConfigurations`, `GetStatus`, `GetPresets` | Conexão encerrada nos caminhos `/onvif/deviceio_service` e `/onvif/ptz_service` |
| `GetImagingSettings`, `GetEventProperties`, `GetRelayOutputs`, `GetSnapshotUri` | Consultas tentadas encerraram a conexão; função não confirmada |

As consultas SOAP usaram as credenciais já cadastradas e WS-Security UsernameToken PasswordDigest. Não houve teste de aceitação de credenciais incorretas; portanto, respostas bem-sucedidas não comprovam que o firmware realmente exige/verifica o digest. Não foram tentadas senhas padrão ou extraídas credenciais da conta Yoosee.

O produtor go2rtc **já em uso** mostrou `rtsp+tcp`, H.264 Baseline e `PCMA/16000`, com crescimento de 384.110 bytes em uma amostra de aproximadamente dois segundos. Isso comprova tráfego de mídia recebido nessa janela, não uma avaliação visual da imagem nem teste prolongado de estabilidade. O anúncio ONVIF de áudio G711 a 8 kHz diverge dos 16 kHz do stream ativo.

Usar as URIs retornadas e validar o SDP/stream real. Não converter automaticamente os valores ONVIF anunciados em parâmetros de gravação. Não seguir XAddr para outro host enviando a senha; o endereço antigo anunciado não foi consultado.

Endereços sem credenciais para este perfil:

```text
rtsp://<IP-DA-CAMERA>:554/onvif1
rtsp://<IP-DA-CAMERA>:554/onvif2
http://<IP-DA-CAMERA>:5000/onvif/device_service
http://<IP-DA-CAMERA>:5000/onvif/media_service
http://<IP-DA-CAMERA>:5000/onvif/deviceio_service
```

Esses caminhos são específicos do perfil testado. ONVIF define serviços de descoberta de capacidades/perfis/URIs; compatibilidade genérica deve consultá-los antes de recorrer a adaptações por firmware. Referência: [especificações ONVIF](https://www.onvif.org/profiles/specifications/).

## Controle PTZ reconstruído

No `Yoosee.exe`, `SendUserDataController::execute` em VA `0x140142b80` converte os eventos da interface nos seguintes payloads:

| Evento | Payload |
| --- | --- |
| `ctrl_ptz_left` | `{"type":2,"data":{"dir":0}}` |
| `ctrl_ptz_right` | `{"type":2,"data":{"dir":1}}` |
| `ctrl_ptz_top` | `{"type":2,"data":{"dir":2}}` |
| `ctrl_ptz_bottom` | `{"type":2,"data":{"dir":3}}` |

Fluxo confirmado na desmontagem: controlador → `PlayerModel::sendUserData` (`0x140169dd0`) → `IoTVideoPlayerV1::sendUserData` (`0x1400ef190`). Há checagem de player pronto/online. **O JSON não é um datagrama pronto nem uma requisição HTTP**; falta implementar autenticação, encapsulamento, sessão e encerramento do transporte proprietário. Estes quatro payloads não foram enviados à câmera nesta investigação. Nenhum opcode de parada/spotlight foi inventado.

No camera-local atual, o caminho já implementado é ONVIF `ContinuousMove` + `Stop`, namespace `http://www.onvif.org/ver20/ptz/wsdl`, endpoint `/onvif/deviceio_service`, token configurado `IPCProfilesToken1`, velocidades ±0,5 e passo configurado 0,8 s. O código limita passos a 0,1–1 s e envia parada por temporizador e novamente ao concluir. Esses são parâmetros existentes, não limites de hardware descobertos aqui. O README anterior registra teste de movimento; movimento físico e parada **não foram revalidados** nesta sessão. Aceite HTTP/SOAP não comprova deslocamento nem parada.

## Matriz de funcionalidades e caminho de integração

| Recurso | Caminho | Estado / condição |
| --- | --- | --- |
| Encontrar aparelhos | WS-Discovery + UDP Yoosee + RTSP OPTIONS | UDP reconstruído e testado; demais já existem no projeto |
| Vídeo principal/leve | RTSP → go2rtc → navegador | Principal ativo; ambas URIs consultadas; secundário não reproduzido nesta sessão |
| Ouvir microfone | Faixa de áudio RTSP | PCMA/16000 observado; compatibilidade do navegador depende do pipeline |
| Mover câmera | ONVIF PTZ; alternativamente SDK proprietário | Implementação ONVIF existente; payloads SDK mapeados sem sessão reimplementada |
| Falar pelo alto-falante | ONVIF backchannel ou método específico do firmware | Não confirmado; não presumir suporte porque existe microfone |
| Gravar no computador | Consumir RTSP e segmentar arquivos | Independente de acesso ao cartão; definir retenção e limites de disco |
| Buscar/reproduzir cartão SD | Serviços de gravação/replay ou SDK | Símbolos de reprodução/cartão no cliente; protocolo não reconstruído |
| Snapshot | API ONVIF ou decodificação de um frame do stream | `GetSnapshotUri` não respondeu; extração de frame é alternativa |
| Luz branca, IR, modo noturno | Imaging/auxiliares ou mensagens do fabricante | Nenhum comando funcional comprovado nesta investigação |
| Presets, patrulha, rastreamento, zoom óptico | Capacidades PTZ e extensões específicas | Não confirmados; não confundir zoom digital do player com motor da lente |
| Eventos de movimento/alarme | ONVIF Events ou mensagens do SDK | Anunciado parcialmente, sem consulta funcional confirmada |
| Resolução, FPS, bitrate, espelhamento, OSD | Media/Imaging ou fabricante | Leitura inconsistente; escrita não testada |
| Rede, horário, firmware, reset | Device Management ou fabricante | Apenas DHCP lido; nenhuma alteração executada |

[Profile T](https://www.onvif.org/profiles/profile-t/) abrange streaming, imagem, eventos e áudio bidirecional com requisitos condicionais; [Profile G](https://www.onvif.org/profiles/profile-g/) trata gravação e recuperação. A câmera estudada não foi verificada como produto conforme a esses perfis. Os nomes dos perfis não garantem todas as funções em qualquer câmera.

Há uma implementação comunitária de [intercom por RTSP `USER_CMD_SET`](https://github.com/realldz/yoosee-intercom). É uma pista de interoperabilidade para investigar, não suporte validado neste aparelho. Não foi executada. O projeto tem adoção pequena e seus formatos não devem virar padrões universais.

## IP dinâmico e operação contínua

**Preferência operacional: manter DHCP na câmera e reservar seu endereço no roteador pelo MAC confirmado na lista de clientes.** A reserva faz o servidor DHCP oferecer o mesmo endereço àquele cliente. A configuração depende do roteador; [exemplo oficial de reserva DHCP](https://www.tp-link.com/us/support/faq/1101/). Não foi alterado o roteador, nem confirmado seu modelo nesta investigação. Evitar configurar IP fixo diretamente usando os dados de rede incoerentes retornados pelo firmware.

Para lidar também com troca de roteador/rede, manter por câmera: ID interno da aplicação, ID Yoosee (string), UUID ONVIF quando disponível, MAC observado na LAN, modelo/firmware, IP atual, últimos endereços, interface, horário da última resposta e evidência de cada capacidade. Nenhum desses anúncios é autenticação criptográfica. MAC pode mudar entre Wi-Fi/Ethernet e não atravessa roteadores como identidade de camada 2.

Fluxo proposto: vídeo sem progresso → tentativa limitada no endereço conhecido → redescoberta na interface correta → cruzamento dos identificadores → confirmação de novo destino quando necessário → atualização conjunta do vídeo e controle. Duplicidade de identidade impede atualização automática. Salvar o cadastro atomicamente e preservar as credenciais em arquivo privado.

Na primeira investigação, o projeto usava apenas UUID ONVIF e a câmera cadastrada estava sem UUID. A integração posterior cobre essa lacuna: o catálogo versão 3 mantém `identity` e `yoosee_id` separados, preserva as credenciais na migração e exige confirmação para vincular o ID e trocar IP. Veja a [análise mobile e integração](yoosee-mobile-protocol.md).

Parâmetros iniciais sugeridos para evolução, não valores comprovados para todos os modelos:

| Parâmetro | Ponto de partida | Validação necessária |
| --- | --- | --- |
| Transporte RTSP | TCP | Já observado; comparar latência/perdas antes de escolher UDP |
| Conexões por câmera | Um produtor compartilhado por qualidade | Medir limite de sessões do firmware |
| Reconexão | Backoff 1, 2, 4, 8… até 60 s, com jitter | Parar repetição de autenticação quando houver recusa explícita |
| Redescoberta | Ao perder conexão; depois com intervalo limitado | Projeto atual já limita busca automática a pelo menos 5 min |
| PTZ | Passos curtos e parada garantida pelo cliente | Verificar efeito físico; não enfileirar movimento |
| Mosaico | Substream por câmera; principal ao ampliar | Medir CPU/GPU/rede; painel atual seleciona câmera, sem mosaico |
| Gravação | Segmentos curtos, retenção em dias e teto de disco | Recuperação após falha, espaço livre e integridade dos arquivos |
| Relógio | NTP configurado por meio compatível | Consulta NTP/horário não funcionou aqui |
| Logs | Rotação, sem URL com senha, token ou mídia | Distinguir descoberta, autenticação, recebimento e reprodução |

Estimativa decimal de disco: `GB/dia ≈ bitrate total em Mbit/s × 10,8`. Exemplo hipotético: 2 Mbit/s ≈ 21,6 GB/dia por câmera, antes de margem. Não foi medido bitrate médio prolongado nesta sessão. Para várias câmeras, somar os bitrates dos streams efetivamente consumidos; não multiplicar conexões quando o relay pode compartilhá-las.

Para uso local, não há necessidade de abrir portas na internet. Uma rede de câmeras separada pode ser útil, desde que permita os fluxos entre servidor e câmeras; descoberta broadcast/multicast deve ocorrer dentro da rede correta. Operação com a internet bloqueada, recuperação após queda de energia e estabilidade por dias permanecem testes pendentes. Um stream LAN ativo, sozinho, não prova independência completa de provisionamento/nuvem.

## Skills e próximos limites técnicos

Foi aplicada `find-skills`, consultado o leaderboard e executadas buscas por `reverse engineering` e `onvif`. A opção mais útil foi [wshobson/agents — protocol-reverse-engineering](https://skills.sh/wshobson/agents/protocol-reverse-engineering): cerca de 13,6 mil instalações na consulta CLI; [repositório](https://github.com/wshobson/agents) com cerca de 42,5 mil estrelas na consulta web. Fonte comunitária, não oficial do fabricante. O roteiro e suas referências foram lidos e utilizados, sem instalação global. Comando de instalação, caso desejado: `npx skills add wshobson/agents@protocol-reverse-engineering`. As skills específicas de ONVIF encontradas tinham baixa adoção; não foram instaladas.

Para concluir controle proprietário completo, falta mapear o estabelecimento de sessão e relacionar ações reais do cliente a mensagens e efeitos físicos. Depois, implementar adaptadores por família/firmware e testes de restauração de estado. A existência dos PDBs facilita esse trabalho, mas não substitui a validação dinâmica. A descoberta entregue é reproduzível e útil já; luz, SD, patrulha, fala e configuração avançada continuam explicitamente não validados.
