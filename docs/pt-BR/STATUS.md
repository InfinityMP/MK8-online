# Estado do projeto

Por padrão, Home/Guide abre as configurações. Desative **Botão Home abre as configurações** em Controles para deixar o botão com o sistema. Menos + Mais e F1 continuam funcionando. Alternar do controle para o teclado durante a navegação no menu não dispara mais a asserção de tecla do ImGui.

As builds de desenvolvimento traduzem mais mensagens da instalação de ferramentas e da preparação do jogo, verificam atualizações em segundo plano e evitam reler logs ocultos quando a operação termina.

Controles XInput podem receber movimento de um servidor DSU local. Veja o [guia de controles](GUIDE.md#controles).

Os pacotes Linux de desenvolvimento reutilizam o importador de DLC incluído mesmo quando montados a partir de uma cópia do repositório no Windows. A importação e a reinstalação passaram no Ubuntu 24.04 via WSL sem o SDK .NET do sistema no PATH.

[English](../en/STATUS.md) · **Português** · Atualizado em 07/12/2026 · Versão pública 0.7.1 · [Notas da 0.7.1](../releases/0.7.1.md)

Nas builds de desenvolvimento no Ubuntu 24.04, **Preparar jogo** pode pedir autorização pelo sistema para instalar os pacotes ausentes. A preparação continua após a verificação. A autorização gráfica ainda precisa de teste real.

No Linux sem Python 3.12, o launcher de desenvolvimento instala o interpretador privado sem os links simbólicos opcionais que bloqueavam a preparação na 0.7.1. [#367](https://github.com/Vnnc1/MK8-online/issues/367)

Se o instalador encontrar outro AppImage de mesmo nome e conteúdo diferente, ele mostra o caminho e preserva o arquivo. Escolha outra pasta do programa. Uma cópia idêntica pode ser reutilizada. [#344](https://github.com/Vnnc1/MK8-online/issues/344)

A 0.7.1 é a versão pública atual. Ela traz a prévia do Mii animada com as animações do próprio jogo, recuperação de `config.json` e perfil Mii danificados, mensagens claras para falhas de preparação, travas e GPUs sem Vulkan 1.3 (#312, #321, #326), menos memória em sessões longas (#206), filtragem anisotrópica (#311), resolução dinâmica e compilação de shaders mais estáveis em PCs fracos, dois controles com a Entrada Steam (#278), o erro 2618-0006 do Nextendo no Windows, mods RomFS e correções do CTGP Deluxe. No Linux e no Steam Deck, o pacote prepara sozinho um Distrobox Ubuntu 24.04 e cria o atalho **MK8-online — Jogar** para a Steam; esse fluxo é novo e ainda está em testes, sem confirmação num Steam Deck físico. O jogo continua experimental e não está 100% pronto. [Notas completas](../releases/0.7.1.md)

O menu principal do F1 tem uma opção **Sair**, com confirmação para reiniciar, voltar à tela inicial ou fechar o jogo. [Detalhes do menu](log/launcher-install.md)

Esta página é o resumo atual. Investigações datadas, medições e evidências por issue ficam no [registro técnico](log/README.md). As pendências estão no [roteiro](ROADMAP.md).

A instalação pelo launcher da 0.7.0 começa pelos arquivos do jogo. A ação **Preparar jogo** instala as ferramentas que faltam e compila o jogo. Uma pasta 4.0.1 extraída pode usar as fontes padrão do sistema. **Atualizar a build** reaproveita uma biblioteca de jogo compatível e verificada. Quando não for possível confirmar a compatibilidade, o launcher faz a preparação completa. Instalações novas e atualizações da 0.6.5 chegaram à tela de título no Windows e no Linux. [Validação da versão](log/releases.md#ensaio-dos-pacotes-070-2026-12-04)

Os créditos do projeto e os links dos perfis estão no fim da página **Suporte**.

No modo portátil, o **Suporte** mostra qual pasta mover e avisa quando os dados ficam fora dela. No Windows, **Baixar ZIP portátil** verifica o arquivo e mostra onde ele foi salvo para substituir o `Launcher.exe` manualmente. [Registro do launcher](log/launcher-install.md#modo-portátil-do-windows-no-suporte)

**Jogar → Saves → Importar save** valida o save de conta extraído da versão 4.0.1, guarda um backup do destino escolhido e substitui o save do jogo normal ou do CTGP. [Guia de importação](GUIDE.md#importar-saves)

A etapa Arquivos do jogo oferece pacotes e pasta já extraída como escolhas separadas. Para uma pasta, ela mostra o executável, os recursos e a versão detectada nos metadados antes da preparação. Instalar tem duas etapas, Arquivos do jogo e Preparar jogo. Instalações e atualizações posteriores de conteúdo ficam em Jogar.
O Nextendo está indisponível nesta branch. **Iniciar jogo** não tenta conectar ao Nextendo. Use **Online → Infinity**, ou **Online → Steam** e o modo LAN do jogo para jogar com amigos.


A correção da 0.7.1 abre a pasta de mods RomFS da instalação no Windows. **Jogar → Conteúdo adicional → Mods RomFS** instala mods ZIP e gerencia seus nomes, ordem e estado. Após uma falha com mods ativos, testes offline de inicialização tentam isolar a causa. O launcher desativa o conjunto confirmado ou o conjunto ativo, quando o teste é inconclusivo, e mostra o resultado.

Novas importações do CTGP preservam as cores das copas, reproduzem as músicas diretamente do stream correspondente e recuperam os nomes localizados e os rótulos dos consoles das pistas retrô. Pacotes existentes podem ser importados novamente sem substituir seus saves. **Vídeo → Pular quadros** funciona em corridas solo e em tela dividida e começa desativado.

A revisão 4 do pacote CTGP usa o banco de sons de cada pista personalizada quando disponível e mantém os efeitos compartilhados de corrida. No layout de copas acrescentadas, DS Rainbow Road usa o evento nativo de música de seis canais.

A revisão 5 restaura as sete músicas do jogo original selecionadas pelo CTGP 1.1.1. Para atualizar um pacote existente, importe-o novamente.

A aba Online abre na Steam; **Online → Infinity** faz o login com o Discord e lista os servidores, e **Jogar → Jogar no Infinity** abre o jogo no escolhido. **Iniciar jogo** continua offline e não precisa de conta. Um servidor da lista não pode mandar o jogo para um endereço privado ou local, a menos que ele próprio esteja neste computador. Duas instâncias do jogo no mesmo PC correram juntas em um servidor local, por conexão direta e pelo relay, apareceram uma para a outra em Amigos e entraram na sala de um amigo pela lista e pelo código. O servidor oficial do InfinityMP (América do Sul) está no ar desde 15/12/2026; o jogo entre duas casas por ele ainda não foi testado nesta branch. O menu dentro do jogo mostra o Infinity (salas, pistas, amigos) no lugar do Nextendo; conferido no jogo aberto no Windows, menos a lista de salas, que precisa do DeluxeKartMP 0.3.0 no servidor. O botão do Nextendo fica desativado. A integração continua no código.

A prévia 3D inicia ao abrir o editor de Mii. No Linux, se o processo da página do WebKit falhar, o launcher recarrega a página uma vez e desativa o WebGL até fechar a janela. Alterações não salvas podem ser perdidas.

**Perfil Mii** usa um menu suspenso para os perfis salvos e pede confirmação para excluir o perfil selecionado. **Configurações** separa os controles do jogo da paleta e do estilo dos cantos do launcher. Os padrões do primeiro uso são Original 16:9, zona morta de 10%, vibração de 25% e o limite original de 30 FPS em tela dividida com três ou quatro jogadores. A opção Bloom mostra a N64 Rainbow Road em 16:9.

As configurações do jogo usam uma barra fixa para salvar, um controle de volume e diagramas para os ícones de botões e o mapeamento do controle. O launcher bloqueia essas opções durante a execução e lê os valores gravados quando o jogo fecha ou o processo muda.

No pacote Windows da prévia 0.7.0, a [leitura de um amiibo sintético](log/mii.md#desbloqueio-de-traje-amiibo-e-persistência-na-070) desbloqueou o traje de corrida do Mario, que continuou disponível após reiniciar o jogo.

Duas instâncias Windows com contas Nextendo separadas confirmaram a [lista nativa de amigos e a entrada pelo ID da sala](log/nextendo.md#teste-de-amigos-com-duas-instâncias-windows). A entrada pelo nome do amigo ficou desativada no MK8-online. Duas instâncias do Nextendo Ryujinx 1.10.7 executando MK8 4.0.1 reproduziram o botão desativado e entraram na mesma sala pelo ID.

A candidata Windows abriu, fechou e reabriu o cartão de amigo do Nextendo com e sem os recursos Mii opcionais. O modelo e os retratos apareceram com os recursos instalados.

No Bazzite e em outros sistemas OSTree com Distrobox, o pacote de desenvolvimento oferece o ambiente Ubuntu mesmo quando o launcher já abre no sistema. [#330](https://github.com/Vnnc1/MK8-online/issues/330)

## Qualificação

`gameplay_verified` e `multiplayer_verified` continuam `false`. A qualificação exige, juntos: menu, corrida inteira, reinício/save, imagem, áudio, controle e velocidade do relógio. O multijogador exige validação separada em duas máquinas. Os marcos abaixo são observações, não um percentual de conclusão.

| Área | Progresso atual | Próximo marco |
| --- | --- | --- |
| Launcher | Janela nativa, preparação guiada com fonte alternativa para baixar o Zig no Windows, instalador, atualizações, desinstalação, relatórios, links do GitHub e Discord da comunidade, leitura direta de recursos de novas importações, gravação adiada para edições rápidas nos caminhos do jogo; inglês, português do Brasil e espanhol, incluindo diagnósticos das ferramentas, com inglês para idiomas sem suporte | Atualização a partir de versões anteriores em mais PCs |
| Menu do jogo | Nativo, Neon, Glacial e Brasa com avisos na mesma paleta e navegação por controle | Reteste com controle físico |
| Diagnósticos | O launcher de desenvolvimento identifica violações de acesso no Vulkan da Intel quando o registro situa a instrução da falha em `igvk64.dll`. ZIPs de suporte incluem o contexto de falhas na inicialização, submissões Vulkan recentes após perda do dispositivo e capturas das threads do jogo em execução | Relatórios do hardware afetado |
| Corrida solo | Taça Cogumelo inteira, com replays e progresso preservados após reinício; batalhas, MKTV e Contra o Relógio alcançados; as 160 pistas (48 base, 48 DLC, 64 CTGP) carregadas no Contra o Relógio | Qualificação completa de imagem, áudio, controle e reinício/save |
| Mii | Criador com opções numeradas quando a prévia 3D está indisponível, preparação automática dos modelos do jogo com nova tentativa ao reabrir um perfil salvo, perfis transferíveis em `.charinfo` e o renderer Mii do próprio jogo (retratos, roupas, piloto, minimapa) | Mii nos lobbies LAN, comparação com recursos do console |
| Multijogador | Apenas em versões anteriores. Corrida VS mundial concluída no Nextendo. A distância da câmera e o enquadramento ultrawide acompanham o piloto local no VS mundial. A bandeira do país da conta foi verificada na lista antes da corrida. As salas Steam permitem convites e a LAN foi testada localmente. | Uma corrida Steam completa entre dois PCs |
| Gráficos | Runtime Vulkan com correção de bloom em resoluções ampliadas em Vancouver Velocity e iluminação do MKTV verificada após corridas VS; FSR 1, FSR 3.1.6 (executado na RX 580), FSR 4 / DLSS (só testes de capacidade); ultrawide experimental com geração de quadros. A prévia 0.7.0 amplia o suporte à câmera de um piloto para o VS local em equipes e os cinco modos de batalha local e preserva o enquadramento original em tela dividida com dois jogadores. | DLSS em RTX, FSR 4 em RDNA 4; mais pistas e GPUs |
| Seletor de câmera | A inicialização normal começa em terceira pessoa para cada jogador local. Abra as estatísticas do kart ou pause para trocar a vista com o analógico ou com o painel de câmera do jogador. Os testes com controles físicos cobriram modo solo, tela dividida com dois jogadores e o atalho no Joy-Con horizontal. O guest 4.0.1 recompilado fornece os hooks de câmera e entrada. | Testes físicos com três ou quatro jogadores e outras combinações de pista |
| Desempenho | Cerca de 60 FPS nas janelas de corrida medidas no PC de teste | Estabilidade de VRAM em copas repetidas, engasgos com cache frio, mais hardware |
| Controles | Direção por movimento via SDL e leitura automática experimental com um Switch Pro Controller via Bluetooth e a Entrada Steam no Windows | [Verificação de controles](log/controllers.md#movimento-do-switch-pro-controller-com-entrada-steam-164) |
| Linux | AppImage/tar.gz testados no Ubuntu 24.04, renderização em Intel Iris Xe e início direto do modo Solo confirmado no modo de jogo de um Legion Go com o AppImage de teste da #232 | Corrida completa em um Steam Deck físico ([#232](https://github.com/Vnnc1/MK8-online/issues/232)) |

## Build Windows 0.6.4 para teste

- Um menu personalizado do CTGP continua disponível após atualizar o launcher enquanto falta o novo ambiente de ferramentas. Instale as ferramentas para restaurar a chave inglesa no menu combinado. [Detalhes da inicialização do CTGP](log/ctgp-dlc.md#inicialização-com-menu-personalizado-do-ctgp-antes-de-instalar-as-ferramentas-259)

O instalador na `fix-chore` reúne as mudanças desde a versão pública 0.6.3. [Mudanças e roteiro de teste](../releases/0.6.4.md) · [Reteste das 49 issues na 0.6.4](log/integration.md#reteste-das-49-issues-na-064)

- Após a 0.6.4: o importador da DLC aceita dumps reempacotados do Booster Course Pass (#250 #251 #225 #185), a janela do instalador rola e muda de tamanho com escala alta (#253) e a consulta de versões do FSR 4 informa a GPU para a RDNA 4 listar a 4.1.2 (#248). A opção Música das pistas silencia as faixas e a música da Superestrela (#236). Dumps reconvertidos do jogo base e da atualização são aceitos com conferência de cada arquivo extraído (#144). Cada release passa a levar o `recomplauncher.json` do RecompLauncher (#207). [Issues novas após a 0.6.4](log/integration.md#issues-novas-após-a-064-248-250253)
- O reprodutor dos créditos do jogo base recebe a trilha sonora embutida e entrega áudio e vídeo aos decodificadores na ordem dos tempos de decodificação.
- Na 0.7.0, é possível desativar uma instalação danificada do Booster Course Pass em **Jogar → Conteúdo adicional** e iniciar o jogo base enquanto o DLC é reparado. [Teste de recuperação do DLC](log/ctgp-dlc.md#desativar-arquivos-danificados-do-booster-course-pass) As builds de desenvolvimento indicam os tamanhos encontrado e esperado dos arquivos da DLC ou apontam divergência de SHA-256 quando os tamanhos coincidem.
- A tela cheia oculta por padrão o ponteiro do mouse quando fica parado. A preferência é compartilhada entre o launcher e os ajustes de vídeo do jogo. [Ocultação do cursor em tela cheia](log/graphics.md#ocultação-do-cursor-em-tela-cheia)

## Versão 0.6.3

- **0.6.3:** as corridas voltam a rodar a 60 FPS. Desde a 0.6.0, as verificações do upscaler e da geração de quadros liam variáveis de ambiente em todo draw; num Grand Prix com 12 pilotos numa RX 580, um terço da thread de renderização ia para isso, e a corrida ficava entre 27 e 45 FPS, em câmera lenta (#133). Agora cada opção é lida uma vez. A 0.6.3 também traz as correções da 0.6.2 abaixo.

- **0.6.2:** no Linux, o launcher volta a reconhecer a build (as capacidades de tela dividida e LAN eram lidas de uma DLL do Windows, #128); com a Steam no Wayland, o jogo usa XWayland para o Steam Controller sair do modo desktop (#131); resultados de oclusão indisponíveis no driver não encerram mais o jogo (#127).

- **0.6.1:** o Nextendo passou a ter 45 s para renovar o login e buscar o token do jogo; antes, com conexão lenta, o token nem era pedido e o jogo fechava com código 2 (#125). O log registra o motivo e o launcher explica a falha.

## Versão 0.6.0

- **Linux na mesma árvore:** o porte Linux ([PR #83](https://github.com/Vnnc1/MK8-online/pull/83)) agora é construído a partir da árvore principal, junto com o Windows. O launcher Linux procura um Python 3.12 de 64 bits (#112, #119) e inicializa os controles pelo SDL (#120).
- **PRs integradas:** temas do Menu (#92), distância da câmera (#107), 60 FPS em 3–4 jogadores (#108), opção de bloom (#109), entrada Steam com 1–2 jogadores (#110), controles (#75), correções Vulkan (#102, #104, #105, #106), recursos Mii após mover a pasta portátil (#116), mods de RomFS (#117) e documentação (#100).
- **Correções desta rodada:** cena 3D preta na primeira corrida com o cache vazio; idioma do navegador no launcher e no Menu; chinês simplificado e tradicional (#99); ultrawide mantido com geração de quadros; estouro de VRAM em resolução alta; vídeos substituíveis por mods; Pascal/GTX 10 (#114).
- **Testes:** 140 testes Rust com formatação e Clippy; 196 testes Python em 48 módulos das áreas alteradas; fluxo completo pelo launcher numa instalação limpa (ferramentas, build, DLC, Mii, corrida).

## Última validação local

- O launcher verifica a versão dos metadados ao selecionar uma pasta extraída. Se faltarem os metadados da 4.0.1, a preparação orienta a selecionar uma pasta atualizada ou os pacotes de jogo base e atualização. [Verificação de pasta extraída](log/launcher-install.md#verificação-da-pasta-extraída-269)
- O launcher e o menu Controles do F1 compartilham uma zona morta de 0 a 50% para os dois analógicos. O padrão preserva a resposta anterior. [Registro de controles](log/controllers.md#zona-morta-ajustável-nos-analógicos)
- Build limpa com jogo, atualização, DLC e chaves de uma vez: 26,7 min, DLC importada em cerca de 20 s, corrida aberta pelo launcher a 60 FPS.
- RX 580 2048SP: Mario Kart Stadium a 60 FPS com o cache vazio; Twisted Mansion em 2× (4K interno) sem esgotar a VRAM em 3 de 3 corridas (antes, 3 de 4 esgotavam); ultrawide 32:9 com 120 de 120 quadros gerados.
- Menu principal em chinês simplificado; mod de RomFS servindo o vídeo do menu.

## Pendências

- Retângulo de luz com bordas retas no piso de pistas escuras (Twisted Mansion) e luzes dos karts no CTGP.
- A resolução dinâmica do jogo refaz os alvos de renderização a cada quadro quando a GPU não mantém 60 FPS.
- Prévia do Mii diferente depois de trocar o save por outro (o save guarda uma cópia do Mii).
- GPUs integradas Intel, monitor 4K em tela cheia e monitor 32:9 real precisam de reteste com logs de jogadores.
- Corrida Steam entre dois PCs.

## Medições

Xeon E5-2666 v3 / 16 GB RAM / RX 580 2048SP, trechos de corrida de uma Taça Cogumelo completa:

| Pista | FPS médio | Tempo de quadro p95 |
| --- | ---: | ---: |
| Mario Kart Stadium | 59,99 | 17,46 ms |
| Water Park | 59,98 | 17,45 ms |
| Sweet Sweet Canyon | 59,97 | 17,46 ms |
| Thwomp Ruins | 59,99 | 17,33 ms |

Excluem as janelas de captura e não garantem 60 FPS em toda cena nem em outros PCs.

## Como atualizar esta página

Mantenha esta página curta e atual: substitua linhas desatualizadas em vez de acrescentar. Detalhes datados (relatórios, logs, medições, raciocínio) vão para o registro técnico, uma seção por tema, a mais recente primeiro. Atualize o [resumo em inglês](../en/STATUS.md) na mesma mudança.
