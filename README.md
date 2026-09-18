# Câmera local

Vídeo de câmeras RTSP e controles de movimento no navegador, sem depender do aplicativo do fabricante para o uso diário. Instalação por usuário no Linux, interface em português e acesso restrito ao próprio computador.

**Em desenvolvimento.** Testado com uma câmera genérica que usa Yoosee, identificada via ONVIF como `Technology / IPC`, firmware `37.00.14`. Isso não implica compatibilidade com todas as câmeras Yoosee ou ONVIF. O controle de spotlight não foi implementado.

## O que funciona

- Vídeo principal e fluxo de menor resolução, usando go2rtc.
- Reprodução MSE com reserva inicial de aproximadamente dois segundos.
- Limpeza do buffer baseada na posição reproduzida, recuperação de lacunas e reconexão.
- Passos curtos para cima, baixo, esquerda e direita no perfil Yoosee testado.
- Envio automático de parada; `Esc` também envia parada.
- Modos Original e WebRTC experimental para diagnóstico e comparação.
- Métricas do navegador mantidas apenas em memória local, sem imagens ou gravações.

A implementação ONVIF deste firmware é parcial. A câmera pode aceitar um pedido sem executar a ação e não confirma o comando Stop. Os controles não substituem um mecanismo de segurança física.

## Requisitos e compatibilidade

| Item | Situação |
| --- | --- |
| Linux x86-64 | Testado no Zorin OS 18.1 |
| Linux ARM64 | Instalador disponível; ainda não validado em hardware |
| Python | 3.10 ou superior; apenas biblioteca padrão |
| Navegador | Precisa de H.264 e Media Source Extensions; WebRTC é experimental |
| Windows e macOS | Ainda não suportados pelo instalador |
| Câmera | RTSP habilitado e acessível pela mesma LAN |
| Movimentação | Perfil Yoosee específico; configurável e opcional |
| Spotlight, cartão SD, áudio bidirecional, presets | Não implementados |

O computador pode estar no cabo e a câmera no Wi-Fi. Os dois devem conseguir se comunicar na rede; redes de convidados e isolamento de clientes podem impedir isso.

## Instalar

Clone este repositório e execute na pasta do projeto:

```sh
python3 install.py
```

O instalador solicita o IP da câmera, o usuário e a **senha RTSP/NVR**, sem exibir a senha. A senha da conta Yoosee pode ser diferente. Ele pergunta se o perfil de movimento deve ser habilitado.

Se o RTSP ainda estiver desabilitado, ative **NVR Connection / Conexão NVR** nas configurações da câmera no Yoosee. Não é necessário redirecionar portas no roteador.

O instalador baixa o **go2rtc v1.9.14** da distribuição oficial e confere um SHA-256 fixado no código. Não usa `sudo`, não modifica o firmware e não cria regras no roteador.

Depois, abra **Câmera local** no menu de aplicativos ou execute:

```sh
~/.local/share/camera-local/abrir-camera
```

O painel usa `http://127.0.0.1:1985/`. O atalho inicia os serviços; abrir apenas a URL não os inicia após reiniciar o computador.

## Configuração avançada

As credenciais ficam em `~/.local/share/camera-local/settings.json`, fora do checkout, com permissão `600`; o diretório da instalação usa `700`. O instalador também gera um `go2rtc.yaml` privado.

Para personalizar caminhos RTSP, portas ou o perfil ONVIF, copie o exemplo **para fora do repositório**:

```sh
mkdir -p ~/.config/camera-local
chmod 700 ~/.config/camera-local
cp config.example.json ~/.config/camera-local/settings.json
chmod 600 ~/.config/camera-local/settings.json
# Edite o arquivo local com seu IP e sua senha.
python3 install.py --config ~/.config/camera-local/settings.json
```

Não coloque senhas em argumentos do terminal, issues, commits ou capturas de tela. Nunca use a senha de exemplo como senha real.

Outras opções:

```sh
python3 install.py --help
python3 install.py --no-desktop
python3 install.py --go2rtc /caminho/do/binario-oficial
```

O binário local também precisa corresponder ao checksum fixado. Uma instalação existente mantém suas configurações privadas. As portas podem ser alteradas no JSON se houver conflito.

## Atualizar e parar

```sh
git pull
python3 install.py
~/.local/share/camera-local/abrir-camera
```

O instalador para apenas os processos registrados por esta instalação. Após atualizar a página, use `Ctrl+Shift+R` para recarregar os arquivos do reprodutor.

Para parar os serviços sem desinstalar:

```sh
~/.local/share/camera-local/abrir-camera --stop
```

Para remover, primeiro pare os serviços. Depois remova manualmente o diretório de instalação e `~/.local/share/applications/camera-local.desktop`. Isso também remove suas configurações; preserve uma cópia privada se desejar reinstalar.

## Se o vídeo ficar em “Aguardando vídeo”

1. Atualize com `Ctrl+Shift+R`, feche abas duplicadas da câmera e teste o modo Estável.
2. Compare o fluxo Principal com o Leve. Reduzir a resolução não corrige problemas de timestamps ou do decodificador.
3. Compare com o aplicativo do fabricante. Se apenas o navegador falhar, não conclua automaticamente que o Wi-Fi é a causa.
4. WebRTC é uma alternativa experimental; depende de suporte H.264 na implementação WebRTC do navegador. Se não houver imagem, volte ao Estável.
5. Consulte os logs locais `video.log` e `controls.log`. Logs do go2rtc podem conter dados da câmera; revise antes de compartilhar.

Foi identificado um problema em que a limpeza do buffer eliminava o trecho que o navegador ainda tentava reproduzir. A correção mantém uma margem atrás da posição reproduzida e busca dentro dos intervalos realmente disponíveis. O teste automatizado reproduz esse caso; ele não garante que todos os navegadores e firmwares sejam estáveis.

## Segurança

O painel e o servidor de vídeo escutam somente em `127.0.0.1`. WebRTC também usa apenas loopback, sem servidores STUN/TURN externos. O servidor RTSP de saída fica desativado. Módulos de execução de programas, túneis e a API de edição de configuração do go2rtc não são habilitados.

**Isso não desativa a nuvem/P2P da própria câmera.** Para impedir acesso remoto pelo fabricante, é necessário bloquear a saída WAN da câmera no roteador, preservando sua comunicação LAN. Essa ação pode impedir recursos remotos do aplicativo. Não exponha as portas deste projeto à internet.

Leia [SECURITY.md](SECURITY.md) e [a arquitetura](docs/architecture.md) antes de adaptar para acesso remoto ou múltiplos usuários.

## Desenvolvimento

```sh
python3 -m unittest discover -s tests -v
node tests/test-player.mjs
```

Node.js é usado somente no teste do reprodutor; não é requisito para instalar ou executar o painel. Os testes Python usam configurações fictícias e não movimentam uma câmera real.

## Próximos passos

- Validar a reprodução contínua em diferentes navegadores e firmwares.
- Melhorar a descoberta de capacidades ONVIF e documentar modelos testados.
- Investigar spotlight sem prometer suporte antes de um teste real.
- Avaliar instaladores Windows/macOS.

## Licença e créditos

Código do projeto sob [MIT](LICENSE). O reprodutor inclui arquivos do [go2rtc](https://github.com/AlexxIT/go2rtc), também MIT; veja [THIRD_PARTY.md](THIRD_PARTY.md). O binário é baixado na instalação e não fica versionado neste repositório.

Projeto independente, sem afiliação ao Yoosee ou aos fabricantes das câmeras.
