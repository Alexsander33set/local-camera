# Guia do Câmera local

Vídeo de câmeras RTSP, movimento e controles Yoosee no navegador, sem depender do aplicativo do fabricante para o uso diário. Instalação por usuário no Linux e no Windows, interface em português e acesso restrito ao próprio computador.

**Em desenvolvimento.** Testado com uma câmera genérica que usa Yoosee, identificada via ONVIF como `Technology / IPC`, firmware `37.00.14`. Isso não implica compatibilidade com todas as câmeras Yoosee ou ONVIF. O controle da luz branca (Spotlight no Yoosee) foi validado nesse aparelho e requer um vínculo local obtido da captura autorizada do cliente Yoosee.

## O que funciona

- Cadastro de até 16 câmeras, com seleção no painel, credenciais e controles separados.
- Busca ONVIF, Yoosee e RTSP/NVR na interface de rede escolhida, sem enviar senhas.
- **Ir ao vivo** retorna à parte mais recente do buffer após uma pausa ou atraso. Quando a câmera fornece áudio compatível, o navegador inicia sem som; clique no ícone de volume do vídeo para ouvir. Testado no Chrome com H.264 e PCMA/16000 convertido para FLAC pelo go2rtc. O interfone experimental permite falar pelo microfone do computador, em sessões de até 15 segundos, nas câmeras Yoosee vinculadas compatíveis.
- Atualização opcional de IP por ID Yoosee e MAC, com confirmação manual para os demais casos.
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
| Windows x64 | Beta com Python, go2rtc, FFmpeg e áudio incluídos. Testes automatizados no Windows Server 2025 |
| macOS | Sem instalador |
| Câmera | RTSP habilitado e acessível pela mesma LAN |
| Movimentação | Perfil Yoosee específico; configurável e opcional |
| Luz branca (Spotlight) | Controle local validado no aparelho testado, com vínculo privado prévio |
| Listagem do SD | Dias e gravações paginadas no perfil Yoosee vinculado |
| Interfone | Experimental, com vínculo Yoosee e `libopencore-amrnb0`; dois bipes confirmados pelo usuário no aparelho testado |
| Reprodução/download SD | MP4 original pelo perfil Yoosee vinculado, até 64 MiB por arquivo |
| Presets | Sem integração no painel; investigação documentada |

O computador pode estar no cabo e a câmera no Wi-Fi. Os dois devem conseguir se comunicar na rede; redes de convidados e isolamento de clientes podem impedir isso.

## Instalar

### Windows x64

1. Use o instalador `CameraLocal-<versão>-Setup-x64.exe` do projeto. A versão beta ainda não tem assinatura digital. Confira o SHA-256 com `Get-FileHash` no PowerShell e compare com o arquivo `.sha256` da mesma versão.
2. Escolha se os serviços devem iniciar ao entrar no Windows. Na última tela, **Abrir Câmera local agora** abre o navegador padrão. Você também pode usar **Câmera local** no menu Iniciar. Uma atualização permite mudar a opção de início automático. Em modo silencioso, `/S` mantém a escolha anterior sem abrir o navegador. Use `/AUTOSTART=1` ou `/AUTOSTART=0` para mudar essa escolha.
3. Na mesma rede da câmera, selecione a sub-rede em **Buscar** ou informe manualmente IP, porta RTSP e credenciais. A identificação `if7`, por exemplo, é o índice da interface do Windows.
4. Use **Encerrar Câmera local** para parar os serviços. Fechar a guia do navegador mantém os serviços ativos.

O aplicativo fica em `%LOCALAPPDATA%\CameraLocal\app`. Para atualizar, execute o novo instalador. A desinstalação em **Aplicativos instalados** preserva o cadastro e os vínculos. Para remover os dados privados, após desinstalar exclua os arquivos `settings.json` e `yoosee-pairings.json` dessa pasta.

Se o painel não abrir, confira se as portas 1984, 1985 e 8555 estão livres. Para ver uma mensagem de erro, execute no PowerShell:

```powershell
Set-Location "$env:LOCALAPPDATA\CameraLocal\app"
.\python.exe .\abrir-camera
```

### Linux

Em Debian 12+, Ubuntu 22.04+ e Zorin 17/18, obtenha o código pelo Git (ou baixe e extraia o ZIP pelo GitHub).

```sh
# Apenas se ainda não tiver Git; dispensável ao usar o ZIP:
sudo apt-get update
sudo apt-get install -y git ca-certificates
git clone https://github.com/Alexsander33set/local-camera.git camera-local
cd camera-local
sh install.sh --install-deps
```


`--install-deps` instala **Python 3, certificados CA, iproute2 e FFmpeg** pelo gerenciador do sistema. O FFmpeg é usado na exportação por horário. O instalador usa `sudo` somente nessa etapa, se necessário. Execute o instalador com seu usuário normal, sem `sudo sh install.sh`: o aplicativo e seus atalhos pertencem ao usuário que executa a instalação. A opção deve vir antes das demais opções.

Se os pré-requisitos já estiverem disponíveis:

```sh
sh install.sh
```

Em outras distribuições Linux, instale Python ≥ 3.10 com SSL, certificados CA, iproute2 e, para exportar trechos, FFmpeg. Depois execute `sh install.sh`. A instalação automática de pacotes está limitada a sistemas com APT. Outras distribuições ainda não foram testadas.

É necessário um navegador gráfico com H.264/MSE. Use o navegador já instalado em seu desktop; o instalador não escolhe nem instala um navegador. Em máquinas sem ambiente gráfico, `abrir-camera --serve-only` inicia os serviços, mas a visualização continua exigindo um navegador **no próprio computador**.

HTML, CSS e JavaScript são arquivos prontos para o navegador. Node.js e npm são usados nos testes. O vídeo usa o go2rtc, obtido pelo instalador. A exportação por horário usa `ffmpeg` e `ffprobe` do sistema, ou os dois executáveis em `media-tools` no diretório da instalação. O interfone requer a biblioteca `libopencore-amrnb0`.

Na primeira instalação, o instalador prepara um **cadastro vazio**. Abra **Câmera local** pelo menu para cadastrar seus aparelhos pelo navegador. Não é mais necessário digitar IP ou senha no terminal. Para manter o assistente antigo, use `sh install.sh --terminal-setup`.

No painel, abra **Câmeras** e escolha **Buscar na rede**:

1. Escolha a interface da rede em que a câmera está conectada (por exemplo, a conexão Ethernet do computador). Interfaces Docker/VPN podem aparecer; escolha a LAN correta.
2. Clique em **Buscar câmeras**, selecione um resultado e escolha adicionar uma nova câmera ou vinculá-la a uma já cadastrada. A descoberta sozinha não cadastra nem autentica nenhum aparelho.
3. Preencha nome, usuário e **senha RTSP/NVR**, confirme o destino das credenciais e salve. Se nenhuma câmera for encontrada, use **Adicionar pelo endereço IP**.
4. No **Monitor**, selecione a câmera acima do vídeo. Em **Opções de vídeo**, escolha a qualidade Principal ou Leve da câmera selecionada. Cada aba pode selecionar uma câmera diferente; não há mosaico nesta versão.

Os caminhos `/onvif1` e `/onvif2` e o perfil de movimento são padrões do firmware Yoosee testado, não valores universais ONVIF. Ajuste-os em **Configurações avançadas**. Descobrir uma câmera não confirma suporte ao vídeo nem autenticação. Salvar registra a configuração; o vídeo comprova se caminho, senha e codec funcionam.

### Navegação, temas e avisos

**Monitor** concentra o vídeo e os controles da câmera selecionada. Os recursos habilitados aparecem ao lado do vídeo. Em **Recursos e informações**, confira os recursos indisponíveis, o endereço e o firmware. **Gravações** abre o cartão SD da câmera selecionada, com calendário, linha do tempo e arquivos para reproduzir ou baixar.

No Monitor, selecione a câmera no topo de **Comandos da câmera**. A engrenagem na barra do reprodutor abre qualidade, modo de reprodução e reconexão. Em telas maiores, **Recolher menu** deixa apenas os ícones de navegação. A escolha é salva no navegador.

**Câmeras** reúne a lista, a busca e os formulários de cada aparelho. **Preferências** contém aparência, busca automática e diagnóstico. O vídeo é desconectado ao sair do Monitor e retomado quando você volta.

Há temas **Claro**, **Escuro** e **Acompanhar o sistema**. O navegador guarda o tema, o estado da barra lateral e a última combinação de modo e qualidade que exibiu um quadro de cada câmera. As credenciais continuam no arquivo privado da instalação.

**Estável** e **Original** usam MSE. Original mantém menos vídeo em reserva e pode travar mais em redes instáveis. Para voltar aos padrões, use **Restaurar Principal e Estável**. Se o WebRTC experimental não receber vídeo no Edge, escolha **Voltar ao Estável**. Essa falha pode ocorrer mesmo com a câmera acessível.

Se a lista de redes falhar, verifique as permissões do aplicativo e use **Listar redes novamente**. Você também pode informar o IP manualmente. Se o Windows bloquear o acesso à rede, confira as regras do firewall para o aplicativo.

Os avisos distinguem espera por vídeo, credenciais recusadas, caminho de fluxo inexistente, conexão recusada e formato incompatível quando o reprodutor recebe essas evidências. Mensagens desconhecidas permanecem genéricas, sem inventar a causa ou mostrar URLs com senhas. A mensagem de falta de quadros indica ausência de reprodução, não confirma que a câmera está desligada.

**Verificar conexão** testa apenas a porta RTSP do aparelho já cadastrado, sem enviar senha. O resultado distingue porta acessível, conexão recusada, demora ou falha de acesso à rede. Uma porta acessível não comprova identidade, autenticação nem decodificação do vídeo. Há timeout de dois segundos e cache de dez segundos para limitar as consultas.

### Falar pela câmera

Em **Interfone → Falar pela câmera**, autorize o microfone no navegador. Espere a indicação **Microfone ativo** antes de falar; clique em **Parar de falar** ou pressione `Esc` para encerrar. Use fones para evitar que o áudio reproduzido volte ao microfone.

Cada fala dura no máximo 15 segundos. Trocar de câmera, sair do Monitor, ocultar a aba ou tirar o foco do painel encerra a captura. O servidor também encerra após 1,2 segundo sem novos blocos de áudio. Atrasos ou fila cheia interrompem a sessão, sem acumular fala antiga. O áudio permanece na memória durante o envio: não é salvo em arquivos, registros ou armazenamento do navegador.

Requer navegador com `getUserMedia` e `AudioWorklet`, acesso por `localhost`/`127.0.0.1`, biblioteca AMR do sistema e vínculo Yoosee local. Continua experimental: validado neste firmware, sem ensaio de uso prolongado ou garantia para outros modelos. O áudio recebido continua no controle de volume do vídeo e pode ter atraso de reprodução.

### Quando o IP mudar

As identidades anunciadas — UUID ONVIF e ID Yoosee — ficam vinculadas ao cadastro ao selecionar um resultado de busca. O ID Yoosee permite reconhecer inclusive câmeras que não respondem a WS-Discovery. O painel sugere o novo IP quando pelo menos um identificador coincide e nenhum contradiz o cadastro. Se não conseguir identificar a câmera pelo ID Yoosee e pelo MAC, o painel pede confirmação antes de usar a senha salva em outro IP.

Nas novas instalações, a busca e a troca automática de IP vêm ativadas. Use apenas em redes de confiança. Para desativar, desmarque **Preferências → Busca automática → Atualizar o IP quando o ID Yoosee e o MAC coincidirem** e salve. Atualizações preservam as preferências existentes. O app usa a rede escolhida no cadastro ou a única rede local compatível com os endereços cadastrados. Se houver dúvida, escolha a rede em Preferências. O app aprende o MAC de cada câmera no endereço já cadastrado quando o ID Yoosee coincide, ou ao confirmar um resultado da busca. Se o endereço já tiver mudado antes dessa primeira identificação, confirme a troca uma vez. As próximas buscas automáticas atualizam o vídeo e os controles sem intervenção quando o ID e o MAC coincidem sem conflitos e a porta RTSP responde. Várias câmeras podem trocar de IP entre si na mesma busca. Sem uma correspondência segura, a troca continua manual. A leitura do MAC usa `ip` do pacote `iproute2` no Linux e `Get-NetNeighbor` no Windows.

Com **Preferências → Busca automática** ativada, se a câmera não responder no Monitor, o painel busca na rede escolhida uma vez por câmera a cada abertura do painel. Quando houver uma correspondência única ou apenas um endereço possível, confira o IP e clique em **Usar IP** para autorizar a senha salva e reconectar no Monitor. Se a identidade não for confirmada, compare o IP com o aplicativo da câmera. **Outras opções** abre o menu completo. Com vários candidatos sem correspondência única, use **Ver endereços**. A busca periódica em segundo plano fica suspensa enquanto há vídeo avançando nas amostras do navegador. Sem progresso recente, verifica a rede com intervalo mínimo de cinco minutos entre buscas periódicas. A busca manual continua disponível a qualquer momento. No menu completo, selecione o resultado, confira a câmera e marque a autorização para reutilizar suas credenciais. O painel atualiza o vídeo e o destino dos controles juntos.

Em **Atualizar endereço**, use **Buscar câmeras** e selecione um dos IPs visíveis na lista. A busca também encontra serviços RTSP/NVR que não respondem aos anúncios ONVIF. Resultados com o identificador vinculado aparecem primeiro como possíveis novos endereços; os demais exigem reconhecer o aparelho. A tela compara o endereço salvo com o novo antes da confirmação. Salvar preserva nome e senha e retorna ao vídeo. Identificadores diferentes ou repetidos ficam sinalizados e não podem ser selecionados para essa vinculação. A opção **Informar IP manualmente** continua disponível. Trocar a seleção ou editar o IP exige marcar novamente a confirmação.

**O UUID não é uma prova criptográfica de identidade.** Por isso, este projeto não envia automaticamente uma senha a um IP novo apenas por receber o mesmo identificador na rede. Respostas com UUID duplicado são sinalizadas e não podem ser vinculadas pela busca. Resultados expiram após dois minutos; refaça a busca se necessário.

A busca periódica mantém a seleção quando endereço, identidade e portas continuam iguais. Resultados recentes permanecem disponíveis enquanto a próxima busca está em andamento; falhas ou mudanças no destino invalidam o resultado anterior.

Para aparelhos sem descoberta ou identidade utilizável, use **Atualizar endereço** no cadastro. Uma troca manual de IP ou por um resultado apenas RTSP remove as identidades anteriores que não foram observadas no novo endereço. O resultado RTSP confirma o protocolo de vídeo, sem autenticar o aparelho nem garantir que seja a câmera cadastrada. A configuração antiga é migrada preservando a senha, mas começa sem identidade até você vinculá-la a um resultado ONVIF ou Yoosee. O formato 2 também é importado e migrado para 3, preservando o UUID existente. Faça backup privado de `settings.json` antes de voltar a uma versão antiga do programa.

A busca RTSP usa `OPTIONS`, sem credenciais, na porta 554 e, se houver, na primeira porta RTSP diferente cadastrada. São até 254 destinos, 32 consultas simultâneas e sete segundos nessa etapa. Em redes maiores que `/24`, essa etapa fica limitada ao bloco `/24` do endereço deste computador. A busca ONVIF continua na interface escolhida. Em paralelo, o módulo Yoosee envia dois broadcasts UDP à porta 8899 e recebe respostas por até quatro segundos, sem credenciais ou nuvem. O broadcast Yoosee fica restrito a redes `/24` a `/30`; nas demais redes, ONVIF e RTSP continuam disponíveis. Os três métodos são mesclados por IP, preservando ambos os identificadores. A preferência de busca periódica usa os mesmos métodos e vem desabilitada.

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

O formato atual usa `version: 3`, portas locais e preferências de busca no nível principal, e a lista `cameras` com os campos de cada aparelho. O formato antigo, com uma única câmera, continua sendo importado. Importar explicitamente um JSON substitui o cadastro inteiro; um arquivo antigo de uma câmera não preserva câmeras adicionais. Prefira editar pela interface no uso diário.

O arquivo fornecido com `--config` é copiado para a instalação; ele não fica sincronizado automaticamente. Depois de editá-lo, reaplique o mesmo comando e abra o atalho. Sem `--config`, a atualização reutiliza o JSON da instalação existente.

| Campos do JSON (por câmera, salvo indicação) | Uso |
| --- | --- |
| `id`, `name`, `identity`, `yoosee_id` | Identificador interno, nome, UUID ONVIF e ID Yoosee opcionais; o ID Yoosee é uma string decimal de 64 bits, gerenciada pela descoberta |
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

Quando disponíveis, os [pacotes de release](https://github.com/Alexsander33set/local-camera/releases) incluem o go2rtc para Linux AMD64 ou ARM64. Confira o `.sha256`, extraia o arquivo e execute `sh install.sh` dentro da pasta. Com as dependências já instaladas, esse caminho funciona offline.

Também é possível transferir o checkout ou ZIP e o binário oficial correspondente à arquitetura, usando `--go2rtc`. O instalador verifica o SHA-256 do go2rtc nos dois caminhos e reutiliza um binário já instalado quando ele corresponde ao hash fixado. A atualização mantém o cadastro privado. Use `sh install.sh --version` na distribuição ou `abrir-camera --version` na instalação para conferir a versão do painel.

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
5. Use **Preferências → Diagnóstico e registros → Baixar diagnóstico**. O ZIP reúne os registros locais descritos abaixo.

Foi identificado um problema em que a limpeza do buffer eliminava o trecho que o navegador ainda tentava reproduzir. A correção mantém uma margem atrás da posição reproduzida e busca dentro dos intervalos realmente disponíveis. O teste automatizado reproduz esse caso; ele não garante que todos os navegadores e firmwares sejam estáveis.

O reprodutor também reinicia a conexão e o pipeline de mídia quando o vídeo fica sem progresso, inclusive durante a preparação em que o elemento ainda está pausado. Pausas intencionais são preservadas. Eventos atrasados de um socket antigo não podem substituir a nova conexão. Após cinco tentativas seguidas, as novas tentativas ficam limitadas a uma por minuto; uma reprodução saudável restabelece o intervalo normal. Um timeout de leitura é apresentado como interrupção da transmissão, sem afirmar que o IP mudou.

### Registros locais por sessão

Uma sessão corresponde a uma abertura ou recarga da página, incluindo as reconexões feitas dentro dela. Os registros ficam em `%LOCALAPPDATA%\CameraLocal\app\logs` no Windows e em `~/.local/share/camera-local/logs/` no Linux. Cada tentativa registra o modo, o transporte, a qualidade e, quando disponíveis, as dimensões do vídeo e o tempo até o primeiro quadro.

| Categoria | Conteúdo e limites |
| --- | --- |
| `sessions/*.jsonl` | Eventos de vídeo, falhas, reconexões, navegação, conectividade e amostras do reprodutor. Até 10 sessões, 7 dias e 2 MiB por sessão (arquivo de 1 MiB mais uma rotação). |
| `services/video*.jsonl` | Início/fim do processo e erros classificados do go2rtc, com câmera e etapa da conexão quando identificadas. Até 2 MiB, rotação diária ou por tamanho. |
| `services/controls*.jsonl` | Início/fim do painel, buscas executadas ou suspensas e mudanças de configuração, sem seus valores privados. Até 2 MiB, rotação diária ou por tamanho. |

O teto dessas categorias é aproximadamente 24 MiB. A limpeza acontece na próxima gravação ou exportação; não há um serviço de limpeza quando o aplicativo está desligado. Sessões antigas continuam disponíveis depois de recarregar ou atualizar o aplicativo, dentro desses limites. Arquivos ZIP baixados e backups anteriores à atualização são cópias independentes, geridas pelo usuário.

São persistidos estados e códigos permitidos, não texto bruto de erros, URLs de acesso, senhas, imagens ou áudio. Cada sessão registra um identificador da versão do código, família do navegador e horários UTC completos. Há uma amostra persistente a cada 30 segundos, além das mudanças de estado; as últimas 100 amostras rápidas continuam disponíveis em memória. Uma falha recebida do servidor de vídeo também registra o resultado de uma consulta sem senha à porta RTSP cadastrada, sujeita ao cache do diagnóstico. Uma porta aberta não comprova que a câmera esteja transmitindo.

O launcher usa um supervisor que drena a saída dos serviços e grava apenas classificações e campos permitidos. Os antigos `video.log` e `controls.log` pertencem à versão anterior e não recebem novas entradas depois da atualização. Esses arquivos antigos podem conter URLs privadas e não são incluídos no ZIP de diagnóstico.

## Segurança

O painel e o servidor de vídeo escutam somente em `127.0.0.1`. WebRTC também usa apenas loopback, sem servidores STUN/TURN externos. O servidor RTSP de saída fica desativado. Módulos de execução de programas, túneis e a API de edição de configuração do go2rtc não são habilitados.

**Isso não desativa a nuvem/P2P da própria câmera.** Para impedir acesso remoto pelo fabricante, é necessário bloquear a saída WAN da câmera no roteador, preservando sua comunicação LAN. Essa ação pode impedir recursos remotos do aplicativo. Não exponha as portas deste projeto à internet.

Leia [SECURITY.md](../SECURITY.md) e [a arquitetura](https://github.com/Alexsander33set/local-camera/blob/main/docs/architecture.md) antes de adaptar para acesso remoto ou múltiplos usuários.

## Desenvolvimento

```sh
python3 -m unittest discover -s tests -v
npm ci --ignore-scripts
npm test
```

Para executar os testes do reprodutor e da interface, instale Node.js 22 e use `npm ci --ignore-scripts`. O CI testa Python 3.10 e 3.12 com FFmpeg e executa o instalador em Ubuntu 22.04 e Debian 12 mínimos. As verificações cobrem dependências, menu e autostart, inicialização, atualização offline e parada. A execução em contêiner usa câmeras fictícias.

O CI cria o instalador Windows x64 no Ubuntu com NSIS e zstd (`python3 tools/build_windows.py`) e testa o pacote no Windows. O CI também gera arquivos `.tar.gz` e `.sha256` para AMD64 e ARM64 e testa os dois pacotes no Debian 12. Quando um pull request é mesclado na `main` com um aumento em [VERSION](../VERSION), o workflow publica os pacotes em uma release `vX.Y.Z` após as verificações passarem. A versão do painel é independente da versão do go2rtc.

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
- Validar a persistência do vínculo de spotlight e ampliar compatibilidade com outros modelos.
- Avaliar instaladores Windows/macOS.

## Licença e créditos

Código do projeto sob [MIT](../LICENSE). O reprodutor inclui arquivos do [go2rtc](https://github.com/AlexxIT/go2rtc), também MIT; veja [THIRD_PARTY.md](../THIRD_PARTY.md). O binário é baixado na instalação e não fica versionado neste repositório.

Projeto independente, sem afiliação ao Yoosee ou aos fabricantes das câmeras.

## Engenharia reversa Yoosee

A [análise do PC](https://github.com/Alexsander33set/local-camera/blob/main/docs/yoosee-reverse-engineering.md) documenta a descoberta UDP validada e o protocolo do SDK. A [análise do APK](https://github.com/Alexsander33set/local-camera/blob/main/docs/yoosee-mobile-protocol.md) mapeia luz, intercomunicador e SD, separando comandos encontrados de funções efetivamente testadas. Spotlight, interfone, listagem, reprodução e download de gravações SD estão integrados no perfil validado. O teste experimental de retorno de áudio está em `tools/yoosee_audio_probe.py`.

### Luz branca da câmera

**Luz branca** acende o LED da câmera para iluminar a área filmada. Ao selecionar uma câmera vinculada no Monitor, o painel consulta a luz uma vez e libera **Ligar luz** ou **Desligar luz** após receber o estado do aparelho. Use **Atualizar estado** se a luz tiver sido alterada fora do painel. Após uma falha, use **Consultar luz** para recuperar o estado antes de tentar alterar de novo.

A luz branca é independente do modo noturno infravermelho e do LED de status. O painel confirma o ID cadastrado e obtém a porta UDP atual antes de cada operação. Mudanças de IP são tratadas em **Atualizar endereço**.

O controle aparece apenas em câmeras com vínculo local. Nesta fase, a preparação é técnica: `tools/yoosee_pair_capture.py` importa uma captura autorizada que contenha a consulta tipo 12 e extrai o material de enquadramento da DLL PC verificada. Parâmetros: `PCAP --camera-ip IP --device-id ID --sdk-dll CAMINHO --output CAMINHO_PRIVADO/yoosee-pairings.json`. O arquivo deve ficar ao lado de `settings.json` na instalação, com permissão 0600. Não envie esse arquivo nem a captura ao repositório. O vínculo não é criado automaticamente a partir de um anúncio LAN, e sua duração após mudanças de conta/firmware ainda não foi estabelecida.

### Consultar, reproduzir e baixar gravações do cartão SD

Abra **Gravações** e selecione uma câmera com vínculo Yoosee local. O calendário verifica os arquivos por dia no fuso do navegador, incluindo gravações que passam da meia-noite. Selecione um dia para ver os trechos gravados na linha do tempo, ou informe a data em **Ir para uma data** e use **Ver dia**.

Use **Dia inteiro** para ver a cobertura do dia ou **Uma hora** para ver as divisões entre arquivos e selecionar um instante com mais precisão. Clique em um trecho ou informe horas, minutos e segundos em **Horário** e use **Reproduzir horário**. O painel baixa o MP4 que cobre aquele ponto, posiciona o reprodutor e inicia a reprodução. Em uma lacuna, a indicação é de ausência de gravação para o horário.

Com **Reproduzir arquivos em sequência** marcado, o painel prepara o próximo MP4 enquanto o atual toca e avança automaticamente. A reprodução para se houver uma lacuna de mais de 250 ms. Desmarque a opção antes de abrir um arquivo para reproduzi-lo sozinho.

Em **Baixar trecho por horário**, escolha o início e o fim ou copie para cada campo o horário selecionado na linha do tempo. O servidor reúne os arquivos do intervalo, recorta os limites e gera um MP4 H.264 com áudio AAC quando presente. A exportação exige `ffmpeg` e `ffprobe`. Aceita até **10 minutos, 24 arquivos de origem e 64 MiB no resultado**. Lacunas maiores que 250 ms exigem escolher outro intervalo.

**Arquivos do dia** mostra até 50 registros por página, com horário, duração e tipo. **Contínua** é o nome exibido para o tipo `allday` informado pela câmera. A listagem atual não traz marcações independentes de detecção de movimento. **Reproduzir** abre o arquivo desde o início. **Baixar MP4** inicia o salvamento do original. Se o navegador bloquear o início automático, use **Salvar MP4**. A gravação testada contém H.264 e AAC. Outros codecs podem exigir um reprodutor externo.

Há uma transferência por vez, limite de 64 MiB por arquivo e orçamento de 125 segundos, com interrupção após cinco segundos sem dados. **Cancelar transferência** encerra a operação. Trocar câmera, data ou sair da tela fecha a mídia e libera seu arquivo temporário. O servidor usa uma pasta privada (0700), arquivos 0600 e remove o cache após entregar o arquivo ao navegador. Uma seleção da lista expira após dez minutos. A linha do tempo atualiza a seleção ao clicar em um horário. Arquivos maiores, transferência parcial e retomada de download não são suportados.

Nenhuma operação de exclusão/formatação é oferecida. O perfil atual aceita consultas de arquivos de até 24 horas e datas de até 32 dias. Não confunda um erro de consulta com cartão vazio.
