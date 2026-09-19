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
