# Segurança

## Limites

Este projeto é para um computador pessoal confiável, na mesma rede da câmera. Não oferece autenticação multiusuário. Programas e usuários com acesso à sua conta local podem acessar configurações e vídeo.

RTSP e ONVIF podem trafegar sem criptografia na LAN. A proteção do painel não corrige vulnerabilidades do firmware, serviços administrativos da câmera, contas comprometidas ou acesso por nuvem/P2P do fabricante.

A configuração padrão liga HTTP e WebRTC somente a loopback. Os comandos do painel verificam Host, Origin quando presente e um token por processo. Esses controles reduzem requisições de páginas externas; não protegem contra software malicioso já executando na sua conta.

O modo WebRTC não usa STUN/TURN externo. Não altere os listeners para `0.0.0.0`, não encaminhe portas e não coloque o painel atrás de um proxy público sem projetar autenticação e autorização adequadas.

## Credenciais e dados

`settings.json`, `go2rtc.yaml`, binários, logs e capturas não pertencem ao repositório. No Linux, a instalação usa diretório 700 e arquivos de credenciais 600. No Windows, os arquivos herdam as permissões do perfil em `%LOCALAPPDATA%\CameraLocal\app`. Os cadastros e vínculos continuam lá após a desinstalação. A senha é necessária em texto no arquivo local para conectar à câmera; não é um cofre criptografado.

O endpoint de métricas mantém uma fila de 100 amostras em memória. Registros estruturados também são persistidos localmente por sessão, com lista fechada de eventos e valores, limites de tamanho, quantidade e retenção. Texto bruto de erros, URLs, senhas, SDP, imagens e áudio não são persistidos nesses registros. O supervisor dos serviços classifica a saída do go2rtc antes de gravar; arquivos de log brutos de versões anteriores podem conter informações privadas. Não há envio automático para serviços externos, gravação de vídeo ou coleta de imagens pelo projeto.

Há até 10 sessões por 7 dias, cada uma com arquivo de até 1 MiB e uma rotação. Cada um dos dois serviços tem o mesmo limite de tamanho e uma rotação, também diária. Diretórios de registros usam `700` e arquivos `600`. A exportação ZIP exige Host/origem local e token por processo e inclui apenas os arquivos de diagnóstico conhecidos, sem a configuração privada. A limpeza é executada durante o uso ou exportação; cópias baixadas e backups externos não estão sob essa retenção. Registros de sessões contêm horários e eventos de uso: continuam sendo dados privados, mesmo sem credenciais.

## Dependências

A versão e SHA-256 do go2rtc são fixados. Atualizações exigem revisão explícita desses valores e testes. O instalador não baixa scripts para executá-los via shell. A opção `--install-deps` instala Python e certificados pelos repositórios APT configurados no sistema, com seus mecanismos de assinatura e scripts de pacote. As demais etapas são executadas como o usuário local.

## Relatar problemas

Não publique senhas, tokens, imagens privadas, endereços públicos ou logs sem revisão. Para comunicar uma vulnerabilidade, use a opção **Report a vulnerability** na aba **Security** do GitHub, se disponível. Evite abrir uma issue pública com detalhes sensíveis.

## Descoberta e múltiplas câmeras

A descoberta envia no máximo dois probes WS-Discovery sem credenciais, com TTL 1, em uma interface escolhida. Em paralelo, em LANs `/24` a `/30`, envia dois broadcasts Yoosee UDP/8899, com recepção limitada a quatro segundos e 256 pacotes de até 1024 bytes. A recepção ONVIF dura até cinco segundos, aceita no máximo 256 datagramas e 32 resultados, e há intervalo mínimo de dez segundos entre buscas manuais. A busca periódica é opcional, fica suspensa quando há progresso de vídeo nos últimos 90 segundos e tem intervalo mínimo de cinco minutos. Não há consulta à nuvem.

A etapa RTSP verifica até 254 endereços privados da rede selecionada, vinculando as conexões ao endereço local dessa interface. Em redes maiores que `/24`, consulta somente o bloco `/24` deste computador. Usa a porta 554 e, se houver, a primeira porta RTSP diferente no cadastro, até 32 conexões simultâneas e um orçamento de sete segundos. Cada operação de socket tem timeout de 0,4 segundo; tarefas que já começaram podem terminar até 0,8 segundo após o orçamento. Envia somente `OPTIONS`, sem autenticar, ler vídeo ou seguir redirecionamentos. Lê até 4096 bytes por resposta e exige um status RTSP válido: uma porta aberta ou uma resposta HTTP não são suficientes. A lista combinada fica limitada a 32 resultados. Essa etapa também é executada quando a busca periódica estiver habilitada. Na recuperação automática, se a busca geral não confirmar a porta cadastrada, o app também consulta essa porta no IP que anunciou o ID Yoosee correspondente. As consultas adicionais usam a mesma interface, sem senha, em paralelo e com orçamento de um segundo.

Só são aceitos endereços IPv4 RFC1918 da sub-rede selecionada. Para respostas ONVIF, exige-se URL que aponta ao IP remetente da resposta e correlação com a consulta enviada. O parser rejeita DTDs, entidades e codificações XML com bytes nulos e respostas excessivas. Essas verificações reduzem destinos indevidos e consumo de recursos; não autenticam o anunciante.

O UUID ONVIF e o ID Yoosee são indícios de identidade, passíveis de imitação. A resposta Yoosee testada não ecoa o contador da consulta: validação de sub-rede, tipo, tamanho e janela de recepção limita escopo, mas não oferece autenticação ou correlação criptográfica. Nas novas instalações, a troca automática vem ativada e autoriza o uso da senha no novo endereço da rede escolhida quando o ID Yoosee e o MAC já registrados coincidem, sem conflitos, e a porta RTSP cadastrada responde. Nos demais casos, a mudança exige confirmação. É possível desativar a troca automática em Preferências. O MAC vem da tabela de vizinhos IPv4 alcançáveis do sistema e é salvo no arquivo privado durante a confirmação de um resultado ou quando o ID coincide no IP cadastrado. O MAC também pode ser imitado. Use essa opção somente em redes de confiança. IDs duplicados ou conflitantes no mesmo IP impedem vinculação; resultados expiram em dois minutos. Uma substituição física de aparelho com o mesmo IP também não pode ser autenticada criptograficamente pelos protocolos locais desta câmera: use uma LAN confiável. O projeto não oferece pinning de certificado de dispositivo ou proteção contra um invasor que já controle a rede local.

Um resultado apenas RTSP não declara identidade ONVIF e não é associado automaticamente a um cadastro. Pode ser escolhido com autorização explícita, equivalente a informar manualmente seu IP; ao salvar, as identidades anteriores não observadas são removidas. Um UUID ou ID Yoosee anunciado diferente do cadastro continua impedindo a vinculação pela descoberta. As portas observadas no resultado são aplicadas junto com o endereço; portas não observadas são preservadas.

A API do cadastro omite senhas. As operações exigem Host local, token por processo, JSON de tamanho limitado e validação de Origin quando presente; requisições marcadas cross-site são recusadas. O navegador não grava senhas em localStorage. O formulário permite manter uma senha existente sem devolvê-la ao cliente. Configurações privadas são gravadas por substituição atômica com permissão 600, e cada câmera tem credenciais próprias. Excluir um cadastro não apaga eventuais cópias antigas em backups, arquivos de importação ou logs.

O painel continua limitado à conta e computador locais: outros programas executados pela mesma conta podem ler os arquivos privados e acessar o go2rtc em loopback. Esta versão não adiciona acesso remoto ou autenticação multiusuário.

## Diagnóstico no painel

O diagnóstico exige o mesmo token e validação de origem das demais ações. Recebe apenas o ID cadastrado, nunca uma URL arbitrária, e consulta a porta RTSP configurada sem autenticar. As exceções de rede são convertidas em mensagens fixas; o painel não retorna seu texto bruto. Alertas do reprodutor usam códigos conhecidos, sem repassar o erro bruto ao aviso. A busca de endereços é uma operação separada, com os limites descritos acima.

## Vínculo e controle de spotlight

`yoosee-pairings.json` contém identificadores do cliente e material de enquadramento extraído de uma captura autorizada e do SDK verificado. É um arquivo privado (0600), externo à raiz estática, ignorado pelo Git. A API informa apenas se existe vínculo; não retorna seu conteúdo. PCAPs e payloads decodificados também não devem ser versionados ou publicados.

No Windows, se a descoberta direta expirar, o aplicativo pode repetir a consulta uma vez por broadcast na sub-rede selecionada de /24 a /30. A consulta não inclui credenciais. Só uma resposta do IP e ID esperados pode determinar a porta do controle. Os comandos continuam individuais.

O controle exige ID cadastrado, descoberta recente no endereço, porta anunciada e correspondência da resposta ao pedido. Essas verificações evitam destinos acidentais; não constituem autenticação contra um atacante da LAN. O checksum XOR GUTE não é uma assinatura. A implementação limita respostas, duração e concorrência e não renova tokens pela nuvem. Em erro de confirmação, uma nova consulta é necessária antes de repetir a alteração.

A consulta SD usa o mesmo vínculo e verificações de destino. Apenas datas e listagens são expostas pela API, em intervalos/páginas limitados, sem caminhos de arquivos arbitrários ou operações destrutivas. Horários e tipos de gravação são retornados ao navegador local, mas não gravados nos logs de sessão. A interface limpa resultados antigos após falhas e mudanças de seleção.

## Interfone local experimental

As rotas de interfone exigem o mesmo Host/Origin/token das demais alterações, além de um token aleatório por sessão e o ID da câmera cadastrada. O destino vem exclusivamente do cadastro e é conferido por descoberta antes da sessão. Não aceitam IP/porta fornecidos no pedido. Apenas uma fala pode ficar ativa; cada sessão dura no máximo 15 segundos e encerra por inatividade de 1,2 segundo.

Os blocos PCM têm tamanho exato de 2.240 bytes e sequência monotônica. As filas ficam limitadas a três blocos; áudio atrasado é descartado com encerramento. Voz, chaves e pacotes brutos não são gravados nos logs. A parada interrompe a captura no navegador e tenta enviar desativação do microfone e CLOSE por canais separados; uma queda abrupta do processo/rede pode impedir a confirmação. ACK de transporte, isoladamente, não prova reprodução sonora nem execução de um comando.
