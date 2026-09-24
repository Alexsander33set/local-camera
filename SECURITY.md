# Segurança

## Limites

Este projeto é para um computador pessoal confiável, na mesma rede da câmera. Não oferece autenticação multiusuário. Programas e usuários com acesso à sua conta local podem acessar configurações e vídeo.

RTSP e ONVIF podem trafegar sem criptografia na LAN. A proteção do painel não corrige vulnerabilidades do firmware, serviços administrativos da câmera, contas comprometidas ou acesso por nuvem/P2P do fabricante.

A configuração padrão liga HTTP e WebRTC somente a loopback. Os comandos do painel verificam Host, Origin quando presente e um token por processo. Esses controles reduzem requisições de páginas externas; não protegem contra software malicioso já executando na sua conta.

O modo WebRTC não usa STUN/TURN externo. Não altere os listeners para `0.0.0.0`, não encaminhe portas e não coloque o painel atrás de um proxy público sem projetar autenticação e autorização adequadas.

## Credenciais e dados

`settings.json`, `go2rtc.yaml`, binários, logs e capturas não pertencem ao repositório. A instalação usa diretório 700 e arquivos de credenciais 600. A senha é necessária em texto no arquivo local para conectar à câmera; não é um cofre criptografado.

O endpoint de métricas contém apenas uma fila limitada de amostras do navegador em memória. Não há envio automático para serviços externos, gravação de vídeo ou coleta de imagens pelo projeto.

## Dependências

A versão e SHA-256 do go2rtc são fixados. Atualizações exigem revisão explícita desses valores e testes. O instalador não baixa scripts para executá-los via shell. A opção `--install-deps` instala Python e certificados pelos repositórios APT configurados no sistema, com seus mecanismos de assinatura e scripts de pacote. As demais etapas são executadas como o usuário local.

## Relatar problemas

Não publique senhas, tokens, imagens privadas, endereços públicos ou logs sem revisão. Enquanto o projeto for privado, comunique problemas ao mantenedor pelo canal privado do repositório. Antes de publicar o projeto, habilite o recurso de relato privado de vulnerabilidades do GitHub.

## Descoberta e múltiplas câmeras

A descoberta envia no máximo dois probes WS-Discovery sem credenciais, com TTL 1, em uma interface escolhida. A recepção dura até cinco segundos, aceita no máximo 256 datagramas e 32 resultados, e há intervalo mínimo de dez segundos entre buscas. A busca periódica é opcional, a cada minuto. Não há varredura TCP de sub-redes ou consulta à nuvem.

Só são aceitos endereços IPv4 RFC1918 da sub-rede selecionada, com URL ONVIF que aponta ao IP remetente da resposta e correlação com a consulta enviada. O parser rejeita DTDs, entidades e codificações XML com bytes nulos e respostas excessivas. Essas verificações reduzem destinos indevidos e consumo de recursos; não autenticam o anunciante.

O UUID ONVIF é um indício de identidade, passível de imitação. Uma mudança de IP requer autorização explícita no painel antes de reaproveitar credenciais. IDs duplicados na busca impedem vinculação; resultados expiram em dois minutos. Uma substituição física de aparelho com o mesmo IP também não pode ser autenticada criptograficamente pelos protocolos locais desta câmera: use uma LAN confiável. O projeto não oferece pinning de certificado de dispositivo ou proteção contra um invasor que já controle a rede local.

A API do cadastro omite senhas. As operações exigem Host local, token por processo, JSON de tamanho limitado e validação de Origin quando presente; requisições marcadas cross-site são recusadas. O navegador não grava senhas em localStorage. O formulário permite manter uma senha existente sem devolvê-la ao cliente. Configurações privadas são gravadas por substituição atômica com permissão 600, e cada câmera tem credenciais próprias. Excluir um cadastro não apaga eventuais cópias antigas em backups, arquivos de importação ou logs.

O painel continua limitado à conta e computador locais: outros programas executados pela mesma conta podem ler os arquivos privados e acessar o go2rtc em loopback. Esta versão não adiciona acesso remoto ou autenticação multiusuário.

## Diagnóstico no painel

O diagnóstico exige o mesmo token e validação de origem das demais ações. Recebe apenas o ID cadastrado, nunca uma URL arbitrária, e consulta a porta RTSP configurada sem autenticar. As exceções de rede são convertidas em mensagens fixas; o painel não retorna seu texto bruto. Alertas do reprodutor usam códigos conhecidos, sem repassar o erro bruto ao aviso. A busca pontual de portas feita durante suporte não faz parte da busca automática do aplicativo.
