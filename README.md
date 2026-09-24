# Câmera local

Vídeo de câmeras RTSP e controles de movimento no navegador, sem depender do aplicativo do fabricante para o uso diário. Instalação por usuário no Linux, interface em português e acesso restrito ao próprio computador.

**Em desenvolvimento.** Testado com uma câmera genérica que usa Yoosee, identificada via ONVIF como `Technology / IPC`, firmware `37.00.14`. Isso não implica compatibilidade com todas as câmeras Yoosee ou ONVIF. O controle de spotlight não foi implementado.

## O que funciona

- Cadastro de até 16 câmeras, com seleção no painel, credenciais e controles separados.
- Descoberta ONVIF na interface de rede escolhida, sem enviar senhas.
- **Ir ao vivo** retorna à parte mais recente do buffer após uma pausa ou atraso. Quando a câmera fornece áudio compatível, o navegador inicia sem som; clique no ícone de volume do vídeo para ouvir. Testado no Chrome com H.264 e PCMA/16000 convertido para FLAC pelo go2rtc. O alto-falante para falar pela câmera ainda não está implementado.
- Avisos de possível mudança de IP, com confirmação antes de reutilizar credenciais.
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
| Linux x86-64 | Uso com câmera no Zorin OS 18.1; instalação automatizada em Ubuntu 22.04 e Debian 12 |
| Linux ARM64 | Instalador disponível; ainda não validado em hardware |
| Python | 3.10 ou superior, incluindo SSL; apenas biblioteca padrão |
| Certificados HTTPS | Pacote `ca-certificates`, para verificar o download oficial |
| Navegador | Precisa de H.264 e Media Source Extensions; WebRTC é experimental |
| Windows e macOS | Ainda não suportados pelo instalador |
| Câmera | RTSP habilitado e acessível pela mesma LAN |
| Movimentação | Perfil Yoosee específico; configurável e opcional |
| Spotlight, cartão SD, áudio bidirecional, presets | Não implementados |

O computador pode estar no cabo e a câmera no Wi-Fi. Os dois devem conseguir se comunicar na rede; redes de convidados e isolamento de clientes podem impedir isso.

## Instalar

Em Debian 12+, Ubuntu 22.04+ e Zorin 17/18, obtenha o código pelo Git (ou baixe e extraia o ZIP pelo GitHub). Enquanto o repositório for privado, é necessário acesso à sua conta GitHub para baixá-lo.

```sh
# Apenas se ainda não tiver Git; dispensável ao usar o ZIP:
sudo apt-get update
sudo apt-get install -y git ca-certificates
git clone git@github.com:Alexsander33set/camera-local.git
cd camera-local
sh install.sh --install-deps
```

O clone por SSH pressupõe uma chave autorizada no GitHub. Também é possível usar `gh repo clone Alexsander33set/camera-local` com o GitHub CLI autenticado.

`--install-deps` instala **Python 3 e certificados CA** pelo gerenciador do sistema; usa `sudo` somente nessa etapa, se necessário. Execute o instalador com seu usuário normal, sem `sudo sh install.sh`: o aplicativo e seus atalhos pertencem ao usuário que executa a instalação. A opção deve vir antes das demais opções.

Se os pré-requisitos já estiverem disponíveis:

```sh
sh install.sh
```

Em outras distribuições Linux, instale Python ≥ 3.10 com SSL e certificados CA pelo gerenciador da distribuição, depois execute `sh install.sh`. A instalação automática de pacotes está limitada a sistemas com APT; outras distribuições ainda não foram testadas.

É necessário um navegador gráfico com H.264/MSE. Use o navegador já instalado em seu desktop; o instalador não escolhe nem instala um navegador. Em máquinas sem ambiente gráfico, `abrir-camera --serve-only` inicia os serviços, mas a visualização continua exigindo um navegador **no próprio computador**.

Para instalar e usar, não é necessário instalar Node.js, npm, pip, ambiente virtual ou FFmpeg. HTML, CSS e JavaScript são arquivos prontos para o navegador, sem etapa de compilação. A única dependência binária do aplicativo é o go2rtc, obtido pelo instalador.

Na primeira instalação, o instalador prepara um **cadastro vazio**. Abra **Câmera local** pelo menu para cadastrar seus aparelhos pelo navegador. Não é mais necessário digitar IP ou senha no terminal. Para manter o assistente antigo, use `sh install.sh --terminal-setup`.

No painel, abra **Gerenciar câmeras**:

1. Escolha a interface da rede em que a câmera está conectada (por exemplo, a conexão Ethernet do computador). Interfaces Docker/VPN podem aparecer; escolha a LAN correta.
2. Clique em **Buscar câmeras**, selecione um resultado e escolha adicionar uma nova câmera ou vinculá-la a uma já cadastrada. A descoberta sozinha não cadastra nem autentica nenhum aparelho.
3. Preencha nome, usuário e **senha RTSP/NVR**, confirme o destino das credenciais e salve. Se não houver resposta ONVIF, use **Adicionar pelo endereço IP**.
4. Selecione a câmera na barra acima do vídeo. Principal e Leve continuam sendo qualidades da câmera selecionada. Cada aba pode selecionar uma câmera diferente; não há mosaico nesta versão.

Os caminhos `/onvif1` e `/onvif2` e o perfil de movimento são padrões do firmware Yoosee testado, não valores universais ONVIF. Ajuste-os em **Configurações avançadas**. Descobrir uma câmera não confirma suporte ao vídeo nem autenticação. Salvar registra a configuração; o vídeo comprova se caminho, senha e codec funcionam.

### Navegação, temas e avisos

**Início** concentra o vídeo e os controles. **Câmeras** reúne a lista, a busca e os formulários de cada aparelho. **Preferências** contém aparência e busca automática. O caminho de navegação acima do conteúdo permite voltar ao início ou à lista, e os botões Voltar/Avançar do navegador funcionam entre essas telas. O vídeo é desconectado ao sair do Início e retomado quando você volta.

Há temas **Claro**, **Escuro** e **Acompanhar o sistema**. Somente a escolha do tema é salva no localStorage deste navegador; credenciais continuam no arquivo privado da instalação.

Os avisos distinguem espera por vídeo, credenciais recusadas, caminho de fluxo inexistente, conexão recusada e formato incompatível quando o reprodutor recebe essas evidências. Mensagens desconhecidas permanecem genéricas, sem inventar a causa ou mostrar URLs com senhas. A mensagem de falta de quadros indica ausência de reprodução, não confirma que a câmera está desligada.

**Verificar conexão** testa apenas a porta RTSP do aparelho já cadastrado, sem enviar senha. O resultado distingue porta acessível, conexão recusada, demora ou falha de acesso à rede. Uma porta acessível não comprova identidade, autenticação nem decodificação do vídeo. Há timeout de dois segundos e cache de dez segundos para limitar as consultas.

### Quando o IP mudar

A identidade ONVIF anunciada (UUID) fica vinculada ao cadastro ao selecionar um resultado de busca. Ela permite sugerir o mesmo aparelho em outro IP, sem associar a senha simplesmente a qualquer dispositivo que ocupe o endereço antigo.

Em **Preferências → Busca de dispositivos**, a opção de busca automática consulta a interface escolhida a cada minuto e mostra possíveis mudanças. Ela vem desabilitada. Para aplicar uma mudança, selecione o resultado, confira a câmera e marque a autorização para reutilizar suas credenciais. O painel atualiza o vídeo e o destino dos controles juntos.

**O UUID não é uma prova criptográfica de identidade.** Por isso, este projeto não envia automaticamente uma senha a um IP novo apenas por receber o mesmo identificador na rede. Respostas com UUID duplicado são sinalizadas e não podem ser vinculadas pela busca. Resultados expiram após dois minutos; refaça a busca se necessário.

Para aparelhos sem descoberta ou identidade utilizável, use **Atualizar endereço** no cadastro. Uma troca manual de IP remove a identidade anterior, pois ela não foi observada no novo endereço. A configuração antiga é migrada preservando a senha, mas começa sem identidade até você vinculá-la a um resultado de busca.

A busca funciona na LAN selecionada, com IPv4 privado RFC1918. Se mover o aparelho para outra rede Wi-Fi, primeiro conecte a câmera à nova rede pelo método do fabricante e conecte o computador à mesma LAN. O painel não reconfigura o Wi-Fi da câmera, não atravessa VLANs, não procura pela internet e não vence isolamento de clientes, firewall ou descoberta desativada.

As alterações de câmera reiniciam o servidor de vídeo local para aplicar a configuração; outras transmissões deste painel podem reconectar brevemente. Alterar apenas a preferência de busca não reinicia esse servidor.

Se o RTSP ainda estiver desabilitado, ative **NVR Connection / Conexão NVR** nas configurações da câmera no Yoosee. Não é necessário redirecionar portas no roteador.

O instalador baixa o **go2rtc v1.9.14** da distribuição oficial e confere um SHA-256 fixado no código. A instalação do aplicativo não usa privilégios administrativos, não modifica o firmware e não cria regras no roteador. A primeira instalação exige acesso HTTPS ao GitHub; veja a opção offline abaixo.

Depois, abra **Câmera local** no menu de aplicativos ou execute:

```sh
~/.local/share/camera-local/abrir-camera
```

O painel usa **http://127.0.0.1:1985/**. Você pode salvar esse endereço nos favoritos. O atalho **Câmera local** inicia os serviços e abre o navegador padrão; repetir a abertura reutiliza os serviços.

### Depois de reiniciar: menu ou favorito?

Por padrão, abra **Câmera local** no menu após entrar na sessão. Depois disso, o favorito funciona. Abrir apenas a URL não inicia um servidor que está parado.

Para poder abrir diretamente o favorito depois de entrar no desktop, habilite a inicialização automática:

```sh
sh install.sh --autostart
```

Isso cria `~/.config/autostart/camera-local.desktop`, que inicia os serviços em segundo plano **ao entrar na sessão gráfica**, sem abrir uma janela do navegador. Não é um serviço de boot: não inicia antes do login, e depende de um desktop que suporte o padrão [XDG Autostart](https://specifications.freedesktop.org/autostart/latest/). Aguarde alguns segundos após o login antes de abrir o favorito. As atualizações preservam essa escolha.

Para desabilitar:

```sh
sh install.sh --no-autostart
```

O atalho do menu é criado por padrão em `~/.local/share/applications/camera-local.desktop`; `--no-desktop` omite sua criação. Se seu desktop não atualizar o menu imediatamente, saia e entre na sessão. `--no-desktop` não remove um atalho já existente.

Os caminhos acima são os padrões. `XDG_DATA_HOME` muda a base da instalação e do menu; `XDG_CONFIG_HOME` muda a base do autostart. Se usar `--install-dir`, use o caminho correspondente nos comandos de abrir/parar e nas próximas atualizações.

## Configuração avançada

O arquivo **`settings.json` faz o papel de configuração privada** que em outros projetos seria um `.env`. Não é necessário criar os dois: este projeto não carrega arquivos `.env`. O assistente de instalação já gera o JSON; `config.example.json` documenta todas as opções com valores fictícios.

As credenciais ficam em `~/.local/share/camera-local/settings.json`, fora do checkout, com permissão `600`; o diretório da instalação usa `700`. O instalador também gera um `go2rtc.yaml` privado.

Para personalizar caminhos RTSP, portas ou o perfil ONVIF, copie o exemplo **para fora do repositório**:

```sh
mkdir -p ~/.config/camera-local
chmod 700 ~/.config/camera-local
cp config.example.json ~/.config/camera-local/settings.json
chmod 600 ~/.config/camera-local/settings.json
# Edite o arquivo local com seu IP e sua senha.
sh install.sh --config ~/.config/camera-local/settings.json
```

Não coloque senhas em argumentos do terminal, issues, commits ou capturas de tela. Nunca use a senha de exemplo como senha real.

O formato atual usa `version: 2`, portas locais e preferências de busca no nível principal, e a lista `cameras` com os campos de cada aparelho. O formato antigo, com uma única câmera, continua sendo importado. Importar explicitamente um JSON substitui o cadastro inteiro; um arquivo antigo de uma câmera não preserva câmeras adicionais. Prefira editar pela interface no uso diário.

O arquivo fornecido com `--config` é copiado para a instalação; ele não fica sincronizado automaticamente. Depois de editá-lo, reaplique o mesmo comando e abra o atalho. Sem `--config`, a atualização reutiliza o JSON da instalação existente.

| Campos do JSON (por câmera, salvo indicação) | Uso |
| --- | --- |
| `id`, `name`, `identity` | Identificador interno, nome e UUID ONVIF opcional; o painel gerencia esses valores |
| `host`, `username`, `password` | IP privado IPv4 da câmera e credenciais RTSP/NVR |
| `rtsp_port`, `main_path`, `sub_path` | Porta e caminhos dos dois fluxos; dependem do modelo |
| `ptz_enabled` | Ativa movimento; desabilitado no exemplo até confirmar compatibilidade |
| `onvif_port`, `ptz_path`, `profile`, `step_seconds` | Perfil de controle ONVIF; passos de 0,1 a 1 segundo |
| `panel_port`, `video_port`, `webrtc_port` | No nível principal: portas locais distintas; padrão 1985, 1984, 8555 |
| `firmware` | Texto informativo exibido no painel |
| `auto_discovery`, `discovery_interface` | No nível principal: busca periódica opcional e nome da interface local |

As alterações de portas também mudam a URL dos favoritos. Chaves desconhecidas e valores inválidos são rejeitados. Strings no JSON exigem aspas e escapes JSON; para senhas com caracteres especiais, prefira o assistente inicial.

Outras opções:

```sh
python3 install.py --help
python3 install.py --no-desktop
python3 install.py --go2rtc /caminho/do/binario-oficial
```

Para instalar sem internet, transfira o checkout/ZIP e o binário oficial correspondente à arquitetura para a máquina de destino, com os pré-requisitos já instalados, e use `--go2rtc`. O binário local também precisa corresponder ao checksum fixado em `install.py`. Atualizações reutilizam o binário já instalado quando seu checksum corresponde à versão exigida. Uma instalação existente mantém suas configurações privadas. As portas podem ser alteradas no JSON se houver conflito.

## Atualizar e parar

```sh
git pull --ff-only
sh install.sh
~/.local/share/camera-local/abrir-camera
```

O instalador prepara os arquivos antes de parar os processos registrados por esta instalação e aguarda seu encerramento. Os arquivos são substituídos por renomeação, evitando truncar um executável em uso. Falhas na preparação ou no encerramento abortam antes da substituição; a atualização completa ainda não é uma transação com rollback em caso de falta de energia. Não abra o atalho durante uma atualização. Diretórios existentes que não pareçam uma instalação são recusados. Após atualizar a página, use `Ctrl+Shift+R` para recarregar os arquivos do reprodutor.

Para parar os serviços sem desinstalar:

```sh
~/.local/share/camera-local/abrir-camera --stop
```

Para remover, primeiro pare os serviços. Desabilite também o autostart ou remova `~/.config/autostart/camera-local.desktop`. Depois remova manualmente o diretório de instalação e `~/.local/share/applications/camera-local.desktop`. Isso também remove suas configurações; preserve uma cópia privada se desejar reinstalar.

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
npm ci --ignore-scripts
npm test
```

Para executar os testes do reprodutor e da interface, instale Node.js 22 e use `npm ci --ignore-scripts`. `jsdom` é uma dependência exclusiva dos testes de interface, com versão e dependências transitivas fixadas em `package-lock.json`; nada disso é copiado para a instalação. O CI testa Python 3.10 e 3.12 e instala o aplicativo com o binário real em containers Ubuntu 22.04 e Debian 12, inicialmente sem Python. O teste cobre pré-requisitos, menu/autostart gerados, início sem duplicação, atualização offline durante execução e parada. Não valida renderização de vídeo nem login em um desktop gráfico.

Para repetir o teste de instalação isolada, se tiver Docker instalado:

```sh
docker run --rm -v "$PWD:/src:ro" ubuntu:22.04 sh /src/tests/clean-install.sh
docker run --rm -v "$PWD:/src:ro" debian:12-slim sh /src/tests/clean-install.sh
```

`tests/clean-install.sh` é exclusivo para containers descartáveis: instala pacotes do sistema. Os testes também cobrem cadastro vazio, cadastro/edição/remoção via HTTP, múltiplos fluxos, preservação de credenciais, confirmação de endereço, revisão concorrente e respostas ONVIF inválidas. Os testes usam câmera fictícia e não iniciam fluxos nem enviam comandos a uma câmera. Docker é ferramenta de teste, não requisito do aplicativo.

Para repetir exatamente uma versão do código, use seu commit (`git checkout <commit>`). O binário go2rtc tem versão e SHA-256 fixados; os pacotes do sistema recebem as versões disponíveis nos repositórios da distribuição. Isso é uma instalação reproduzível funcionalmente, não uma imagem de sistema idêntica byte a byte. `runtime-files.json` lista explicitamente os arquivos distribuídos, evitando copiar arquivos privados ou temporários do diretório de desenvolvimento.

Node.js é usado somente nos testes; não é requisito para instalar ou executar o painel. Os testes Python usam configurações fictícias e não movimentam uma câmera real.

## Próximos passos

- Validar a reprodução contínua em diferentes navegadores e firmwares.
- Validar descoberta e identidades em dispositivos reais de diferentes fabricantes; descobrir capacidades ONVIF e documentar modelos testados.
- Investigar spotlight sem prometer suporte antes de um teste real.
- Avaliar instaladores Windows/macOS.

## Licença e créditos

Código do projeto sob [MIT](LICENSE). O reprodutor inclui arquivos do [go2rtc](https://github.com/AlexxIT/go2rtc), também MIT; veja [THIRD_PARTY.md](THIRD_PARTY.md). O binário é baixado na instalação e não fica versionado neste repositório.

Projeto independente, sem afiliação ao Yoosee ou aos fabricantes das câmeras.
