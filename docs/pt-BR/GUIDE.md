# Guia do usuário

[English](../en/GUIDE.md) · **Português**

[English](../en/GUIDE.md) · **Português**

Este guia explica como instalar, configurar e jogar o MK8-online. No Linux, comece pelo [guia Linux](LINUX.md) e volte aqui para os recursos do launcher e do jogo. Tudo abaixo é experimental; o [estado técnico](STATUS.md) registra o que já foi verificado e cada mudança.

- [Requisitos](#requisitos)
- [Instalar e jogar](#instalar-e-jogar)
- [Atualização, modo portátil e desinstalação](#atualização-modo-portátil-e-desinstalação)
- [Importar saves](#importar-saves)
- [Mii](#mii)
- [Gráficos](#gráficos)
- [Controles](#controles)
- [Menu do jogo e configurações](#menu-do-jogo-e-configurações)
- [Conta Infinity](#conta-infinity)
- [Online com o Nextendo](#online-com-o-nextendo)
- [Salas Steam com amigos](#salas-steam-com-amigos)
- [DLC Booster Course Pass](#dlc-booster-course-pass)
- [Pacote de pistas CTGP Deluxe](#pacote-de-pistas-ctgp-deluxe)
- [Mods de RomFS](#mods-de-romfs)
- [Fontes do console](#fontes-do-console)
- [Relatar um problema](#relatar-um-problema)
- [Solução de problemas](#solução-de-problemas)

## Requisitos

- **Windows x64** com WebView2. O launcher instala sozinho um **Python 3.12 x64** privado.
- **Linux amd64 (experimental):** o AppImage ou o tarball e os pacotes do [guia Linux](LINUX.md), incluindo o **Python 3.12**.
- GPU e driver com **Vulkan 1.3 ou mais novo**. Não há especificação mínima geral de CPU/GPU qualificada.
- Seu próprio jogo base, a **atualização 4.0.1** e o `prod.keys` do seu console, ou uma pasta do jogo já extraída e suportada.
- Cerca de **28 GiB livres** para extração e preparação (incluindo 4 GiB de reserva de segurança), além de espaço para ferramentas e caches. SSD recomendado.
- Internet para o primeiro download das ferramentas (cerca de 0,4 GiB) e para atualizações.
- **Para Miis:** o criador baixa `AFLResHigh_2_3.dat` no primeiro uso (veja [Mii](#mii)).
- **Para salas Steam:** Steam conectada e uma DLL Steamworks compatível de 64 bits de um jogo instalado (veja [Salas Steam](#salas-steam-com-amigos)). Nenhum arquivo da Valve é distribuído.

## Instalar e jogar

1. Baixe `MK8-online-<versão>-setup.exe` em [Releases](https://github.com/Vnnc1/MK8-online/releases) e escolha as pastas do aplicativo e dos dados. A instalação é por usuário, sem administrador. O instalador pode abrir o launcher na mesma janela ao terminar.
2. Em **Instalar → Arquivos do jogo**, selecione o jogo base e a atualização 4.0.1. O launcher encontra as chaves junto do jogo, ou selecione as suas. Também é possível incluir aqui um NSP/NSZ opcional do Booster Course Pass.
3. Escolha **Preparar jogo**. O launcher baixa as ferramentas que faltam, compila o jogo e importa a DLC selecionada. Uma build limpa leva cerca de 30 minutos. Se a preparação for interrompida, **Tentar de novo** reaproveita o que já foi feito.
4. Escolha **Jogar agora** e depois **Iniciar jogo**. O launcher não tenta conectar ao Nextendo e conecta à Steam quando o cliente já está aberto. Escolha **Iniciar offline** pela seta para iniciar sem integração online. Enquanto o jogo estiver aberto, **Parar jogo** solicita o encerramento normal. Nas próximas aberturas, o launcher vai direto para **Jogar** se a build estiver atualizada.

**Pasta já extraída.** Selecione a pasta que contém `exefs`, `romfs` e `control.nacp` (ou `control/control.nacp`). Antes da build, o launcher mostra o que encontrou para o executável, `romfs/Course` e a versão lida em `control.nacp`. Extraia o jogo com a atualização 4.0.1 aplicada. O launcher usa as fontes do sistema quando nenhuma pasta de fontes do console foi configurada.

**Pacotes do jogo.** Selecione o jogo base e a atualização 4.0.1, além de `prod.keys` se o launcher precisar delas. O launcher extrai os arquivos durante a preparação. A importação direta de NSP/NSZ aceita duas variantes verificadas do programa base. O perfil ativo é o 4.0.1 AArch64; outras versões do jogo e importação de XCI/XCZ não foram validadas.

**Pasta de dados:** por padrão `%LOCALAPPDATA%\MK8-online`; sobrevive a atualizações e à desinstalação.

**Idioma:** o launcher e o instalador oferecem English, Português (Brasil) e Español (**Language / Idioma**). O idioma do jogo é escolhido à parte, em **Jogar → Idioma**.

Em **Instalar → Preparar jogo → Ferramentas**, é possível acompanhar o progresso, consultar os logs e instalar as ferramentas separadamente. O CPython vem do pacote oficial NuGet fixado. O launcher verifica os hashes do pacote e das dependências e tenta outra fonte no Windows se o download da versão fixada do Zig falhar. Mantenha o antivírus ativo.

## Discord Rich Presence

O Discord Rich Presence vem desativado. Em **Configurações → Configurações do launcher**, ative **Discord Rich Presence** para mostrar **Jogando MK8 Online** com o ícone do projeto, o título do jogo e o tempo de partida. As alterações valem na próxima vez que iniciar o jogo. Abra o Discord para desktop e permita o compartilhamento de atividades. Se a opção estiver indisponível, `MK8_DISCORD_APP_ID` foi definido como `0` ou com um valor inválido.

## Atualização, modo portátil e desinstalação

**Atualizar:** use **Suporte → Atualizar agora** numa instalação comum. A pasta de dados e os saves são mantidos. Se **Preparar jogo** oferecer **Atualizar a build**, escolha essa opção para instalar as ferramentas que faltam e atualizar o runtime. Uma biblioteca de jogo compatível é reaproveitada. O launcher faz a preparação completa se a biblioteca ou o recibo de compilação estiver ausente ou incompatível. A preparação completa registra a compatibilidade para atualizações futuras.

**Inicialização direta:** `Launcher.exe --play` abre o jogo solo já preparado sem a janela do launcher. Acrescente `--data-dir "D:\MK8\data"` para selecionar dados existentes. As validações de arquivos, Vulkan e bloqueios continuam; não instala ferramentas nem recompila. Erros retornam código de saída diferente de zero. Salas Steam continuam pelo launcher.

**Começar com o ZIP portátil do Windows.** Extraia `MK8-online-<versão>-windows-x64-portable.zip` (`MK8-online-<versão>-portable.zip` até a 0.6.4) numa pasta gravável antes de abrir `Launcher.exe`. O arquivo `portable.txt` incluído ativa o modo portátil. Na primeira abertura, o launcher cria `portable/` ao lado do executável para os arquivos do launcher, ferramentas e dados do jogo. Por padrão, saves e ajustes ficam em `portable/data/`. Abra sempre o launcher na mesma pasta extraída. Uma instalação comum separada mantém seus próprios dados.

**Atualizar uma cópia portátil.** Em **Suporte**, verifique se há atualizações e escolha **Baixar ZIP portátil**. O launcher confere o download com o SHA-256 da versão e mostra onde salvou o ZIP. Abra essa pasta, feche o jogo e o launcher e substitua apenas o `Launcher.exe` pelo arquivo do novo ZIP. Mantenha `portable.txt` e `portable/`. Reabra o launcher e escolha **Atualizar a build** se solicitado. Em versões antigas do launcher, baixe o ZIP portátil nos Releases do GitHub e siga os mesmos passos de substituição.

**Mover ou fazer backup de uma cópia portátil.** Abra o launcher uma vez antes de movê-lo. Em **Suporte → Modo portátil**, escolha **Abrir pasta portátil**. Feche o jogo e o launcher e copie ou mova a pasta inteira, incluindo `Launcher.exe`, `portable.txt` e `portable/`. Abra a cópia no novo local para corrigir os caminhos internos e o ambiente Python. O launcher guarda os metadados anteriores em `portable/.relocation-backups/`. Aponte os atalhos da área de trabalho ou da Steam para o novo executável. Arquivos selecionados fora de `portable/` continuam nos caminhos originais. Se usar `--data-dir` fora da pasta portátil, faça backup dessa pasta separadamente e mantenha o atalho apontando para ela.

**Espaço em disco no Windows.** Na `fix-chore`, uma nova importação do jogo base e da atualização 4.0.1 guarda os recursos usados pelo jogo em uma única pasta. No modo portátil com a pasta de dados padrão, ela fica em `portable/data/imports/mk8-4.0.1/extracted/romfs`. Uma instalação em NTFS ocupou **12,83 GiB em disco** após a preparação. A soma dos tamanhos dos arquivos por caminho foi **12,93 GiB**. A medição inclui o launcher, as ferramentas e os caches de compilação. Os pacotes de origem estavam em outra pasta e não havia DLC instalada. Reserve os 28 GiB livres indicados acima para a extração e a preparação.

**Instalações existentes.** Você pode continuar jogando sem reimportar. Instalações antigas podem mostrar um RomFS em `imports` e outro em `game-data`. Na medição anterior, os dois caminhos compartilhavam 11,31 GiB de recursos do jogo por meio de links físicos do NTFS. Mantenha as duas pastas. Ao copiar uma instalação antiga para outra unidade, use uma ferramenta que preserve os links físicos para evitar a duplicação dos arquivos.

Após uma atualização, conclua a etapa **Instalar → Preparar jogo → Ferramentas**. O launcher verifica as ferramentas ativas e remove as versões antigas que reconhece. Mantenha as ferramentas ativas para reparos e recompilações.

**Desinstalar:** abra **Uninstall.exe** ao lado de **Launcher.exe**. Por padrão, saves, Miis, configurações e o jogo preparado são mantidos; escolha a mesma pasta de dados ao reinstalar para reutilizá-los. A remoção completa mostra a pasta de dados e pede confirmação.

## Importar saves

Feche o jogo e abra **Jogar → Saves → Importar save**. Escolha a pasta extraída do save de conta do Mario Kart 8 Deluxe 4.0.1 que contém `userdata.dat`. Se o backup estiver em ZIP, extraia antes. Escolha **Jogo normal** ou **CTGP Deluxe** e confirme. O launcher copia o arquivo de progresso validado e os arquivos compatíveis de índice de fantasmas, fantasmas e replays do MKTV presentes na pasta. O save anterior do modo escolhido é substituído por inteiro.

Em **Jogar → Saves**, **Abrir saves ativos** abre os dados usados pelo jogo. **Abrir backups de importação** abre as cópias do save anterior quando uma importação substitui um save existente no modo escolhido.

Se o modo já tiver um save, o launcher mostra o caminho do backup em `save-backups`, dentro da pasta de dados. Para restaurar um backup compatível, importe essa pasta no mesmo modo. Para recuperar manualmente, feche o jogo e o launcher, mova a pasta `save_0` atual para um local seguro e copie o backup com o nome `save_0`. Use `user-no-mii/save` no jogo normal ou `user-no-mii/save-ctgp` no CTGP.

A importação aceita o formato de save da versão 4.0.1. Um emulador pode gravar outro formato quando executa uma versão anterior do jogo. Antes de exportar de um jogo na versão 4.0.1, confira se ele mostra o progresso que você quer importar.

## Mii

1. Abra **Perfil Mii** e aguarde o primeiro download da biblioteca. O criador baixa `AFLResHigh_2_3.dat` de uma cópia do antigo CDN Miitomo no Internet Archive, confere tamanho e SHA-256 do ZIP e da biblioteca e guarda o arquivo na pasta de dados para uso offline. Para usar um arquivo que você já tem, abra **Usar um arquivo local**, depois **Procurar** e **Usar**.
2. Digite um nome (1 a 10 caracteres) e escolha **Criar Mii**. Percorra as abas e escolha as opções; cada botão mostra seu Mii com aquela opção. **Corpo** tem tipo, altura, porte e cor favorita.
3. Escolha **Salvar Mii**. Na primeira vez, o launcher prepara os modelos Mii do jogo; **Jogar** mostra o andamento e libera o botão ao terminar.


Para transferir um Mii entre builds ou PCs, selecione-o em **Perfil Mii**, salve as alterações e escolha **Exportar .charinfo**. No outro launcher, escolha **Importar Mii do Switch (.charinfo)** e abra o arquivo salvo. O Mii importado se torna o perfil ativo. Se ele já existir, selecione-o na lista.

O solo e as salas Steam usam o Mii ativo. Você pode ter vários Miis e trocar entre eles no topo da tela. **Perfil Mii** no menu **F1** do jogo traz esta tela à frente. Sem a biblioteca, as opções ficam numeradas e os rostos não são desenhados.

Para ler seus arquivos amiibo `.bin`, abra a tela **amiibo** do jogo e escolha **Ler amiibo (F2)**. Você pode selecionar um arquivo ou uma pasta. Os trajes desbloqueados nessa tela ficam no save do jogo.

## Gráficos

Abra **Configurações → Configurações do jogo → Imagem**. Original 16:9 é o padrão. Selecione Tema do menu, Proporção da imagem ou Bloom para ver uma captura do jogo.

**Ampliação:** escolha uma resolução interna menor, como **75%**, e um método:

| Método | Disponibilidade |
| --- | --- |
| Bilinear, FSR 1 | Integrados |
| FSR 3.1.6 | Componente opcional |
| FSR 4.1.2 | Componente opcional, GPUs RDNA 4 compatíveis |
| DLSS Super Resolution | Componente opcional, GPUs RTX compatíveis |

Os componentes opcionais são baixados do fabricante depois que você aceita os termos no launcher. O painel mostra o método e as dimensões informados pelo jogo; a resolução real pode ser arredondada para os alvos de renderização. Se um provedor for recusado, o jogo usa a ampliação integrada. No jogo, **F1 → Ajustes → Vídeo** mostra a mesma lista; reabra o jogo pelo launcher para carregar outro provedor temporal.

No Linux, os ampliadores temporais e a geração de quadros FSR 3 são compilados no seu PC a partir do SDK do fabricante, na aba **FSR** do launcher, depois que você aceita a licença. Abra essa aba pela barra lateral ou pelo atalho abaixo do seletor de ampliação nas configurações de vídeo e escolha a **Versão** em **Ampliação**. Para testar a ampliação temporal separadamente, desative a **Geração de quadros** e reinicie o jogo.

**Proporção:** Original 16:9, Esticar ou **Ultrawide (experimental)**. No Windows, o ultrawide mostra mais da pista entre 16:9 e 32:9 e mantém o HUD proporcional. Funciona no Contra o Relógio, no Grand Prix, no VS local com ou sem equipes e nos cinco modos de batalha local com um jogador local, além do VS mundial do Nextendo. O modo espectador, a tela dividida e os replays mantêm o enquadramento em 16:9. Clique em **Salvar configurações** antes de iniciar o jogo.

**Distância da câmera de pilotagem:** de 75% a 150% (100% é a original). Afasta ou aproxima as câmeras frontal e traseira nessas mesmas corridas. O close-up inicial mantém a distância original.

**60 FPS em tela dividida:** desligado por padrão. Substitui o limite de 30 FPS para três ou quatro jogadores locais. Recomenda-se uma GPU potente.

**Bloom:** ligado por padrão. Desligado, remove o halo em torno das superfícies luminosas; as próprias luzes continuam acesas.

**Geração de quadros (experimental, desligada por padrão):** interpola uma imagem entre quadros reais, mantendo o jogo a 60 Hz. Exige monitor de alta frequência e folga na GPU, e não elimina engasgos de shaders.

**Contador de FPS:** mostra os FPS do jogo, os FPS de saída e os milissegundos por quadro do jogo.

## Controles

Controles compatíveis com a SDL, teclado e controles do Switch são suportados. A Entrada Steam pode ficar ativada para o Spacewar no solo ou numa sala Steam; um controle virtual inativo da Steam deixa a vaga livre para o controle físico detectado pelo GameInput do Windows.

Em **Controles → Zona morta dos analógicos**, escolha de 0 a 50% para ignorar movimentos pequenos perto do centro dos dois analógicos. O ajuste vale para todos os controles e o padrão de 0% preserva a resposta anterior. A opção fica no launcher e no menu F1 durante o jogo.

**Escolher o jogador 1:** na tela de título, pressione um botão no controle desejado. Uma tecla, um clique ou um toque seleciona o teclado (**K** também funciona). Pressione **SL** ou **SR** para um Joy-Con na horizontal. Com um Joy-Con esquerdo e um direito, um botão frontal seleciona o par; com várias metades conectadas, segure **L** no esquerdo e **R** no direito que deseja combinar e solte os dois. Volte ao título para escolher de novo.

**Adicionar jogadores:** ao entrar na seleção de personagens, **Controller assignment** destaca a primeira vaga. Pressione **L + R** no controle, **SL + SR** num Joy-Con na horizontal ou **Enter** num teclado disponível para entrar. **Cancel**, **Esc** ou o botão Voltar do jogador 1 cancelam; quando todos entrarem, o jogador 1 confirma com **OK**.

**Reatribuir:** na seleção de personagens, com dois a quatro jogadores locais, pressione **+** no controle do jogador 1 (ou a tecla de Start, ou clique em **−/+**) para abrir o menu de controles. Selecione uma linha para atribuir um controle livre ou trocar dois jogadores e use **Apply**.

**Keyboard Splitter no Windows:** o MK8-online tem uma vaga para o teclado nativo. Se uma tecla mover dois jogadores, abra o menu de controles na seleção de personagens e escolha **Clear all**. Pressione os botões mapeados como **L + R** em cada um dos dois controles virtuais, na ordem dos jogadores, e escolha **Apply**. Isso remove a atribuição do teclado nativo e deixa apenas os controles virtuais enviarem comandos para esses jogadores.

**Separar um par de Joy-Con:** no menu de controles, selecione o jogador que vai receber uma metade e segure **SL + SR** nesse Joy-Con. **Apply** separa o par e **Cancel** mantém. Cada metade passa a controlar o próprio jogador. Pro Controller e teclado podem ser combinados com Joy-Con em qualquer ordem.

**Desconexões:** numa corrida local em tela dividida, quem desconecta fica sem comandos e os demais continuam. Um controle identificável volta à mesma vaga ao reconectar.

Durante uma corrida solo, se o único controle atribuído for desconectado, você pode reconectá-lo sem fio ou conectar outro controle para assumir o Jogador 1. Isso também funciona quando USB e Bluetooth identificam o controle como dispositivos diferentes. As atribuições explícitas de jogadores e os pares de Joy-Cons mantêm suas vagas.

A **vibração HD** funciona no Pro Controller original do Switch, nos Joy-Con individuais e em um par identificável de Joy-Con oficiais via Bluetooth. No Windows, há também um modo opcional para o DualSense via USB. Os demais controles usam a vibração padrão da SDL.

A zona morta dos analógicos começa em 10%. A **intensidade da vibração** começa em 25% para a vibração padrão e os controles Nintendo e em 50% para o DualSense com vibração HD via USB. Se você já escolheu uma intensidade, ela vale para todos os jogadores, mesmo ao trocar de modo. Selecione 0% para desativar a vibração de todos os controles. As opções anteriores ligado e desligado passam a 100% e 0%.

**Vibração HD do DualSense via USB (Windows)**

A vibração HD do DualSense vem desligada. O launcher só baixa a biblioteca depois que você ativa a opção.

1. Conecte o DualSense com um cabo USB de dados. Mantenha o dispositivo de reprodução do controle habilitado no Windows. Continue usando os alto-falantes ou fones habituais para o som do jogo.
2. Em **Configurações → Configurações do jogo → Controles**, ative **Vibração HD do DualSense (USB)**, salve e inicie o jogo. Se ativar a opção em **F1 → Controles** durante a partida e aparecer **Pendente**, feche o menu para salvar. Escolha **F1 → Sair → Sair do jogo** e abra o jogo pelo launcher. **Reiniciar o jogo** mantém o mesmo processo e a instalação continua pendente.
3. Na primeira abertura com a opção ligada, o launcher baixa o [RenHDrum 0.8.0](THIRD_PARTY.md) do GitHub (cerca de 1 MB) e confere o tamanho e o SHA-256. A cópia verificada funciona sem internet e continua disponível após atualizar a build do jogo. O launcher pode permanecer aberto.

Nos estados **Pendente** e **Falha na instalação**, a vibração padrão continua com a intensidade inicial de 25%. **Ligado** indica que o launcher verificou o RenHDrum para esta sessão. A intensidade inicial da vibração HD do DualSense via USB passa a 50%. Um valor salvo, inclusive 0%, sempre tem prioridade. Se a instalação falhar, mantenha a opção selecionada, saia do jogo e abra-o novamente pelo launcher com acesso à internet. Depois que a biblioteca carregar, desligue e ligue a vibração HD no F1 para comparar os modos na mesma sessão. Desligar a opção mantém a cópia local.

Se sentir apenas a vibração padrão, confira se o cabo transmite dados, se o Windows reconhece o dispositivo de áudio de quatro canais a 48 kHz do controle e se o Steam Input ou outro remapeador está ocultando o controle físico. Confira a **intensidade da vibração** e procure `[RenHDrum] DualSense USB ready` em `game.log`. Se a opção estiver indisponível no launcher, atualize a build do jogo para Windows. Via Bluetooth, o DualSense usa a vibração padrão. O modo HD atua apenas nos motores das empunhaduras e mantém o alto-falante e os gatilhos adaptáveis inalterados.

**Direção por movimento:** conecte um controle que forneça giroscópio e acelerômetro à SDL. No menu de pausa da corrida, pressione **Y** para ativar os **controles por movimento** e segure o controle como um volante.

Para usar um controle XInput com um servidor Cemuhook/DSU local, mantenha o mapeamento dos botões. Feche o launcher, defina `MK8_DSU=1:0` no ambiente dele e abra-o novamente. Isso associa o jogador 1 à vaga 0 do servidor em `127.0.0.1:26760`. O formato é `jogador:vaga[:porta]`, com um jogador de 1 a 4 e uma vaga de 0 a 3. Ative os **controles por movimento** conforme indicado acima. Os sensores nativos da SDL e o movimento da Steam têm prioridade. Remova a variável e reinicie para desativar o DSU.

No Windows, o jogo pode ler os sensores de movimento de um Switch Pro Controller via Bluetooth enquanto a Entrada Steam cuida dos botões e analógicos. O leitor de movimento inicia automaticamente. Se o controle desconectar, reconecte-o por Bluetooth para retomar a direção. Se os controles por movimento estiverem indisponíveis na sua configuração, selecione **Desativar Entrada Steam** em **Propriedades → Controle** do jogo na Steam e reinicie para usar o controle nativo. [Relato sobre a Entrada Steam #164](https://github.com/Vnnc1/MK8-online/issues/164)

## Menu do jogo e configurações

O Nativo é o tema padrão do menu do jogo. Neon combina violeta e turquesa, Glacial usa azul e Brasa combina cobre e vinho. As três variações usam os painéis e cursores do jogo. Os avisos também acompanham as cores escolhidas.

Abra o menu com **Home/Guide**, **Menos + Mais** (Back + Start), **F1** ou a chave inglesa. Se o Home deve ficar com o sistema (na Steam ele abre o menu da própria Steam, por exemplo para sair do jogo), desligue **Controles → Home abre os ajustes**; Menos + Mais continua abrindo o menu. Em **Ajustes → Vídeo → Tema do menu**, use esquerda e direita para experimentar as cores. Os botões de ombro L/R (LB/RB) trocam a seção. B volta um nível. Também é possível escolher em **Configurações → Vídeo** no launcher.

Pressione **F1** ou **Menos + Mais** para abrir o menu do jogo. **Jogar** volta à partida ou abre o Perfil Mii; **Ajustes** tem vídeo, áudio, controles e mods. Abra **Sair** no menu principal para reiniciar, voltar à tela inicial ou fechar o jogo. Cada ação pede confirmação. O **menu nativo de configurações**, opcional, acrescenta uma chave inglesa ao menu principal do jogo.

O botão **Info** do menu principal abre a janela local **How to Play**, com controles, drift, itens, assistências e modos. Feche com **Back to game** ou Esc.

No launcher, **Configurações** reúne vídeo, áudio, ícones dos botões, ordem dos controles e mapeamento de teclado e controle. O arquivo `user-no-mii/mk8d.ini` é o mesmo do menu F1. **Jogar → Idioma** oferece as opções Espanhol (Espanha), Espanhol (América Latina) e Português (Portugal). **Salvar configurações** aplica as alterações no próximo início. **Recarregar do jogo** lê os valores gravados pelo menu F1. Não é possível salvar enquanto o jogo ou uma preparação usa os dados.

**Vídeo → Ocultar cursor automaticamente** vem ativado. Em tela cheia, o ponteiro some após dois segundos de inatividade. Usar o mouse, abrir o menu F1 ou sair da tela cheia faz o ponteiro voltar.

Para mudar um mapeamento, selecione o comando em **Configurações → Configurações do jogo → Controles** e pressione a tecla ou o botão no dispositivo correspondente. Em **Configurações do launcher**, você pode trocar a paleta ou ativar **Cantos arredondados**.

## Conta Infinity

**Online → Infinity** faz o login com o Discord. A aba Online abre na Steam: o launcher só contata o Infinity depois que você o escolhe ou tem uma conta. O Infinity está em **teste (beta)**: o servidor oficial é mantido pelo InfinityMP, na América do Sul. Relate problemas nas [issues do projeto](https://github.com/Vnnc1/MK8-online/issues) e diga se jogou por conexão direta ou pelo relay.

1. Escolha **Entrar com o Discord** e conclua no navegador. Confira se a página mostra o mesmo código do launcher.
2. Aceite as regras. O login coloca você no servidor do Infinity no Discord, e sua conta do Discord precisa ter pelo menos 7 dias.
3. Escolha um gamertag se este for seu primeiro jogo do Infinity.

Depois do login, o launcher seleciona o primeiro servidor oficial com vaga e volta para **Jogar**, que mostra o servidor abaixo de **Iniciar jogo**. **Jogar no Infinity** reserva seu lugar nele, ou coloca você na fila quando ele está cheio (**Sair da fila** sai dela), e abre o jogo; depois escolha **Jogar on-line** no jogo. **Iniciar jogo** funciona como antes e não precisa de conta.

Para jogar em outro servidor, escolha **Trocar servidor** e depois **Usar este servidor**. Os oficiais aparecem primeiro; abra **Servidores da comunidade** para ver os de outras pessoas. O launcher guarda sua escolha até você entrar com o Discord de novo.

No jogo, abra o **Menu** e escolha **Infinity** para ver quantas pessoas estão no servidor, as salas abertas a todos com a pista em jogo, a sua sala com o ID dela e os seus amigos. Uma sala de amigos só aparece para quem está nela. Para entrar em uma corrida ou na partida de um amigo, use o **Jogar on-line** do jogo. Um servidor anterior ao DeluxeKartMP 0.3.0 não lista as salas ali.

Só é possível jogar online enquanto você estiver no servidor do Discord. Todos os jogos do Infinity neste computador usam a mesma conta, então **Sair do Infinity** sai de todos eles. Ela fica criptografada para o seu usuário do Windows ou, no Linux, em um arquivo que só o seu usuário pode ler.

## Online com o Nextendo

O Nextendo está indisponível nesta branch. **Iniciar jogo** não tenta conectar ao Nextendo. Use **Online → Infinity**, ou **Online → Steam** e o modo LAN do jogo para jogar com amigos.

Em **Online**, selecione **Remover login salvo do Nextendo** para apagar a credencial local deste perfil sem acessar o serviço. No Linux, é preciso ter o jogo preparado com suporte ao chaveiro.

## Salas Steam com amigos

Cada jogador precisa do próprio jogo preparado (mesma versão 4.0.1 e configuração de DLC, com CTGP Deluxe desativado), de um Mii e da Steam aberta. Abra **Online → Steam** para ver convites e salas. A Steam mostra o launcher como **Spacewar** (AppID 480, o aplicativo de testes da Steam). O launcher lista as salas de MK8-online de amigos conforme a presença deles na Steam fica disponível. Escolha **Entrar** ou aceite um convite para se conectar à sala Steam antes de o anfitrião aparecer na lista LAN do jogo.

1. Como anfitrião, escolha **Online → Steam → Criar sala**, depois **Convidar** ao lado do amigo em **Amigos da Steam**, ou use **Convidar pela Steam**. O jogo do anfitrião abre e cria a sala LAN.
2. **Amigo:** aceite o convite no launcher (**Aceitar**), no chat da Steam ou com **Entrar** na sala do amigo e escolha **um ou dois jogadores locais**. O jogo abre a lista de salas LAN e entra; com dois jogadores, o segundo se registra e escolhe o Mii antes.
3. Todos escolhem personagem e kart; o anfitrião define as regras.

Se a entrada automática parar, continue à mão: no menu principal, segure **L + R** e clique o **analógico esquerdo** para mostrar **LAN Play**. O anfitrião usa **Create Room**; os convidados escolhem a sala em **Lobby**.

**DLL Steam:** o launcher tenta a DLL configurada, a pasta de dados e a pasta do executável e depois procura nas bibliotecas Steam instaladas, passando à próxima candidata se uma não inicializar as interfaces necessárias. Se ainda faltar `SteamAPI_SteamFriends_v017`, aponte `MK8_STEAM_DLL` para o caminho completo de uma `steam_api64.dll` compatível (`libsteam_api.so` no Linux) e reabra o launcher.

**Limites conhecidos:** um amigo com o launcher fechado verá a Steam tentar abrir o Spacewar; abra o launcher e use **Entrar**. Uma corrida completa entre dois PCs ainda não foi qualificada, e só dois jogadores foram testados (o jogo aceita até 12 em LAN).

## DLC Booster Course Pass

Importe na preparação (**Arquivos do jogo**) ou depois em **Jogar → Conteúdo adicional → Booster Course Pass**: selecione o NSP ou NSZ do Booster Course Pass v65536 (título `0100152000023001`) e, se necessário, suas chaves, e use **Importar DLC NSP/NSZ…**. O importador confere os hashes dos NCAs, o CNMT e os arquivos extraídos. Uma reinstalação com falha preserva a instalação anterior.

Em **Jogar → Conteúdo adicional → Booster Course Pass**, use o interruptor depois que o launcher verificar a instalação. Uma nova importação começa desativada. Desativar mantém os arquivos importados e os saves. **Reinstalar ou selecionar outro NSP/NSZ** permite escolher outro pacote. O launcher substitui os arquivos depois de validá-los.

## Pacote de pistas CTGP Deluxe

O CTGP Deluxe 1.1.1 foi feito para o MK8 3.0.3. O MK8-online adapta seus recursos de pistas ao 4.0.1 sem executar o plugin original. A compatibilidade é incompleta: persistem bugs por pista, defeitos gráficos e quedas de desempenho.

1. Baixe o CTGP Deluxe em [ctgpdx.com](https://www.ctgpdx.com/download) (uso pessoal) e extraia.
2. **Jogar → Conteúdo adicional → CTGP Deluxe**: escolha a pasta extraída (a que tem `atmosphere/`) e clique em **Importar CTGP…**. No mesmo disco da pasta de dados leva segundos e não ocupa espaço extra (hardlinks). Escolha onde ficam as pistas:
   - **Em 16 copas novas (padrão)** — as 64 pistas em mais duas páginas de copas (L/R), com nomes, imagens, músicas e ícones próprios.
   - **No lugar das copas do jogo base** — 48 pistas, +16 com o DLC.
   - **No lugar das copas do DLC** — 48 pistas ao lado das 48 originais; requer o Booster Course Pass.
3. Em **Jogar → Conteúdo adicional → CTGP Deluxe**, ligue o interruptor depois que o launcher verificar a importação. Uma nova importação começa desativada. Desligue o interruptor para jogar o jogo original. Com o CTGP ligado, o jogo usa saves próprios, criados uma vez como cópia dos seus.

Com o CTGP Deluxe ativado, **Iniciar jogo** abre offline e mantém a configuração da DLC. Os menus próprios e o botão aleatório do CTGP não estão disponíveis. Os fantasmas de staff são os da pista original. O MK8-online não distribui o CTGP.

Se você importou o pacote antes da 0.7.1, selecione a mesma pasta extraída do CTGP em **Importar novamente…** para atualizar as cores das copas, músicas, nomes localizados das pistas e rótulos dos consoles. Seu save do CTGP é preservado.

## Mods de RomFS

Use mods feitos para o MK8 Deluxe 4.0.1. Em **Jogar → Conteúdo adicional → Mods RomFS**, escolha **Instalar de um ZIP**, informe um nome e selecione o ZIP. Ele pode conter uma pasta `romfs/` ou pastas de recursos como `Driver/`, `Audio/` e `Model/`, inclusive dentro de outra pasta. Mods novos começam desativados. **Abrir pasta de mods** também permite instalar manualmente em `<nome do mod>/romfs/`.

Use a tabela para ativar, renomear, excluir ou mudar a ordem dos mods. As mudanças valem na próxima execução. Os mods mais abaixo têm prioridade quando substituem o mesmo arquivo. Quando uma falha deixa um registro de mods, o launcher tenta reproduzi-la automaticamente até a tela de título, offline e num perfil de teste. Ele desativa o mod ou a combinação que conseguiu isolar e mostra o resultado com a opção **Abrir log**. Se o teste não isolar a falha, a mensagem lista todos os mods ativos que foram desativados para recuperar o jogo. Falhas durante uma corrida ou online podem exigir o cenário original para reprodução.

Com Nextendo disponível e mods RomFS ativos, **Iniciar jogo** oferece a opção de carregá-los ou iniciar sem mods. **Não mostrar novamente** guarda a escolha. Use **Configurações → Configurações do launcher → Restaurar pergunta sobre mods no Nextendo** para voltar a perguntar. **Iniciar offline** carrega os mods ativos. Use apenas mods cosméticos no Nextendo. [Termos do Nextendo](https://nextendo.network/tos)

Só arquivos de RomFS são carregados: patches de ExeFS, patches IPS, cheats e plugins executáveis não funcionam. Um mod que troca o layout do menu (`UI/cmn/common.sarc` ou `menu.sarc`) desliga a entrada nativa do Menu do launcher enquanto estiver ativo. Combine os mods instalados à mão com seus amigos da Steam. Para o CTGP Deluxe, use o importador acima.

## Fontes do console

Por padrão, os diálogos usam fontes substitutas (Segoe UI antes de Arial no Windows). Para usar fontes extraídas do seu próprio Switch:

1. Com homebrew funcionando, coloque o `.nro` dos [releases do SharedFontDumper](https://github.com/simontime/SharedFontDumper/releases) em `switch/` no SD e abra pelo Homebrew Menu. Pressione **A** para extrair TTFs individuais e **+** para sair.
2. Copie a pasta `fonts` do SD para o PC.
3. Em **Jogar → Conteúdo adicional → Fontes do jogo**, use **Importar pasta de fontes**. É necessário `FontStandard.ttf` ou `nintendo_udsg-r_std_003.ttf/.bfttf`; fontes regionais/de botões são opcionais.

O interruptor **Usar fontes importadas** seleciona as fontes do console. Desligue para usar a fonte do sistema e manter os arquivos importados. As mudanças valem no próximo início. `shared_font.bin` e arquivos de firmware não são aceitos.

## Relatar um problema

Em **Suporte → Gerar relatório**, crie o ZIP de diagnóstico e anexe a uma [issue](https://github.com/Vnnc1/MK8-online/issues) com CPU/GPU, versão do launcher, o que você fez e o que aconteceu. Para multijogador, anexe relatórios dos **dois** PCs. Os relatórios incluem logs do jogo, da build, das ferramentas e do DLC; caminhos pessoais e nomes de conta são ocultados, e saves e chaves ficam de fora. Revise os anexos antes de compartilhar. Nunca publique ROMs, chaves do console ou arquivos privados.

A aba **Suporte** também prepara um rascunho de issue no GitHub para você revisar e publicar; nada é enviado automaticamente.

Se o jogo travar, deixe a janela aberta e volte ao launcher com **Alt+Tab**. Use **Suporte → Gerar relatório** antes de fechar o jogo. O launcher solicita uma captura das threads do jogo em execução e cria o ZIP mesmo se o tempo de espera acabar. Erros de inicialização podem incluir a etapa da falha, o executável e o diretório de trabalho envolvidos. Se o Vulkan perder o dispositivo, o `game.log` inclui um resumo de até 64 tentativas recentes de submissão.

## Solução de problemas

| Sintoma | O que fazer |
| --- | --- |
| A build parou com a mensagem `MAX_PATH` do RomFS | Instale a 0.5.0 ou mais nova, mantenha a mesma pasta de dados e tente de novo em **Instalar → Preparar jogo**. O trabalho concluído é reaproveitado. |
| O jogo fecha inesperadamente | O launcher mostra a última mensagem fatal do runtime e guarda um ZIP de diagnóstico em **Suporte**. Anexe-o a uma issue. |
| Uma correção da versão nova não aparece | Escolha **Atualizar a build** em **Instalar → Preparar jogo**. A maioria das correções do runtime exige recompilação. |
| Engasgo na primeira vez que um efeito aparece | Esperado com cache de shaders frio; o cache em disco ajuda nas corridas seguintes. |
| Lista de amigos Steam vazia ou falta `SteamAPI_SteamFriends_v017` | Veja [DLL Steam](#salas-steam-com-amigos). |
| O controle não responde | Informe o modelo e o tipo de conexão junto com o relatório de **Suporte**. |
| Linux: **Ferramentas** diz que o Python 3.12 não foi encontrado | Desde a 0.7.1, o launcher baixa um Python 3.12 privado quando o sistema não tem um. Se o erro aparecer, confira a conexão, ou defina `MK8_PYTHON312` com o caminho de um Python 3.12 e reabra o launcher. O launcher também procura instalações do uv em `UV_PYTHON_INSTALL_DIR` ou `XDG_DATA_HOME/uv/python`. |
