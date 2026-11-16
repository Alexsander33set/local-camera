# Yoosee mobile: luz, áudio, SD e descoberta no painel

Análise iniciada em 14/11/2026, continuada em 15/11/2026, do APK fornecido `yoosee-6-47-1.apk`.
SHA-256: `600a211f19c95745c09a9f11d3ea6b44bb9db736ef3edf92c15fae3a2fcd3fba`.
Manifesto identificado como pacote `com.yoosee`, versão `6.47.1`. O Motorola Android 10 conectado em 15/11 já tinha a mesma versão, `versionCode=6464`; não foi reinstalado o Yoosee. Posteriormente foi instalado o PCAPdroid autorizado para captura.

## Resultado e grau de confirmação

| Função | Evidência | Situação no camera-local |
|---|---|---|
| Descoberta LAN Yoosee | Pacote reconstruído a partir do PC; resposta real de 102 bytes, ID uint64 | Integrada às buscas manual/periódica e à recuperação de IP |
| Vídeo e áudio de escuta | RTSP existente, H.264 e PCMA/16000 observados na primeira análise | Fluxos existentes preservados |
| Retorno de áudio ao alto-falante | Extensão RTSP `USER_CMD_SET`; OPEN/CLOSE reais retornam 200 | CLI experimental, 300 ms de PCM zero enviados; som audível ainda não validado |
| Luz branca liga/desliga | APK, captura decodificada e comandos LAN com leitura posterior | Integrada e instalada; ciclo ligar/desligar confirmado pela câmera via API e interface |
| Brilho PWM | APK: tipos 20/21, UI percentual, capability `isSupportPWM` | Mapeado; suporte da câmera atual não comprovado |
| LED de status, IR/modo noturno | Propriedades distintas no modelo | Mapeadas; não equivalem ao spotlight |
| Expulsão | `Action.expelCtrl.stVal`, 2 ativa / 1 desativa | Mapeada no APK; usuário operou no Android, sem execução pelo painel |
| Estado/configuração do SD | `ProReadonly.tfInfo`, `ProWritable.recordParm` | Mapeados; consultas de propriedades ainda não implementadas |
| Listagem do SD | Captura Android e consultas independentes V2 | Datas e páginas de 50 registros integradas e instaladas no painel |
| Reprodução/download do SD | APIs nativas identificadas | Ainda não implementados |

A presença de uma função no APK não prova que todos os aparelhos a implementem. O app contém caminhos legados Gwell/P2P e caminhos IoTVideo/GDM, além de muitos tipos de câmera. Não há base para identificar essa família inteira como protocolo XM/DVRIP somente porque usa UDP/8899.

## Método e fontes reproduzíveis

JADX 1.5.6, obtido da [distribuição oficial](https://github.com/skylot/jadx/releases/tag/v1.5.6), decompilou os DEX. A execução terminou com **808 erros de decompilação**; as conclusões abaixo usam métodos legíveis e, no transporte, confirmação por símbolos/desmontagem ARM64.

Reprodução sem instalar nem executar o APK:

```sh
XDG_CONFIG_HOME=/tmp/yoosee-mobile/config \
XDG_CACHE_HOME=/tmp/yoosee-mobile/cache \
XDG_DATA_HOME=/tmp/yoosee-mobile/data \
JAVA_OPTS='-Xmx5g -Djava.util.prefs.userRoot=/tmp/yoosee-mobile/prefs' \
/tmp/yoosee-mobile/jadx/bin/jadx -j 4 -r --show-bad-code \
  -d /tmp/yoosee-mobile/decompiled "$HOME/Downloads/yoosee-6-47-1.apk"
```

Os caminhos Java abaixo são relativos a `decompiled/sources/`. O projeto não incorpora o APK ou suas bibliotecas binárias.

## Transporte dos controles: do JSON ao datagrama LAN

Cadeia identificada para comandos de passagem direta (*penetrate*):

```text
DevIotPenetrateApiImpl
  → JSON UTF-8
  → MessageMgr.sendMsgToDevice(deviceId, bytes, timeout=0, ..., needResp, ...)
  → MessageDomain.USER = 1, BuiltInCmd.INVALID = 255
  → MessageMgrInternal.nSendMsgToDevice (JNI)
  → iotvideo::MessageMgr::send_msg_to_device (ARM64 libiotvideomulti.so)
  → MessageHandle::send → sessão do SDK
```

A função nativa em `0x148a68` antepõe oito bytes ao conteúdo: domínio no byte 0, comando interno no byte 1, zeros nos bytes 2–3 e um valor uint32 LE nos bytes 4–7. Esse valor vem dos 32 bits inferiores de `gwbase::time::systemTime()` quando é solicitada resposta, ou zero caso contrário. Sua unidade e regras de unicidade ainda não foram estabelecidas. **Este é um cabeçalho interno de payload, não um datagrama LAN completo.** O enquadramento inferior foi posteriormente reconstruído e validado para a luz (seção GUTE abaixo). Outros caminhos, como playback, ainda dependem de investigação da sessão.

Outras funções identificadas no binário: `_send_data_to_dev` em `0x14a05c` chama `iv_send_passthrough_msg`; `_set_gdm_data` em `0x148dcc` chama `ivm_send_data_object_value`. Os endereços só valem para a biblioteca ARM64 deste APK. Isso confirma transporte próprio além de ONVIF/RTSP, A captura posterior confirmou GUTE na rota LAN para os tipos 11/12.

As propriedades usam outro caminho: `MessageMgrInternal.nExecuteModelCmd`. Ordinais na ponte JNI: `WRITE_PROPERTY=0`, `READ_PROPERTY=1`, `TAKE_ACTION=2`, `ADD_PROPERTY=3`, `DELETE_PROPERTY=4`. Esses ordinais **não são números de comandos UDP**. `IoTVideoInitializer.register` recebe ID e `accessToken`; `ConnectionMode` inclui `LAN(2)`. Logo, presença de conexão LAN não elimina a camada de sessão/autorização. Não se demonstrou que a senha RTSP substitui esse token.

As bibliotecas Android do APK dependem de JNI, Bionic e bibliotecas de mídia do fabricante; não são bibliotecas Linux x86_64 prontas para `ctypes`. O cliente independente implementa o subconjunto LAN observado para luz e listagem SD. Reprodução e propriedades do modelo exigem outros caminhos do SDK. Enviar esses JSONs à porta ONVIF/5000 ou à descoberta/8899 não foi estabelecido como válido.

## Luz branca e brilho

Fonte: `com/jwkj/compo_impl_dev_setting/iotvideo/api_impl/DevIotPenetrateApiImpl.java` e `com/jwkj/t_saas/bean/penetrate/`.

| Operação | Payload do comando de passagem direta |
|---|---|
| Ligar spotlight | `{"type":11,"data":{"whiteLightCtrl":1,"whiteLightStatus":0}}` |
| Desligar spotlight | `{"type":11,"data":{"whiteLightCtrl":0,"whiteLightStatus":0}}` |
| Consultar spotlight | `{"type":12}` |
| Ajustar brilho PWM | `{"type":20,"data":{"brightness":50}}` |
| Consultar brilho PWM | `{"type":21}` |

`whiteLightStatus:0` no comando de escrita corresponde ao valor inicial do campo da classe Java; o comando é `whiteLightCtrl`. Na consulta, o app lê `data.whiteLightStatus` (0/1). Na resposta à escrita, o app verifica retorno zero antes de considerar sucesso. Não confundir ACK de transporte com estado físico.

`MonitorFunctionBarVM.changeWhiteLight` testa `enableWhiteLight` (incluindo restrições de bateria) e escolhe a interface PWM somente se `isSupportPWM(deviceId)`. `WhiteLightSeekBarView` inicia com máximo 100 e mostra porcentagens; o construtor de payload aceita um inteiro sem impor limites. Portanto, 0–100 é a faixa da UI encontrada, não uma faixa confirmada para todos os firmwares. `MonitorViewVM.updateChangeWhiteLightBrightness` limita envios a aproximadamente um a cada 100 ms. Em um cliente próprio, consultar capability/estado antes de escrever e usar *read-modify-write* em estruturas compostas.

Há controles separados:

- `ProWritable.indicatorLight.setVal`: LED de status. `LightSettingVM.getIndicatorLight` preserva bits altos, limpa os quatro bits baixos e grava 2 para ligado ou 1 para desligado. Não sobrescrever a palavra inteira com 1/2.
- `ProWritable.videoParm.setVal.nightViewMode` e `ProWritable.nightViewModeV2.setVal.enable`: modos noturnos, dependentes de geração/capabilities. Não deduzir que sejam o spotlight.
- `ProWritable.whiteLightPlan.setVal.planEn`: habilitação de agenda; há `plan1`…`plan6` no modelo.
- `ProWritable.autoWhiteLight`: plano/automação com brilho e período; requer preservar os demais campos e interpretar horário/fuso.

No legado, `MediaPlayer.vRetNPCSettings` identifica settings 58 (agenda de luz), 79 (warm light), 82 (luz vermelha/azul de alarme), 84 (luz branca de alarme), 86 (estado/suporte de luz vermelha). Escritas passam por `MediaPlayer.iSetNPCSettings` em `no/a.java`. São settings distintos, não aliases dos tipos JSON 11/20; valores e flags não foram todos decodificados.

## Modo de expulsão

`MonitorFunctionBarVM.sendExpelMode` envia o escalar JSON `2` para ativar ou `1` para desativar, via `kits/dev_model/d.c`, ao caminho **`Action.expelCtrl.stVal`**. O wrapper usa `YooseeComposeModel.takeAction`; não é o comando penetrate tipo 11 do spotlight.

O estado é `Action.expelCtrl`, com `stVal` e `t`. A UI considera suporte quando o objeto existe, `stVal >= 1` e `t >= 0` (`eb/b.A2`). A contagem regressiva interpreta `t` como término em segundos Unix e subtrai `System.currentTimeMillis()/1000`. A duração prevista é 30 segundos quando a capability `EXPEL_30_SEC` (bit 21 no campo consultado por `eb/b.E`) está presente; caso contrário, 60 segundos. Essa é a previsão do aplicativo, ainda sem medição da câmera atual. O comando de ativação não carrega uma duração arbitrária.

Após callback de sucesso, o app atualiza otimisticamente o modelo e calcula o término local. Portanto, esse callback/contador não prova que sirene/luz executaram fisicamente. A interface também verifica a restrição de bateria antes de ativar. Em 15/11 o usuário informou ter ativado expulsão, entrado/saído das gravações e ligado/desligado spotlight no Yoosee Android; esse relato não equivale a captura decodificada dos comandos.

## Áudio bidirecional

### Caminho nativo do APK

`com/jwkj/iotvideo/player/intercom/AudioIntercomProxy.java` associa o intercomunicador ao `LivePlayer`: `nStartIntercom(player,callback)` / `nEndIntercom`. `AudioCaptureImpl.nSendAudioData(ByteBuffer,int)` entrega áudio ao nativo. Há controles separados de envio, AEC (eco), AGC (ganho) e NS (ruído).

`AudioFormat` contém `codecId`, `sampleRate`, `frameSize`, `channels`, `bitWidth`, `codecOption`. Defaults parciais: PCM, mono, 16 bits, opção 0; taxa e tamanho de frame são fornecidos. `AudioCodecId` tem PCM, G711A, G711U, G726, AAC, AMR, AD_PCM_A e OPUS. O codec de escuta do RTSP não basta para deduzir o de retorno.

### Alternativa RTSP confirmada parcialmente na câmera

A implementação primária de [realldz/yoosee-intercom](https://github.com/realldz/yoosee-intercom/blob/main/intercom.py) motivou um teste independente. O código de terceiros foi lido, não executado. A câmera firmware `37.00.14` respondeu a:

```text
USER_CMD_SET rtsp://<IP>/onvif0 RTSP/1.0\r\n
CSeq: 8\r\n
Content-length: strlen(Content-type)\r\n
Content-type: AudioCtlCmd:OPEN\r\n
\r\n
```

`Content-length` contém literalmente o texto acima; é uma extensão peculiar do firmware. Para fechar: URI `/onvif1`, CSeq 10, `AudioCtlCmd:CLOSE`. O teste também aceitou OPEN em `/onvif1`. Ambos retornaram `RTSP/1.0 200 OK`, CSeq correspondente, `Content-Length: 0`, sem solicitar senha. Nenhuma conclusão sobre outros comandos sem autenticação decorre disso.

O formato candidato da referência é PCM mono signed 16-bit little-endian, 320 bytes por bloco. O frame é `24 02 4c 01`, seguido de 12 zeros e 320 bytes PCM: comprimento 332 em little-endian, 336 bytes totais. A 8000 Hz, são 20 ms por frame; a 16000 Hz, 10 ms. Isso difere de RTSP interleaved genérico.

A ferramenta local [yoosee_audio_probe.py](../tools/yoosee_audio_probe.py) valida status e CSeq, limita respostas, duração, formato e ganho, não abre microfone e tenta CLOSE mesmo em falha. Aceita apenas câmera na LAN privada diretamente conectada. Sem argumentos opcionais, só negocia OPEN/CLOSE:

```sh
python3 tools/yoosee_audio_probe.py 192.168.1.2
python3 tools/yoosee_audio_probe.py 192.168.1.2 --silence-ms 300
# Opcional, produz som: WAV mono PCM s16le, 8 ou 16 kHz, até 30 segundos.
python3 tools/yoosee_audio_probe.py 192.168.1.2 --wav /caminho/voz.wav --gain 0.25
```

Executado: 15 frames de PCM zero a 8000 Hz (300 ms), OPEN e CLOSE aceitos. O socket aceitou os bytes; o dispositivo não fornece ACK de cada frame. **Não foi ouvido/medido áudio no alto-falante**, portanto taxa, reprodução efetiva, duplex simultâneo, eco e estabilidade prolongada permanecem não validados. O painel ainda não oferece push-to-talk.

## Cartão SD

Fonte: `com/jwkj/t_saas/bean/ProReadOnly.java`, `ProWritable.java`, `kits/dev_model/h.java` e `com/jwkj/iotvideo/player/playback/`.

| Recurso | Caminho/valores encontrados |
|---|---|
| Estado/capacidade | `ProReadonly.tfInfo.stVal`: `stat`, `total`, `remain`, `insertTime`, `formatTip` |
| Estado SD | Constantes: 0 ausente; 1 normal; 3 erro; 5 gravação cíclica |
| Modo de gravação | `ProWritable.recordParm.setVal.mode`: 0 manual, 1 agendada, 2 alarme |
| Sobrescrita cíclica | `ProWritable.recordParm.setVal.loop` |
| Duração | `ProWritable.recordParm.setVal.dur`; unidade/faixa não confirmadas |
| Agenda/dia inteiro | `.plan`, `.alldayEn` no mesmo objeto |
| Qualidade SD | `.tfVideoRes`: 0 FHD, 1 HD, 2 LD, -1 não suportado |
| Gravar áudio | `.recordAudioEn`, independente do intercomunicador |

Não atribuir unidades a `total`/`remain` sem verificar a conversão da UI ou uma resposta real. Não construir atualização do objeto inteiro com zeros para campos desconhecidos: no modo AP o app pode enviar o objeto completo em vez da folha `.setVal.*`.

`PlaybackFileImpl` expõe operações JNI distintas: ordinal 0 lista arquivos, 1 lista datas, 2 exclui, 3 lista tipos. `PlaybackListCfg` recebe `deviceId`, canal byte, início/fim, página, quantidade, filtro, `recOpts`, ordem, timeout e versão. Defaults: canal -1, 500 itens/página, filtro vazio, `recOpts=0`, ordem descendente, timeout 0 (padrão SDK), protocolo V2. `VSdcardPlaybackVM` multiplica segundos Unix por 1000 ao construir a configuração: nesta API Java, os limites de tempo são **milissegundos**. Não reutilizar essa unidade indiscriminadamente em outros comandos.

`BuiltInCmd` fornece uma segunda camada de códigos: lista V1=0, pausa=1, retomar=2, seek=3, início=4, listas V2/V3=16, fim de arquivo=17, datas=18, download info=19, cancelar=20, pedido=21, erro=22, dados=23, velocidade=24, estratégia=25, thumbnail=26/27, exclusão=28/29. São comandos internos dentro da sessão, sem equivalência direta com os ordinais JNI acima.

`SDPlaybackPlayer` permite selecionar arquivo e alterar velocidade; a capacidade de download existe separadamente. Formatação (`Action.formatTFCard`) e exclusão foram apenas identificadas, não executadas nem expostas no painel. Nenhum arquivo do cartão foi alterado.

## Outros recursos e operação prolongada

O APK ainda contém: consulta de dispositivo (penetrate tipo 5), presets (6), sincronismo de horário (9), consulta de RTSP (42), controles de volume/audioMode, orientação de vídeo, anti-flicker, detecção e áreas, parâmetros de eventos e ONVIF enable. Há também alterações de Wi-Fi/credenciais, reset, desvinculação e OTA; não são probes de capabilities e não foram testados. Prefixos e grafia de modelo são significativos: `recordParm` e `videoParm`, não `recordParam`/`videoParam` nos caminhos de transporte.

Para uso contínuo:

1. Identificar por ID Yoosee/UUID, mantendo IP como endereço mutável. Reservar DHCP por MAC no roteador reduz trocas; a descoberta continua necessária após mudança de roteador/rede. Não foi alterado o DHCP nesta análise.
2. Usar a busca periódica existente (mínimo 5 min, suspensa com vídeo em progresso recente). O anúncio não deve enviar senha nem iniciar vídeo. Após falha, redescobrir e pedir confirmação para migrar credenciais.
3. Consultar capabilities antes de oferecer funções. Respeitar bateria/sono; o APK recusa certos comandos com erro 20161 no modo de bateria esgotada.
4. Separar taxa/codec de escuta e de retorno. Encerrar intercomunicador ao soltar o botão, perder conexão ou fechar a página; não acumular áudio para transmitir muito depois.
5. Para SD, paginar intervalos curtos, tratar fuso/relógio e consultar estado/espaço. Habilitar loop conscientemente e nunca usar formatação como recuperação automática.
6. Ler o estado após escrita e manter logs sem senha/token ou conteúdo audiovisual. Aceitação de transporte não garante mudança física.

## Integração de descoberta entregue

`camera_local/yoosee_discovery.py` é usado pelo backend e pelo CLI antigo. ONVIF e Yoosee rodam em paralelo; RTSP complementa os resultados. A câmera local foi encontrada com o mesmo ID de 64 bits da análise anterior e porta RTSP 554, mesmo sem anúncio WS-Discovery.

O catálogo versão 3 guarda `yoosee_id` como string decimal separada de `identity` (UUID ONVIF); migra v2 preservando senha e UUID. Um resultado corresponde ao cadastro se ao menos um identificador coincide e nenhum é contraditório. IDs repetidos/contraditórios bloqueiam vinculação. A troca de IP requer a confirmação já existente no painel e atualiza vídeo/controle juntos. Identidades não observadas são removidas ao trocar de destino; anúncios não são autenticação.

Para novos cadastros, a primeira vinculação deve ser feita em **Câmeras → Atualizar endereço → Buscar câmeras**. Escolha a câmera identificada por Yoosee e confirme. Depois, o mesmo ID em outro IP aparece como possível novo endereço. O código não associa automaticamente uma senha existente a um anúncio apenas por ocupar o IP antigo.

## Limite técnico restante

Descoberta e spotlight estão implementados e testados no aparelho presente. A luz funciona com uma associação privada extraída da captura autorizada; a validade desse vínculo após logout, reset ou mudanças de conta ainda não foi medida. O checksum GUTE não autentica o aparelho. A listagem SD também funciona independentemente. Reprodução/download, propriedades do modelo e expulsão ainda não têm implementação funcional no painel. O intercomunicador aceita o transporte RTSP experimental, mas ainda exige confirmação da reprodução no alto-falante.

## Continuação: autenticação LAN e encaminhamento nativo (15/11)

O usuário confirmou que luz e SD funcionam no Yoosee Android. A investigação está passando de análise estática a observação desse cliente, sem instalar APK modificado.

A ponte `P2PAlgorithmProxy.nCheckDevicePwd(deviceId,pwd)` foi desmontada no ARM64 em `0x1a5c5c`: chama `iv_check_set_lan_device_pwd(deviceId,pwd,NULL)`. O terceiro argumento distingue verificação de mudança de senha; a verificação passa NULL. No PC, a mesma função está em VA `0x180127cc0`. O ramo com nova senha chama `giot_eif_send_modify_lan_pwd`; sem nova senha, chama `giot_eif_send_check_lan_pwd`. Esses ramos foram apenas analisados, não invocados.

No PC, o retorno depende do SDK inicializado e de seu modo de acesso. Portanto, chamar a função isoladamente não estabelece sessão. O bloco `iot_video_init_param_s` tem 452 bytes no PDB deste build, com `access_id`, ponteiro/tamanho de token, DNS, tipo de dispositivo e callbacks. O layout tem alinhamento específico; não deve ser transportado diretamente para Android/Linux. A credencial LAN é uma camada adicional cuja equivalência com a senha NVR ainda precisa ser observada, não presumida.

`giot_eif_send_passthrough_msg` (VA `0x18015b1b0`) monta um envelope inferior com tipo `0xb97f`, comprimento de payload + 52, IDs de origem/destino, identificador de mensagem de 31 bits e comprimento de payload. O SDK seleciona a rota LAN pela tabela de descoberta, podendo também encaminhar pela infraestrutura de sessão. Foram vistos flags separados para rota LAN e servidor; a continuação abaixo reconstruiu o modo 1 de proteção/enquadramento. Esse achado explica por que o JSON não basta e oferece um ponto preciso para comparar capturas.

O SDK PC expira endereços da tabela LAN após cerca de 3 segundos sem atualização e remove entradas após cerca de 6 segundos (`lst_devinfo_proc`, comparações 0xBB8/0x1770). Esses tempos são do cache interno do SDK, não recomendação para inundar a rede nem necessidade do painel: o cadastro persistente usa o ID, enquanto cada busca obtém uma fotografia recente da rede.

A aplicação Android tem um adaptador de logs com tag `GwellLog` (`a5/a.java`), e métodos relevantes registram comandos e respostas. A tentativa via ADB foi restrita ao processo Yoosee e aos eventos de luz/SD/intercomunicador. Um build de produção pode omitir esses logs; conexão ADB não garante acesso ao conteúdo privado do app nem captura do transporte nativo.

### Resultado da observação USB em 15/11

ADB autorizado e processo `com.yoosee` acessível. A coleta de 180 segundos recebeu 321 linhas do processo, mas nenhum evento selecionado de luz/SD/intercomunicador. Uma leitura posterior do buffer, incluindo `expel`, também não encontrou esses eventos. Não se conclui que os comandos falharam: o usuário confirmou a operação na interface.

O build usa `XlogAdapter`, com console condicionado ao flag de build `o7.a.f88990k`. Foram copiados somente os logs do próprio Yoosee, com permissões locais 0600 em `/tmp/yoosee-mobile/`. A fotografia do arquivo diário Xlog tinha 1.075.398 bytes, inteiramente enquadrados em 23 registros: dois de tipo `0x06` e 21 de tipo `0x07`. Segundo o [decodificador oficial Mars](https://github.com/Tencent/mars/blob/master/mars/xlog/crypt/decode_mars_crypt_log_file.py), `0x07` usa ECDH/secp256k1, TEA e descompressão. A chave pública embutida no APK difere da chave de exemplo do Mars; a chave privada correspondente não está disponível nesta análise. `run-as com.yoosee` foi recusado pelo Android porque o pacote não é debuggable. Nenhum root, patch ou reinstalação do Yoosee foi feito.

### Captura PCAPdroid concluída

PCAPdroid 2.0.2 oficial instalado após autorização, APK SHA-256 `eb437cbe10e2c7e332c06d7401d8f9036c3722747f541e6e231d1bd9ab6dbffc`. Captura filtrada por `com.yoosee`, VPN local sem root/TLS MITM, interrompida pelo usuário. O PCAP clássico DLT_RAW contém 10.976.406 bytes e aproximadamente 99,53 segundos. O analisador identificou 14.252 pacotes IPv4 TCP/UDP, dos quais 13.836 eram UDP entre app e câmera. A [documentação oficial](https://emanuele-f.github.io/PCAPdroid/quick_start) explica que o modo VPN reconstrói cabeçalhos de transporte/IP; não se deve confundir o IP virtual do app com o endereço Wi-Fi físico.

Foram decodificados **148 frames GUTE modo 1**, todos com checksum válido e recodificação idêntica byte a byte: 8 do tipo A4, 72 B9 e 68 BA. Os demais protocolos/pacotes não estão cobertos pelo codec. Captura, conteúdo decodificado e vínculo privado permanecem fora do repositório. `tools/yoosee_gute_capture.py` produz somente metadados permitidos de luz/SD, sem IDs de conta, vídeo, áudio ou payloads brutos.

### GUTE modo 1 e controle de spotlight

A desmontagem da `IOT_LIB.dll` foi correlacionada com os pacotes reais. A implementação independente está em `camera_local/yoosee_protocol.py`:

- RC5 com palavras de 32 bits, blocos de 8 bytes e **6 rounds**. Cabeçalho fixo de 24 bytes; comprimento uint16 LE no offset 2.
- A proteção do payload usa uma chave derivada de campos do próprio frame. O ID de transporte usa uma constante do SDK extraída somente da DLL com hash conhecido. Nenhuma biblioteca proprietária ou constante é distribuída no projeto.
- O checksum XOR cobre palavras completas e **não é autenticação criptográfica**. Bytes finais parciais ficam fora dele.
- **Offset 20 é um campo de opções**, incluindo compressão, e não um contador livre. Uma tentativa inicial sem resposta alterava esse campo incorretamente; a falha não comprovava ausência de autenticação.
- Envelope B9: destinos/origens uint64 nos offsets 28/36, ID de mensagem em 44, tamanho do payload em 48, domínio/comando em 52/53 e correlator uint32 em 56; JSON começa em 60.
- ACK de 32 bytes conserva identidade/nonce do frame recebido, usa flags `11 02` nos offsets 22/23 e tamanho interno 4 em 24.
- A resposta de descoberta de **102 bytes** anuncia a porta de controle como uint16 LE no offset **44**. A porta de origem da resposta de descoberta é diferente e não deve ser reutilizada como porta de controle.

Na captura, tipo 11 com `whiteLightCtrl=1` retornou `{"type":11,"err":0}`, e tipo 12 confirmou `whiteLightStatus=1`; o desligamento retornou sucesso e estado 0. O aparelho usa **`err`**, embora uma entidade Java genérica declare `errCode`. O cliente aceita os dois, exigindo zero explícito.

O cliente Linux foi testado com IDs de mensagem/correlação novos e sem Android conectado: consulta inicial 0, escrita 1, leitura 1, restauração 0, leitura 0. Depois da instalação, os botões reais do painel repetiram consulta → ligar → desligar e confirmaram os estados retornados pela câmera. Não houve observação visual independente da lâmpada nesta etapa.

`camera_local/yoosee_control.py` faz descoberta unicast antes de cada operação, exige ID Yoosee igual ao cadastro, usa a porta anunciada e limita tempo/quantidade de respostas. A resposta precisa corresponder ao remetente, IDs, tipo e correlator do pedido. Após escrita, há leitura do estado. Se a confirmação falha, o painel limpa o estado conhecido e exige nova consulta; não exibe sucesso otimista. O vínculo é local ao ID Yoosee e continua válido no cadastro após uma atualização confirmada de IP, sem fixar a porta UDP.

### SD observado na captura

Domínio interno 0, comandos 16 (arquivos V2/V3) e 18 (datas). Uma resposta continha 10 datas; outra, página 1 de 2, continha **145 entradas** do tipo `allday`. Isso confirma respostas reais do Android, não uma listagem independente completa.

O payload de arquivos V2 começa com versão (1 byte), índice de pacote, página, número de páginas e quantidade (quatro uint32 LE), base temporal (uint64 LE) e quantidade de tipos (1 byte): 26 bytes. Seguem nomes de tipos com 17 bytes e entradas de 9 bytes (`uint32 offset`, `uint32 duração`, `uint8 tipo`). A resposta observada tem exatamente `26 + 17 + 145*9 = 1348` bytes. A unidade foi confirmada combinando o parser ARM64 (multiplica base+offset e duração por 1000) com `entity/PlaybackFile.java`: `startTimeMS`, `endTimeMS` e `durationMS` dividem os campos internos por 1000. Portanto, base, offset e duração no payload V2 são **milissegundos**. O parser rejeita payloads incompletos.

As primeiras consultas de arquivos, com página/tamanho herdados da captura, não receberam resposta correspondente. A continuação com descoberta recente, opções do frame controladas e páginas menores confirmou que **a listagem não exige iniciar playback/MTP**: consulta de datas e páginas 0/1 de 50 arquivos retornaram dados. Não foi isolado um único fator para a falta de resposta inicial; ela não prova necessidade de sessão.

`camera_local/yoosee_sd.py` implementa somente comandos 16/18, com 50 itens/página, limite de um dia para arquivos e 32 dias para datas. Uma página precisa ter enquadramento completo, quantidade/tipos válidos e marcador de último pacote. O painel consulta por ação do usuário, apresenta fuso do navegador, horários, duração e tipo; limpa os resultados ao trocar data/câmera ou receber erro. Não há reprodução, download, exclusão ou formatação. O dia 14/11 retornou 27 páginas; foram consultadas páginas 0 e 1, não todas as gravações.

Reprodução técnica da consulta de uma página:

```sh
python3 tools/yoosee_sd_list.py \
  --config "$HOME/.local/share/camera-local/settings.json" \
  --camera camera --date 2026-11-14 --page 0 --timezone America/Sao_Paulo
# Para os dias do mês, acrescente --dates (limites de datas do dispositivo em UTC).
```

O CLI emite metadados privados de horários de gravação; não publique sua saída. Nenhum arquivo do cartão foi alterado.

## Validação da integração instalada

Passaram 60 testes Python e 23 testes Node de interface/stream, além dos checks do player. Uma instalação isolada com binário real do go2rtc passou por HTTP, descoberta combinada e encerramento. A instalação de uso foi atualizada preservando cadastro, senha e preferências; backup privado em `~/.local/share/camera-local/backups/before-yoosee-20261114-225651/`. O ID foi vinculado ao mesmo aparelho já cadastrado no mesmo IP, correlacionado com a pasta do cliente Yoosee. Não houve migração de credenciais para outro destino.

Após a atualização, o go2rtc voltou a receber bytes de vídeo. A interface real no navegador mostrou a câmera, o identificador Yoosee e um único resultado combinado da busca. Não foi forçada uma troca de IP via DHCP; esse cenário foi coberto por testes automatizados de cadastro/rebind, com credenciais preservadas e ambos os destinos de vídeo/controle atualizados.

### Validação do spotlight instalado

Em 15/11, passaram **72 testes Python**, **25 testes Node**, além dos checks do player. Os testes incluem vetores independentes RC5 do RFC 2040, fixture sintética, checksum/enquadramento, correspondência de respostas, porta anunciada, ID divergente, erros de escrita, readback, sigilo do vínculo, proteção HTTP e estados atrasados/erros da interface. O ciclo real do painel foi concluído com a luz novamente desligada.

A instalação preservou integralmente o cadastro e guardou backup em `~/.local/share/camera-local/backups/before-spotlight-20261115-165026/`. `yoosee-pairings.json` tem permissão 0600 e fica fora dos arquivos servidos pelo HTTP. O ensaio ainda não estabelece estabilidade de dias/semanas nem compatibilidade com outros modelos.

### Continuação: SD instalado e consultas adicionais

Após integrar o SD, passaram **76 testes Python** e **27 testes Node**, além dos checks do player. A instalação real preservou as configurações, com backup `~/.local/share/camera-local/backups/before-sd-list-20261115-214432/`. No navegador foram confirmados os dias do mês e a passagem da primeira para a segunda página, ambas com 50 registros. O vínculo privado é compartilhado pelos controles Yoosee e não é exposto pela API.

A consulta penetrate tipo 5 retornou os campos `ssid`, `ipv4` e `mac` (valores mantidos privados). Tipos 21 (PWM) e 42 não retornaram resposta correspondente no prazo; não se concluiu suporte/ausência de suporte com esse resultado.

A leitura GDM B7 de `ProReadonly.tfInfo`, reconstruída a partir de `giot_eif_get_gdm_data_object` (PC VA `0x180158890`), recebeu somente ACK de transporte com erro zero, sem objeto de resposta. Estado/capacidade do cartão continuam não implementados. O cabeçalho de B7 não é o envelope B9 usado na listagem.

No ensaio de retorno de áudio foram enviados 60 frames (1,2 s, 8 kHz) com dois tons baixos; OPEN/CLOSE retornaram 200. A escuta RTSP paralela recebeu 348 pacotes PCMA/16000, mas a análise de energia não confirmou os tons. O usuário não estava perto para escutar; não houve validação auditiva. O material de medição ficou privado em `/tmp`, sem incorporar gravações ao projeto.

## Interfone MTP: captura, sessão independente e painel (16/11/2026)

A primeira tentativa de captura do interfone terminou antes da concessão da permissão de microfone no Android. A segunda capturou **28 blocos de áudio, com sete frames AMR por bloco (196 frames)**, além do anúncio de formato e das transições de microfone ligado/desligado. O analisador `tools/yoosee_mtp_capture.py` relata somente contagens e parâmetros permitidos; não exporta voz, IDs ou chaves.

### Transporte e abertura

- Envelope UDP `c0 10`, com seis bytes antes dos segmentos KCP; comprimento reconstruído de `byte3 << 3 | byte2 & 7`. O checksum cobre o campo de tamanho e 12 palavras de 16 bits rotacionadas do início do segmento; não autentica o emissor.
- KCP usa cabeçalho de 24 bytes. ACKs podem compartilhar um datagrama e não devem ser classificados como áudio. Deduplicação precisa incluir conversa/canal, além da sequência.
- O canal de comandos usa `link_id XOR 0x80000000`; o canal de mídia usa `link_id`.
- GUTE A4 anuncia IDs de origem/destino, link e chave RC5 de oito bytes no offset 120. A implementação gera link, stream, nonce e chave novos a cada sessão. O vínculo privado já existente fornece as identidades; **não é necessário reproduzir um pacote capturado nem manter o Android aberto**.
- A câmera envia `c0 90` com uma requisição de medição/conectividade. Responder a esse pedido foi necessário para receber a aceitação do stream. A resposta é limitada ao IP/porta descobertos, link e IDs esperados.
- TLV tipo 3 transporta INITREQ=1, ACCEPT=2, REJECT=3, CLOSE=4 e START=6. START usa o canal de mídia; INITREQ/CLOSE usam o canal de comandos. O comprimento observado é 76 bytes no cliente e 80 na resposta da câmera.

`tools/yoosee_mtp_probe.py --config <settings.json> --camera <id-interno>` abre uma sessão nova e envia CLOSE, sem transmitir áudio. No ensaio independente, abertura e ACK de encerramento foram confirmados. O teste final desse caminho recebeu nove pacotes/658 bytes, sem pacotes inválidos.

### Áudio e mensagens de microfone

TLV tipo 4, flags 2, contém mídia protegida por RC5 de seis rounds e a chave da sessão. Somente blocos completos de oito bytes são cifrados; a cauda permanece sem cifra. A mídia interna começa por `ff ff ff 88` e usa cabeçalhos de 28 bytes:

- Tipo 1: anúncio `sAVInfoType`, codec 5 (AMR), opção 0, mono, código de largura 1, taxa anunciada **16000** e **160 amostras por frame**.
- Tipo 3: mensagem de usuário em sequência. Domínio 0/comando **50** com nove bytes informa microfone ativo (1) ou inativo (0).
- Tipo 0: quantidade de frames uint16 em 6, comprimento de vídeo em 8, timestamps uint64 em 12/20, tabela de tamanhos uint16 a partir de 28 e dados. No envio observado, o vídeo tem comprimento zero e cada frame AMR tem 32 bytes, iniciando por `0x3c`.

O bloco de sete frames ocupa 270 bytes incluindo TLV; anúncio+microfone ligado ocupa 69 bytes; microfone desligado ocupa 41. Os timestamps observados variam em microssegundos e os blocos chegam aproximadamente a cada 70 ms.

O anúncio de 16 kHz é uma particularidade observada neste caminho do aplicativo. O formato AMR-NB convencional usa 8 kHz/160 amostras por frame; a integração preserva os parâmetros do Android e sua cadência. A API do codificador de sistema foi conferida na [implementação oficial do FFmpeg para libopencore-amr](https://ffmpeg.org/doxygen/trunk/libopencore-amr_8c_source.html). Não se deve inferir suporte genérico a AMR de 16 kHz em outros dispositivos.

### Validação audível e integração instalada

O CLI `tools/yoosee_mtp_tone.py` exige `--send-tones` e gera somente dois tons sintéticos baixos, sem acessar microfone ou reutilizar voz capturada. A câmera confirmou 120 frames, parada de microfone e CLOSE; **o usuário confirmou ter ouvido os dois bipes**.

A implementação foi integrada ao painel em **Interfone → Falar pela câmera**. O navegador solicita o microfone após clique explícito, usa AudioWorklet/PCM mono de 16 kHz e envia blocos de 2.240 bytes ao servidor local. O servidor codifica AMR, cria uma sessão MTP independente e envia áudio. **O usuário testou o botão com seu microfone e confirmou ouvir a própria voz no alto-falante da câmera.**

Um teste adicional do painel usou uma fonte silenciosa sintética do navegador (sem captar ambiente): **214 blocos de áudio**, todas as requisições HTTP com sucesso, parada automática aos 15 segundos, trilhas de áudio encerradas e CLOSE confirmado. O vídeo continuou recebendo bytes após o ensaio.

A instalação foi atualizada com cadastro e vínculo privado preservados. Backup: `~/.local/share/camera-local/backups/before-intercom-20261116-120507/`. A biblioteca `libopencore-amrnb0` já estava presente; não foi instalado outro pacote para essa etapa. Capturas e voz decodificada continuam fora do repositório.

### Limites operacionais

O interfone permanece **experimental**, validado no firmware 37.00.14. Cada fala dura até 15 segundos; o servidor encerra após 1,2 segundo sem blocos e permite uma única sessão. Fila de três blocos, idade máxima de 250 ms, números de sequência, limites de pacotes/bytes e retransmissões curtas evitam crescimento ilimitado ou reprodução de fala antiga. A implementação cobre esse uso curto na LAN, não constitui uma implementação completa de KCP para transmissão contínua.

O navegador encerra a captura ao parar, trocar de câmera/rota, ocultar a aba, perder foco ou atingir o limite. Parada de mídia e CLOSE usam canais separados; falhas de rede/processo ainda podem impedir confirmação. A recepção de som continua no player de vídeo, com seu atraso. Não foram validados cancelamento de eco em todos os navegadores, estabilidade de dias/semanas, funcionamento sem internet após expiração do vínculo, nem outros modelos.

**Situação ao concluir o interfone:** reprodução e download SD ainda estavam pendentes; veja a continuação abaixo. A descoberta por identidade, spotlight e consultas paginadas do SD permanecem disponíveis.

Validação final desta etapa: **92 testes Python**, **32 testes Node** e checks do player aprovados; `git diff --check` sem erros. Os testes novos cobrem enquadramento/checagem MTP, separação dos canais, ordenação/duplicação, correlação da sessão, limites de fila, descarte por atraso, parada por inatividade/duração, limpeza após falhas, autorização HTTP, permissão negada/cancelada no navegador e respostas atrasadas após navegação. A conferência dos fontes não encontrou os valores privados do vínculo.


## Continuação: arquivo SD original por MTP (16/11/2026)

O SDK PC separa playback (conexão tipo 2) de `PlaybackFileDownloader` (FILE_DOWNLOAD, tipo 6). A implementação usa o segundo caminho para obter um MP4 original completo e então reproduzi-lo no navegador. Não precisa reutilizar a sessão do Android nem usar RTSP para ler o cartão.

Na DLL verificada, `PlaybackFileDownloader::Impl::start` está em VA `0x180091890`, `set_opt_conn_params` em `0x180091790`, `on_rcv_file_info` em `0x180091040` e `on_rcv_file_data` em `0x1800909f0`. O tipo PDB `__iv_file_info` (0x83B3) contém fileTime u64 no offset 0, fileSize u32 no 8, sendSize u32 no 12 e nome com comprimento u16 no 16. `trans_proto_v1::packing_file_data` (`0x1800e0010`) confirma o cabeçalho de 28 bytes, tipo 4 e comprimento u16 no offset 6.

Parâmetros implementados e validados:

- A4: conn type 6 no offset 136, canal observado 1 no 140, userdata de 32 bytes no 144; userdata = `<QI` (start_ms, offset zero) + 20 bytes zero.
- INITREQ/TLV3: tipo 6 no offset 16, canal 1 no 20 e a mesma userdata no 24. Após ACCEPT, START (6) no canal de mídia, sequência zero.
- TLV4 recebido com flags 1 usa RC5 de seis rodadas com a chave nova de oito bytes da sessão; blocos completos de oito bytes protegidos e resto literal. O fluxo interno atravessa limites de TLVs/KCP.
- Tipo interno 3, comando 19: informações `<QIIH` e nome. Horário precisa corresponder à seleção; fileSize == sendSize para offset zero. Nome é validado pelo comprimento, nunca utilizado como caminho.
- Tipo interno 4: dados originais do arquivo; foram observados blocos de 30.692 bytes divididos em vários TLVs. Recepção termina no tamanho exato, seguida de CLOSE no canal de comandos.

A transferência independente entregou **419.513 bytes**, exatamente o total anunciado, em cerca de um segundo, com CLOSE confirmado. O arquivo contém `ftyp`, `mdat`, `free`, `moov`, vídeo `avc1` e áudio `mp4a`. Uma tentativa inicial não recebeu ACCEPT dentro do prazo; foi encerrada e uma nova sessão independente funcionou. A UI informa falha e permite nova tentativa, sem reconexões ilimitadas.

No painel instalado, o botão **Reproduzir** entregou uma gravação com duração de **65,98 s**, resolução **640×360**, readyState 4, quadros decodificados e relógio avançando. A busca temporal foi exercitada. O player usa o MP4 original recebido, sem transcoder. Capturas, MP4s e material do vínculo ficam fora do Git.


O botão **Baixar MP4** também foi exercitado no navegador: o arquivo salvo em Downloads teve **392.964 bytes** e SHA-256 idêntico ao corpo recebido pela API para aquela seleção. O cache privado do servidor ficou vazio após a entrega, com diretório 0700. A gravação usada no painel difere da usada no ensaio independente acima, pois a lista da interface respeita o fuso local.

A instalação preservou cadastro e vínculo, com backup `~/.local/share/camera-local/backups/before-sd-media-20261116-172636/`. Validação: **105 testes Python**, **38 testes Node**, checks do player e teste real de reprodução, busca temporal e download. Os testes cobrem fragmentação/reordenação/duplicação, identidade/tamanho do arquivo, estrutura MP4, seleção expirada após mudança de IP, cache privado, autorização HTTP e cancelamento de respostas atrasadas. Não houve exclusão ou formatação de arquivos no cartão.
