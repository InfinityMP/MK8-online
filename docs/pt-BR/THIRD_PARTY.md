# Dependências e atribuições

[English](../en/THIRD_PARTY.md) · **Português**

## Vibração do DualSense via USB (Windows, opcional)

O [RenHDrum 0.8.0](https://github.com/trzz1214/RenHDrum/releases/tag/v0.8.0), de Three-Dola, converte a vibração em sinais para os atuadores esquerdo e direito pela [API em C](https://github.com/trzz1214/RenHDrum/tree/0f6875bd193f215271b6f44fe3566211e7615d6d). O launcher do Windows baixa a `renhdrum.dll` oficial somente após a ativação. O launcher inclui a [licença MIT, os avisos do projeto e a licença BSD do Opus](../licenses/RenHDrum-0.8.0.txt) e grava o conteúdo em `NOTICES.txt` ao lado da biblioteca em cache.

A versão fixada para Windows x64 tem 1.053.696 bytes e SHA-256 `cbacf4eae2527bda6835b155c5d03da519723dfef4aa0b61d61ac796645c7338`. Consulte o [guia de configuração USB](GUIDE.md#controles).

## Ícones da comunidade

Os ícones do GitHub e do Discord na barra lateral do launcher vêm do Bootstrap Icons 1.11.3. [Projeto](https://github.com/twbs/icons/tree/v1.11.3) · [Licença MIT](../licenses/bootstrap-icons-MIT.txt)

## Ícones dos serviços online

O launcher usa as marcas fornecidas da Steam e do Nextendo para identificar os dois seletores da página Online.

## Online pelo Infinity

O online pelo Infinity foi escrito por anarqz para o [InfinityMP](https://github.com/InfinityMP): a conta, as vagas, os amigos e as salas no launcher (`apps/launcher/src/infinity/`), o backend de rede e o menu do Infinity no runtime (`runtime/mk8/net/infinity.h`, `runtime/mk8/net/infinity_friends.h`, `runtime/mk8/support/infinity_race.h`, `runtime/mk8/ui/menu_infinity.h`) e sua etapa de build (`toolchain/infinity.py`). Ele é distribuído aqui sob a GPL-3.0-or-later do projeto. O servidor de jogo é o [DeluxeKartMP](https://github.com/InfinityMP/DeluxeKartMP), construído sobre o [NobodyPlaysLonelyNow](https://github.com/InfinityMP/NobodyPlaysLonelyNow).

Cada um desses arquivos traz seu aviso de copyright: mantenha-o quando o código for reutilizado ou adaptado, como a GPL-3.0 exige. Pedimos também que o InfinityMP seja creditado aqui quando outro serviço online for construído sobre este backend.

## Criador de Miis

O FFL.js de Arian Kordi desenha a cabeça do Mii com a biblioteca local de peças AFL. A prévia do corpo lê o modelo do jogo preparado pelo jogador. O download das peças usa a cópia do CDN do Miitomo no Internet Archive descrita abaixo. O launcher continua servindo a licença AGPL-3.0 do FFL.js em `/vendor/ffl/LICENSE`.

## Configurações do launcher

Gohanlevi7 contribuiu com os diagramas de controles, o controle único de volume e a rolagem única nas Configurações, adaptados para a 0.7.0. [Contribuição original](https://github.com/Vnnc1/MK8-online/pull/277)

## Fonte do botão Iniciar jogo

O botão principal de Jogar usa a fonte Orbitron, dos autores do projeto Orbitron. [Snapshot do Google Fonts](https://github.com/google/fonts/tree/8b0a1d0f5983c89bc2b93f1b5fb55f9e252744b5/ofl/orbitron) · [Licença SIL Open Font License 1.1](../licenses/Orbitron-OFL.txt)

## Cores do menu do jogo

As paletas Neon, Glacial e Brasa se inspiram nas cores das pistas Electrodrome, Mount Wario e Grumble Volcano. As prévias do launcher foram capturadas na build local para Windows. [Guia de pistas da Nintendo](https://www.nintendo.com/my/switch/aabp/course/index.html)

O banner em Jogar é decodificado da arte da tela de título do Mario Kart 8 Deluxe 4.0.1 do jogador. O decodificador BC7 usa o bcdec de Sergii Kudlai do snapshot fixado do SMM2Recomp. A licença está preservada em `upstream/smm2recomp/recomp/third_party/bcdec/LICENSE`.

## País da conta Nextendo

Referências para o serviço nativo de amigos e o formato da presença: [emulador de referência Nextendo](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/95b8be0b486f0321e3667d39a0317f456c37e5af/src/Ryujinx.Horizon/Sdk/Friends/Detail/Ipc/FriendService.cs) e [permissões Nextendo](https://wiki.nextendo.network/developers). Os campos da requisição e dos registros do MK8 4.0.1 foram conferidos de forma independente no SDK local.

O [formato usado pelo cliente de referência](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/95b8be0b486f0321e3667d39a0317f456c37e5af/src/Ryujinx.HLE/HOS/Services/Account/Acc/AccountService/CachedAccountInfo.cs) documenta o registro da conta Nintendo de 0x68 bytes e o país no deslocamento 0x20. O MK8-online implementa a resposta em seu próprio serviço de contas e lê o país do jogador pela sessão OAuth existente.

## Tela dividida com 5–8 jogadores (branch experimental)

`runtime/mk8/eight_players/mk8dx8p.cpp` é o mod [mk8dx-8p](https://github.com/LorenzoMorelli/mk8dx-8p) de LorenzoMorelli, commit `87856f9b5ce6e8043a61af39b4c78acd628694a1`, adaptado para rodar dentro do jogo recompilado (alterações marcadas com `MK8-online:`). Ele é distribuído sob a [GPL-2.0](../licenses/mk8dx-8p-GPL-2.0.txt); não foi encontrado aviso de "versão posterior", então o port fica fora das versões públicas até o autor concordar com uma licença compatível com GPL-3.0-or-later. [Notas do port](../../runtime/mk8/eight_players/README.md)

## Códigos de idioma do jogo

Os nomes dos idiomas de sistema e os índices do NACP para espanhol latino-americano e português europeu foram conferidos na libnx. [Declarações de idiomas do sistema](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/set.h) · [Tabela de idiomas do NACP](https://github.com/switchbrew/libnx/blob/master/nx/source/runtime/nacp.c)

## Cadência das câmeras em tela dividida

As [notas do Racing 8 DX Recomp](https://github.com/galarianpikachu2021-hue/Racing-8-DX-Recomp/blob/main/COOPERATE.md) e a [investigação do Mush8](https://github.com/c22dev/mush8/pull/16) ajudaram a localizar o escalonador de câmeras do MK8 4.0.1. A adaptação deste projeto atua na configuração da corrida que alimenta esse escalonador. Os testes e as medições locais estão em [registro técnico](log/README.md).

A atribuição de controles dentro do jogo e a recuperação da posição dos jogadores vêm da contribuição de PlugNChug. A verificação das unidades C geradas com terminações LF ou CRLF foi adaptada da contribuição de DieMitchell. [PR #75](https://github.com/Vnnc1/MK8-online/pull/75) · [PR #83](https://github.com/Vnnc1/MK8-online/pull/83)

## Distribuição nativa para Linux

O AppImage amd64 e o tarball vêm do porte de mitch030504 (DieMitchell). O empacotamento fixa o SHA-256 do appimagetool e do runtime AppImage Type 2 e inclui a licença MIT do runtime no AppImage. As licenças e os créditos do porte acompanham a revisão Linux. [PR #83](https://github.com/Vnnc1/MK8-online/pull/83) · [Licenças e dependências do porte](https://github.com/Vnnc1/MK8-online/blob/edfc423697977594b49db64b67c433c73086664f/docs/THIRD_PARTY.md)

## Headers do FidelityFX Frame Generation — 20/11/2026

`runtime/mk8/graphics/ffx/ffx_framegeneration.h`, `ffx_framegeneration_api_types.h` e
`vk/ffx_api_framegeneration_vk.h` são cópias não modificadas dos headers públicos do
[FidelityFX SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK), licença MIT, Copyright (C) 2026
Advanced Micro Devices, Inc.; apenas os caminhos de `#include` foram ajustados à árvore deste projeto e o aviso MIT
foi preservado em cada arquivo. O provedor Vulkan é construído localmente a partir do SDK baixado pelo próprio
usuário; nenhum binário da AMD é distribuído (ver `docs/en/reports/FSR3-4-FG.md`).

O mesmo SDK 2.4.0 (MIT) é a fonte de `tools/gen_upscaler_blobs.py`, `tools/fg-linux-upscaler/` e
`tools/build_upscaler_provider.py`: o upscaler FSR 3.1.6 é compilado localmente a partir do HLSL do SDK, com
SPIR-V gerado no build pelo DXC. Nenhum binário, SPIR-V ou modelo da AMD é distribuído (ver
`docs/en/reports/FSR3-UPSCALER.md`).

## Porta nativa FSR 4.1.2 — 20/11/2026

`tools/fsr4-linux/` é a porta nativa Linux FSR 4.1.2 do próprio projeto, GPL-3.0-only, derivada do
[fsr4-vk](https://github.com/Astyyyyy/fsr4-vk) na revisão `b0125ea9798633750f83ebabbc00279bcb49d8dd`, com a
base vendorizada em `tools/fsr4-linux/third_party/fsr4-vk/`. O texto integral da GPL-3.0 está em
`tools/fsr4-linux/LICENSE-GPL-3.0.txt` e os avisos de terceiros (AMD FidelityFX SDK, Vulkan, SPIR-V, zstd,
dxil-spirv, glslang) em `third_party/fsr4-vk/LICENSES/` e `THIRD_PARTY_NOTICES.md`. A licença do projeto é
GPL-3.0, então a incorporação é compatível; a licença do código não se estende aos recursos gráficos do jogo.

`tools/build_fsr4_provider.py` compila a biblioteca e extrai localmente, da DLL assinada que acompanha o SDK
2.4.0 baixado pelo próprio usuário, os módulos SPIR-V e os bancos de modelos do FSR 4.1.2. A DLL, os assets
gerados e o modelo ML não são commitados, empacotados nem redistribuídos; o cabeçalho e a oferta de fonte
ficam ao lado da biblioteca instalada (`LICENSE-GPL-3.0.txt`, `LICENSE-AMD-FidelityFX-SDK*.md`,
`SOURCE-OFFER.md`). O provedor é um componente opcional carregado por `MK8_FSR_LIB`; ver
`docs/en/reports/FSR4-UPSCALER.md`.

## DLSS / XeSS — pesquisa e downloader, 20/11/2026

Consultados, sem incorporar código, binário, shader ou modelo ao repositório ou aos pacotes:

- [NVIDIA/DLSS, tag `v310.9.16`](https://github.com/NVIDIA/DLSS/tree/v310.9.16): cabeçalhos NGX (`nvsdk_ngx*.h`) e bibliotecas Linux x86-64 `libnvidia-ngx-dlss.so`, `-dlssd.so`, `-dlssg.so`, sob a [NVIDIA RTX SDKs License](https://github.com/NVIDIA/DLSS/blob/v310.9.16/LICENSE.txt) (26.620 bytes). A licença permite distribuir o SDK em formato de objeto dentro de uma aplicação com funcionalidade adicional, mas não como produto isolado nem de forma que o sujeite a licença open source; este projeto mantém a regra mais restrita de não empacotar nada da NVIDIA.
- [NVIDIA-RTX/Streamline, tag `v2.14.16`](https://github.com/NVIDIA-RTX/Streamline/releases/tag/v2.14.16): pacote Windows x64; o arcabouço é MIT (1.591 bytes) e as DLLs DLSS/NGX que ele acompanha estão sob a mesma licença RTX SDKs (`bin/x64/nvngx_dlss.license.txt`). O `sl.dlss_nr` (DLSS 5 Neural Rendering) é declarado nos cabeçalhos, mas não é distribuído no pacote público.
- [intel/xess, tag `v3.0.2`](https://github.com/intel/xess/releases/tag/v3.0.2): XeSS SDK 3.0.2 (Windows x64), sob a [Intel Simplified Software License (October 2022)](https://github.com/intel/xess/blob/v3.0.2/LICENSE.txt) (4.194 bytes), que permite usar e redistribuir o software binário sem modificação, com o aviso, e proíbe engenharia reversa/descompilação.
- [NVIDIA — DLSS / Smooth Motion / Reflex no driver Linux](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/610/gaming.html): confirma DLSS SR/FG/RR em Linux nativo e via Proton, `PROTON_ENABLE_NGX_UPDATER=1`, DXVK-NVAPI e Reflex por `VK_NV_low_latency2`.
- [NVIDIA — DLSS 4.5](https://developer.nvidia.com/blog/nvidia-dlss-4-5-delivers-super-resolution-upgrades-and-new-dynamic-multi-frame-generation/) e [DLSS 5](https://www.nvidia.com/en-us/geforce/news/dlss-5-3d-guided-neural-rendering/): modelo transformer de segunda geração para SR (todas as RTX), MFG 6x/Dynamic nas RTX 50, DLSS 5 Neural Rendering nas RTX 50 com driver 616.64.
- [intel/xess issue #37](https://github.com/intel/xess/issues/37): pedido de suporte Linux ainda aberto; não há `libxess.so` no SDK 3.0.2.

O downloader `tools/fetch_vendor_sdk.py` fixa URL, tamanho e SHA-256, exige aceite da licença e grava em `$XDG_DATA_HOME/mk8online/<fornecedor>/`; os arquivos não entram no repositório nem nos pacotes. Hashes e matriz de compatibilidade em [DLSS-XESS-NEURAL.md](../en/reports/DLSS-XESS-NEURAL.md).

## Pré-aquecimento de pipelines — referência externa, 19/11/2026

O projeto [dougchansan/mk8-recomp](https://github.com/dougchansan/mk8-recomp) documenta, em [native-pipeline-catalogs.md](https://github.com/dougchansan/mk8-recomp/blob/main/docs/native-pipeline-catalogs.md) (R248/R299), um catálogo de receitas de pipeline que reduz picos de entrada de pista de 3,0–3,4 s para 319–417 ms; em [native-counter-retirement-performance.md](https://github.com/dougchansan/mk8-recomp/blob/main/docs/native-counter-retirement-performance.md) (R324), a coleta de consultas concluídas; e em [native-command-recording-performance.md](https://github.com/dougchansan/mk8-recomp/blob/main/docs/native-command-recording-performance.md) (R330), a redução de bloqueios na gravação de comandos. Foram consultados como referência de abordagem e de medição, não como fonte de código. O repositório não tinha arquivo `LICENSE` na consulta (a API do GitHub informa `license: null`), embora o README declare GPL-3.0-or-later; por isso nenhum código foi copiado. A implementação própria em `toolchain/pipeline_warm.py` grava as chaves e os bytes de shader localmente, em `cache/pipeline_recipes2.bin`, e não usa catálogos, receitas, caches, capturas ou dados de título daquele projeto. Os números deles são de outra máquina, outro runtime e outro título de entrada e não qualificam esta build; as medições desta adaptação estão em [registro técnico](log/README.md).

## Build e distribuição Linux

O runtime usa a camada Linux da revisão fixada de SMM2Recomp. O bootstrap reutiliza os avisos do SDL 3.4.18, dos headers Vulkan 1.4.363 e do Vulkan Memory Allocator 3.4.0. O loader Vulkan e os drivers são do sistema. [SDL 3.4.18](https://github.com/libsdl-org/SDL/releases/tag/release-3.4.18) · [Vulkan-Headers 1.4.363](https://github.com/KhronosGroup/Vulkan-Headers/releases/tag/v1.4.363) · [Vulkan Memory Allocator 3.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator/releases/tag/v3.4.0)

O pacote usa appimagetool 1.9.1 na preparação e inclui o runtime Type 2 de 20251108 com licença MIT. Os avisos do runtime .NET acompanham o extrator LibHac. [appimagetool 1.9.1](https://github.com/AppImage/appimagetool/releases/tag/1.9.1) · [Type 2 runtime](https://github.com/AppImage/type2-runtime/releases/tag/20251108)

## Controles Steam no Windows

A integração usa a interface GameInput v0 fornecida pelo Windows e a API pública de controles virtuais da SDL 3. As assinaturas COM e os formatos de leitura e vibração foram conferidos com o Windows SDK 10.0.26100.0. [Windows SDK — GameInput.h](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/GameInput.h) · [SDL — controles virtuais](https://wiki.libsdl.org/SDL3/SDL_AttachVirtualJoystick)

## Direção por movimento — 18/11/2026

As unidades e os eixos de entrada seguem a [documentação de sensores da SDL](https://wiki.libsdl.org/SDL3/SDL_SensorType). O relógio de amostragem vem do [evento de sensor do controle](https://wiki.libsdl.org/SDL3/SDL_GamepadSensorEvent). Conferimos a conversão para voltas por segundo e a convenção de gravidade no [histórico do backend SDL do yuzu](https://ni.4a.si/anonymous/yuzu/commit/?id=6c78c2ae38cbcdf80f2dcab40513110a072c6c18). A estrutura de saída e a ordem das colunas da matriz foram conferidas no [exemplo sixaxis do switchbrew](https://github.com/switchbrew/switch-examples/blob/master/hid/sixaxis/source/main.c). A integração e os testes são próprios.

## Vibração HD do Nintendo Switch

A SDL 3.4.18 fornece cada Joy-Con separadamente, na horizontal. A tela de atribuição do jogo controla quais metades formam um par. A identificação do par e o formato do relatório Bluetooth de vibração foram conferidos nos drivers HIDAPI da mesma versão. [Combinação dos Joy-Con na SDL](https://wiki.libsdl.org/SDL3/SDL_HINT_JOYSTICK_HIDAPI_COMBINE_JOY_CONS) · [Driver de pareamento](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapijoystick.c) · [Driver do Switch](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapi_switch.c)

A identificação de dispositivos HIDAPI, o formato dos relatórios e o intervalo de envio foram conferidos no [driver Switch da SDL 3.4.18](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/joystick/hidapi/SDL_hidapi_switch.c). A codificação própria de frequências e amplitudes usa como referência as [medições de dekuNukem e colaboradores](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/252b51b1d88d708565b100a1bf48927df64f7793/rumble_data_table.md). A validação física depende do controle.

## Vibração dos controles — 18/11/2026

O formato dos identificadores e dos comandos HID foi conferido nas declarações e na implementação da libnx. A conversão das amplitudes para os dois motores usa a API de gamepad da SDL3 já distribuída com o runtime. A implementação local foi testada com dispositivos virtuais. [libnx — tipos HID](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/hid.h) · [libnx — chamadas HID](https://github.com/switchbrew/libnx/blob/master/nx/source/services/hid.c) · [SDL_RumbleGamepad](https://wiki.libsdl.org/SDL3/SDL_RumbleGamepad)

## Transição do instalador e consultas de tamanho de textura — 18/11/2026

A transição do instalador para o launcher foi adaptada da [PR #56 de DieMitchell](https://github.com/Vnnc1/MK8-online/pull/56). O ajuste para consultas de tamanho de textura no tradutor Maxwell vem da [PR #62 de lorenzo-zurini](https://github.com/Vnnc1/MK8-online/pull/62). A [lista de GPUs da NVIDIA](https://download.nvidia.com/XFree86/Linux-x86_64/418.56/README/supportedchips.html) foi consultada para limitar a ativação ao dispositivo `10de:1b81`. As duas adaptações usam dependências já presentes no projeto.

## Bias de profundidade Vulkan — 18/11/2026

Consultada a [especificação Khronos de depth bias](https://docs.vulkan.org/spec/latest/chapters/primsrast.html#primsrast-depthbias): o termo slope depende do maior gradiente de profundidade em coordenadas do framebuffer; o termo constante é separado. A compensação própria considera a escala uniforme real do alvo e preserva os demais termos. O replay privado também segue as [regras de store do render pass](https://docs.vulkan.org/spec/latest/chapters/renderpass.html#renderpass-store-operations) para sincronizar a imagem de profundidade. Nenhum código dessas páginas foi copiado; dados comerciais permanecem privados e resultados externos não qualificam esta build.

## Estudo de ultrawide nativo — 17/11/2026

Ensaios privados de janela: consultadas as referências Microsoft de [SetWindowPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowpos), [WM_WINDOWPOSCHANGING](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-windowposchanging), [ShowWindowAsync](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-showwindowasync) e [contexto DPI da thread](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setthreaddpiawarenesscontext), além do [tratamento de eventos Windows da SDL 3.4.18](https://github.com/libsdl-org/SDL/blob/release-3.4.18/src/video/windows/SDL_windowsevents.c). O helper privado restringe ações à janela do processo de teste e confere o tamanho real. Evitar o limite de tracking do desktop de automação não qualifica resize interativo nem monitor ultrawide físico. Nenhum trecho externo foi incorporado.

Proporção variável: consultadas as referências oficiais SDL3 de [SDL_GetWindowSizeInPixels](https://wiki.libsdl.org/SDL3/SDL_GetWindowSizeInPixels) e [SDL_GetWindowFlags](https://wiki.libsdl.org/SDL3/SDL_GetWindowFlags) para obter o drawable real e identificar minimização na thread de UI. A implementação própria reutiliza a SDL já distribuída; nenhum código externo ou nova dependência foi incorporado.

Controles dos ensaios: consultados o [guia oficial Nintendo de técnicas/visão traseira](https://www.nintendo.com/jp/ichikara/aabpa/02_en.html) e a [referência oficial de comandos](https://support-jp.nintendo.com/app/answers/detail/a_id/34439) para confirmar X e L. As referências orientam o script de entrada; não demonstram a identidade da câmera nem qualificam esta build. Nenhum conteúdo ou código dos guias foi incorporado.

Validação de memória do protótipo Windows: consultadas as referências oficiais Microsoft de [QueryWorkingSetEx](https://learn.microsoft.com/en-us/windows/win32/api/psapi/nf-psapi-queryworkingsetex) e [PSAPI_WORKING_SET_EX_BLOCK](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-psapi_working_set_ex_block). Os campos de proteção só são usados quando `Valid` está ligado; informações indisponíveis seguem pela validação existente com `VirtualQuery`. Implementação própria com APIs do sistema, sem copiar código externo nem acrescentar dependência distribuída.

Consultado [MK8D-AAR, de Fayaz Shaikh](https://github.com/fayaz12g/mk8d-aar/tree/22efc04ae276c256a2241cf9eda61e8260a323b2), revisão `22efc04ae276c256a2241cf9eda61e8260a323b2`, somente como referência de escopo. O gerador `patch.py` lista versões 3.0.1, 3.0.3, 3.0.4 e 3.0.5; `script.py` trata layouts HUD/menu separadamente. Isso não comprova compatibilidade com MK8 4.0.1 nem com esta recompilação. Nenhum patch, endereço, código ou recurso externo foi incorporado. O metadado consultado não declara licença; eventual reutilização exigiria esclarecer a licença e validar a versão. A investigação local permanece independente, usando entradas privadas verificadas e as adaptações próprias existentes.

## Saves e consultas Mii — 17/11/2026

Layout de `FsSaveDataAttribute`, tipos e payload dos comandos 51/53 conferidos no [header libnx](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/services/fs.h) e nos [wrappers FSP](https://github.com/switchbrew/libnx/blob/master/nx/source/services/fs.c). O relato do [NX Native sobre CommonSave/UserSave](https://nx-native.com/games/mario-kart-8-deluxe#files-and-saves) direcionou a investigação anterior da branch de saves; o offset e os efeitos foram conferidos localmente.

Contratos de `UpdateLatest`/`GetIndex` e resultados Mii consultados no [IDatabaseService](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/StaticService/IDatabaseService.cs), [DatabaseImpl](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/DatabaseImpl.cs) e [ResultCode](https://git.ryujinx.app/ryubing/ryujinx/src/branch/master/src/Ryujinx.HLE/HOS/Services/Mii/ResultCode.cs) de Ryujinx/Ryubing, e na [lista Switchbrew](https://switchbrew.org/wiki/Shared_Database_services#IDatabaseService). Implementação C própria para a entrada local já existente; nenhum código C# ou dependência adicional incorporado. Avisos existentes preservados; resultados externos não qualificam esta build.

## Nextendo Social — 16/11/2026

O launcher resolve `nex.nextendo.network` para os serviços gerais e `nat.nextendo.network` para o MK8 e NAT conforme o [guia de integração](https://wiki.nextendo.network/integration). O runtime inclui o [certificado público Nextendo Network CA](https://wiki.nextendo.network/media/certs/nextendo-network-ca.pem), SHA-256 do DER `a654c0eff8aa20a72280ea0ef2b5c2a17392922dd78ffbb113862e1ad2c66d49`. O certificado apresentado para o host de corrida do MK8 é autoassinado. Para esse nome específico, o launcher solicita confiança local na chave observada nos testes. Uma mudança de chave exige nova verificação.

Listagem de salas: contrato de `/api/status/live` e tratamento de `games[].titles`, `lobbies`, `players` e `roomsAvailable` conferidos no [cliente público de status do Nextendo](https://nextendo.network/assets/js/pages.js). Implementação própria, sem copiar o cliente. `0100152000022000` filtra exclusivamente MK8 Deluxe; posição de sala na lista nunca é tratada como identificador NEX. Pesquisa de ingresso: [Matchmake Extension](https://github.com/Kinnay/NintendoClients/wiki/Matchmake-Extension-Protocol) e [extensões MK8D](https://github.com/kinnay/NintendoClients/wiki/Matchmake-Extension-Protocol-%28MK8D%29), referências de protocolo, sem incorporar biblioteca/código. Métodos documentados não constituem validação contra o servidor atual Nextendo ou contra esta build.

Contrato consultado na [documentação oficial de desenvolvedores](https://wiki.nextendo.network/developers) e no [guia de integração](https://wiki.nextendo.network/integration): escopo OAuth `friends`, leitura de `/api/friends?images=0`, presença retornada por amigo e consulta `/api/my-lobby` com `game.matchmaking`. Implementação própria em `runtime/mk8/net/social.inc`, sem copiar código do serviço. Tokens permanecem em memória. A referência documenta leitura da sala atual; não documenta operação HTTP para entrar em uma sala. Não se infere que consulta HTTP substitua o matchmaking NEX do MK8.
## Revisão de compatibilidade — 16/11/2026

Relatos, comentários e anexos das [Issues abertas do projeto](https://github.com/Vnnc1/MK8-online/issues) foram consultados para a triagem registrada em STATUS; anexos permanecem privados. Códigos de falha de alocação conferidos na [referência oficial Khronos de VkResult](https://docs.vulkan.org/refpages/latest/refpages/source/VkResult.html). Nenhum código ou recurso externo incorporado; reprodução de reconexão usa as APIs e o backend de teste do próprio projeto.

## Investigação de geração de quadros — 16/11/2026

Analisada a interpolação já existente em `runtime/nvn/framegen*` e no backend Vulkan do upstream fixado, com seus avisos de licença preservados. Não foi incorporado FSR Frame Generation. Consultadas a [documentação SDL3 de modos de vídeo](https://wiki.libsdl.org/SDL3/SDL_DisplayMode) e as [orientações AMD sobre taxa de entrada e latência da interpolação](https://gpuopen.com/fidelityfx-super-resolution-3/); os resultados de outros projetos não qualificam esta implementação.

Medição externa com [PresentMon Console 2.6.0](https://github.com/GameTechDev/PresentMon/releases/tag/v2.6.0), Intel, licença [MIT](https://github.com/GameTechDev/PresentMon/blob/v2.6.0/LICENSE.txt). Executável oficial verificado pelo SHA-256 publicado `b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af`, usado apenas como ferramenta local, com licença preservada; não incluído no launcher. CSVs privados analisados conforme a [documentação das métricas](https://github.com/GameTechDev/PresentMon/blob/v2.6.0/README-ConsoleApplication.md), com as limitações da instrumentação Vulkan. Taxa de apresentação não é taxa da simulação nem medição de latência física do controle.

## Relatos via GitHub Issues — 16/11/2026

Consultados os guias oficiais de [criação de Issues por parâmetros de URL](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-an-issue) e [anexos](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/attaching-files), para título/descrição preenchidos, anexação manual de ZIP e limite de 25 MB. Interface e integração próprias; nenhum código, imagem, token ou SDK externo foi incorporado.

## Guia local e OfflineWeb — 13/11/2026

Consultados [web.h do libnx](https://github.com/switchbrew/libnx/blob/master/nx/include/switch/applets/web.h), para TLVs do shim Offline e layout de WebCommonReturnValue, e os guias oficiais Nintendo [fundamentos](https://www.nintendo.com/jp/ichikara/aabpa/index_en.html) e [técnicas](https://www.nintendo.com/jp/ichikara/aabpa/02_en.html), para conferir os controles/ações. A redação do guia local, UI, adapter e viewer são próprios; não incorporam HTML, imagens ou código de implementação dessas páginas. Licenças existentes de WebView/Tauri/SDL e dependências permanecem preservadas.

## Comparação semântica de texturas — 15/11/2026

A adaptação de `nvnTextureCompare` usa a comparação de propriedades, swizzle e armazenamento de [SavageWindRecomp, `runtime/nvn/objects.c`](https://github.com/Revivedx/SavageWindRecomp/blob/740b18025fe11ba03c117dbb56668db304b5043e/runtime/nvn/objects.c), commit `740b18025fe11ba03c117dbb56668db304b5043e`. Créditos: Revivedx e colaboradores de Savage Wind Recomp; Peiikai, pela base LAS Recomp. O [aviso MIT integral](../licenses/SavageWindRecomp-MIT.txt) foi preservado, incluindo seus limites para propriedades Nintendo e componentes de terceiros. A adaptação fica na preparação própria do runtime; nenhum endereço, teste ou recurso de BOTW foi copiado.

A motivação local vem do probe privado MK8 `1267wfvj`: 18 pares de cubemaps de ambiente com descrições registradas iguais retornaram 0 e houve duplicação do slot 8036→8054; a primeira comparação entre textura 2D e cubemap era corretamente desigual. Essa evidência identifica o falso negativo; a validação local e seus limites são registrados em [registro técnico](log/README.md). Resultados de SavageWindRecomp em BOTW não qualificam MK8-online nem demonstram que os clarões deste jogo estejam resolvidos.

## Consulta de mip TMML.B — 15/11/2026

Consultados [decodificadores](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/src/Ryujinx.Graphics.Shader/Decoders/InstDecoders.cs) e [semântica de texturas](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/src/Ryujinx.Graphics.Shader/Instructions/InstEmitTexture.cs) do Ryubing, revisão `7231e00ea0302dd61b617b4edc29672b3dbcda30`, [MIT](https://github.com/Leuconoe/Ryubing/blob/7231e00ea0302dd61b617b4edc29672b3dbcda30/LICENSE.txt): campos de TMML.B, NODEP, condição EXIT e origem do handle. Nenhum código C# foi copiado; a implementação própria prova a origem estática e reutiliza o emissor SMM2Recomp já atribuído. Os resultados de outro renderer não qualificam esta build, e shaders comerciais usados na comparação continuam privados.

## Importação de fontes do console — 13/11/2026

Consultados README, releases e [source/main.c do SharedFontDumper](https://github.com/simontime/SharedFontDumper/blob/master/source/main.c), de simontime: nomes `FontStandard.ttf`, `FontNintendoExtended.ttf` e fontes regionais, extração com A e saída com +. Não houve cópia de código nem distribuição da ferramenta/fontes. A decodificação BFTTF segue o formato já implementado no loader upstream fixado. Importador e seletor são próprios; fontes/dumps permanecem privados, validação estrutural não autentica origem Nintendo. Compatibilidade da ferramenta com firmware atual e renderização de fontes autênticas aguardam evidência do usuário.

## Integração Steam e transporte — contribuição de 16/11/2026

Referências primárias Valve: [interface C e versionamento](https://partner.steamgames.com/doc/sdk/api#flat_interface_for_binding_to_other_languages), [ISteamNetworking — EP2PSend](https://partner.steamgames.com/doc/api/ISteamNetworking#EP2PSend), [ISteamFriends](https://partner.steamgames.com/doc/api/ISteamFriends) e [InviteUserToLobby](https://partner.steamgames.com/doc/api/ISteamMatchmaking#InviteUserToLobby). O limite de envio não confiável é 1200 bytes; mensagens maiores usam fragmentação confiável. A lista conserva amigos Immediate, incluindo offline; não tenta distinguir nem revelar quem escolheu ficar invisível. O carregador resolve acessores C versionados da biblioteca local e rejeita interfaces ausentes. Nenhuma DLL, SDK ou implementação proprietária Valve foi adicionada à contribuição; testes usam backends e arquivos autorais. O teste Steam real é optativo e não qualifica uma corrida entre máquinas.

## Controles nativos e Steam — 13/11/2026

A separação dos filtros de controles entre launcher e runtime foi verificada com SDL3 e GameSir pelo receptor USB. Referências primárias: [suporte a gamepads da SDL3](https://wiki.libsdl.org/SDL3/CategoryGamepad), [filtro de dispositivos ignorados](https://wiki.libsdl.org/SDL3/SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES) e [filtro de dispositivos permitidos](https://wiki.libsdl.org/SDL3/SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT). A Steam permanece responsável pelas salas no launcher; o processo do jogo usa entrada SDL nativa e não herda esses dois filtros. Nenhum código SDL adicional foi copiado.

## Preparação nativa do Python — 13/11/2026

`apps/launcher/src/python_setup.rs` substitui a chamada PowerShell da etapa Ferramentas. Mantém o CPython 3.12.10 x64 oficial do NuGet e seu SHA-256 já documentados abaixo (14.515.433 bytes); extrai o pacote completo, incluindo licenças, com o tar do Windows após verificar o hash. Cria o venv e instala somente wheels com hashes fixados, pelo próprio Python. Não adiciona biblioteca externa nem altera configurações do antivírus. A enumeração de processos usa as [APIs Tool Help do Windows](https://learn.microsoft.com/en-us/windows/win32/toolhelp/tool-help-functions) para recusar reparo de ambientes em uso. Os scripts PowerShell de desenvolvimento permanecem separados; o launcher não os chama nessa etapa.

## Download da biblioteca Mii — 13/11/2026

O criador baixa diretamente a [cópia arquivada do CDN Miitomo](https://web.archive.org/web/20180502054513id_/http://download-cdn.miitomo.com/native/20180125111639/android/v2/asset_model_character_mii_AFLResHigh_2_3_dat.zip), indicada pelo [FFL-Testing](https://github.com/ariankordi/FFL-Testing#running). A interface identifica o Internet Archive; não é o servidor original ativo. ZIP: 4.393.464 bytes, SHA-256 `42c106511e8d520583dd4f43360386aa77a5080e4ca8574e7e3d2288e2786d43`. Após conferir o ZIP, extrai somente `asset/model/character/mii/AFLResHigh_2_3.dat` e confere novamente tamanho e hash da biblioteca documentados abaixo. HTTPS via curl e extração via tar do Windows; nenhuma dependência nova nem execução de código baixado. O arquivo permanece em `mii-library/` na pasta privada de dados, fora do repositório e instalador. Disponibilidade no arquivo não altera a licença dos recursos. O download pode falhar; seleção local continua disponível.

## Automação da conversão no launcher — fase 5, 10/11/2026

O módulo Rust `crates/installer/src/mii_native.rs` e sua integração ao servidor são adaptações próprias; reutilizam o conversor Python/C# e a supervisão de processos existentes. Não foi adicionada dependência externa. A interface de composição mantém seu aviso AGPL-3.0-or-later e os avisos FFL.js/Three.js abaixo. Python/Pillow, BfresLibrary e DLLs continuam locais, com suas licenças preservadas; nenhum desses binários, AFL, corpo original ou modelo derivado foi incorporado ao instalador nesta fase. Os manifestos privados registram os hashes utilizados e `STATUS.md` documenta a evidência desta build.

## Conversão das cabeças do launcher — fase 4, 10/11/2026

`toolchain/mii_native_head.py` é um adaptador próprio dos GLBs exportados pelo módulo FFL.js já atribuído abaixo. Usa os metadados das peças e transformações dos nós do arquivo; não incorpora tabelas de recursos ou código do extrator sem licença. Decodificação/redimensionamento PNG usa o Pillow privado já registrado. O construtor `mii_head_builder.cs` continua usando BfresLibrary 1.6.0 e DLLs Syroot do pacote privado com seus avisos preservados.

GLBs, CharInfo, PNGs/RGBA derivados, BFRES, sobreposições Yaz0 e capturas dos dois perfis de teste permanecem em `local/`. O BFRES original é validado pelo mesmo hash registrado anteriormente. Nenhum recurso do jogo/AFL ou binário da ferramenta foi adicionado às fontes públicas. O manifesto da conversão registra hashes do GLB, BFRES original, construtor e sobreposição; evidências/limitações ficam em `STATUS.md`.

## Composição integrada ao launcher — fase 3, 10/11/2026

A mesma revisão FFL.js `4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec` da fase 2 agora está em `apps/launcher/web/vendor/ffl`: bindings, WASM distribuído pelo autor, GeometryConverter, FFLShaderMaterial, LICENSE AGPL-3.0 e README com instruções de compilação/origem do FFL. Créditos: Arian Kordi e decompilação FFL de aboood40091. Hashes de todos os arquivos e URL da fonte estão no manifesto local. Arquivos copiados sem alteração; ao servir os módulos, o launcher resolve o import `three` para a versão local. Fontes correspondentes: [FFL.js nesta revisão](https://github.com/ariankordi/FFL.js/tree/4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec); instruções e dependências do WASM no README preservado. O modal oferece link para fonte e licença.

O adaptador novo `apps/launcher/web/mii-composer.js` usa SPDX `AGPL-3.0-or-later`; não tratar o módulo combinado com FFL.js como dependência MIT. O aviso e a licença AGPL são incorporados ao launcher e servidos localmente. A licença declarada dos demais componentes permanece a existente. O GLTFExporter r183 original também foi incorporado a `web/vendor/three`, sob o aviso MIT já preservado; origem/hash adicionados ao manifesto Three.js. A conversão linear→sRGB, os controles e o vínculo GLB/CharInfo estão no adaptador próprio.

Nenhum AFL, GLB pessoal, peça/textura extraída ou dado de jogo foi copiado para fontes públicas. `mii-composer.json` referencia o arquivo privado; SHA-256 e tamanho limitam a revisão suportada. A licença das bibliotecas de código não concede licença dos recursos gráficos.

## Composição Mii — fase 2, 10/11/2026

[FFL.js](https://github.com/ariankordi/FFL.js/tree/4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec), revisão `4b62d7e6bb7b5ba3932b5236a2c05a2ef1b02fec`, AGPL-3.0, Arian Kordi, sobre a decompilação FFL de aboood40091. Checkout íntegro preservado em `local/mii-library-research/FFL.js`; o teste copia somente bindings, WASM, shader, conversor de geometria e LICENSE para a pasta temporária. Nenhuma fonte externa foi editada ou adicionada ao instalador. A adaptação própria chama CharModel com CharInfo de 88 bytes e usa a FFL para selecionar/posicionar peças e compor máscaras; não copia as tabelas de peças do extrator sem licença explícita.

[Three.js GLTFExporter r183](https://github.com/mrdoob/three.js/blob/r183/examples/jsm/exporters/GLTFExporter.js), MIT; arquivo original privado, SHA-256 `0dd325edc550303a2955012f7aa07988e6da8e7b86d4743454c87105cafe058b`. Usa o Three.js r183 e GLTFLoader já presentes no projeto, cujos avisos MIT são preservados junto à cópia temporária. As adaptações de geração/exportação estão em `toolchain/mii_assembly.html`. Recursos AFL e modelos derivados continuam privados; a licença do código FFL.js não foi tratada como licença dos recursos gráficos.

## Biblioteca Mii — investigação e extração local, 10/11/2026

- [jaames/mii-assets](https://github.com/jaames/mii-assets/tree/c2811a81cad8be5330d8153ef3fc5b51e651e9e2), revisão `c2811a81cad8be5330d8153ef3fc5b51e651e9e2`, arquivado. Créditos declarados: Jaames, Cholip e Kinnay. Extrai GLB/PNG de AFL/FFL; não foi encontrada licença explícita no checkout consultado. Fontes preservadas somente em `local/mii-library-research/mii-assets`, sem cópia para fontes públicas/pacote. O adaptador próprio verifica os hashes antes de executar esse checkout externo.
- Recurso obtido do [arquivo público do CDN Miitomo](https://web.archive.org/web/20180502054513id_/http://download-cdn.miitomo.com/native/20180125111639/android/v2/asset_model_character_mii_AFLResHigh_2_3_dat.zip), link documentado pelos projetos de pesquisa. `AFLResHigh_2_3.dat`, 4.579.008 bytes, SHA-256 `4a4be71d75162c20b48720ef89cd3d4e6cd4e8e21bcbc2aed63ee08d96de7722`. Recurso e derivados permanecem privados; disponibilidade do download não foi tratada como licença para distribuir as peças no launcher.
- [FFL.js](https://github.com/ariankordi/FFL.js), AGPL-3.0: candidato para composição/renderização a partir dos dados Mii; o README confirma dependência de AFL/FFL separado. Não incorporado nesta fase.
- [Resource Shape Viewer](https://ariankordi.net/uploads/2026-q2-update/2026-05-23-mii-fusion-shape-viewer): demonstração Fusion com exportação individual, suporte a diferentes recursos e sem tratamento completo de texturas; a página informa que ainda não é uma biblioteca pública e pede que seu código não seja extraído. Consultada como referência de disponibilidade, sem copiar código.
- [Mii Creator público](https://github.com/datkat21/mii-creator): identificado pelo autor como versão muito antiga. A consulta pública ao site atual redirecionou para login. Não se presumiu que a API ou o formato interno atual corresponda ao repositório antigo.

NumPy 2.5.4 e Pillow 13.0.0 foram instalados por wheels somente em `local/mii-library-research/python-libs`; seus metadados e licenças permanecem junto às dependências. Nenhum pacote ou recurso dessa pesquisa foi adicionado ao instalador.

Referência de diagnóstico de hardware (08/11/2026): [Intel — driver gráfico para processadores de 7ª a 10ª geração](https://www.intel.com/content/www/us/en/download/776137/intel-7th-10th-gen-processor-graphics-windows.html), pacote que inclui o i3-10110U e Windows 10. Consultado para o bloqueio Vulkan 1.2.131 descrito no registro técnico; o driver não é distribuído pelo projeto, e sua compatibilidade com o runtime nessa máquina ainda precisa ser testada.

O código próprio usa GPL-3.0-or-later (`../../LICENSE`). Os snapshots e bibliotecas mantêm suas licenças originais. Nomes em caminhos, símbolos e identificadores serializados são contratos de integração, não alegações de equivalência entre projetos.

Licenciamento conferido em 08/11/2026: o `LICENSE` do snapshot SMM2Recomp contém GPLv3; o de LASRecomp contém MIT. A origem MIT de partes do runtime não relicencia as alterações GPL incorporadas posteriormente. Uma eventual oferta MIT de código próprio independente exige separar sua proveniência; mudar apenas o `LICENSE` principal não transforma o conjunto em MIT. A licença atual foi preservada. Referência: [GNU — titularidade e licenciamento alternativo](https://www.gnu.org/licenses/gpl-faq.en.html#HeardOtherLicense).

| Origem efetivamente utilizada | Revisão / uso | Licença preservada |
| --- | --- | --- |
| [SMM2Recomp](https://github.com/smm2recomp/smm2recomp) | `9dd1858fe8f4688ae5daa390c5e18d027300ada6`; snapshot do tradutor/runtime, verificado por `upstream/manifests/smm2recomp.json` | `upstream/smm2recomp/LICENSE`, `upstream/smm2recomp/recomp/UPSTREAM.md` |
| [LASRecomp](https://github.com/peiikai/LASRecomp) | `a6b4f03844ecfb4012f18deff96da8b410aeafcd`; origem da infraestrutura derivada | `upstream/LASRecomp/LICENSE` e avisos dos snapshots |
| [Power Moon Recomp](https://gitlab.com/zzzarathustra-dev/power-moon-recomp) | `cdbe05c9df0e2ff4bfbecece89ad3f0fd9806193`; adaptação de heap sempre protegido em `toolchain/experimental.py` | [MIT / créditos](../licenses/power-moon-recomp.txt) |
| [SkyRecomp](https://github.com/Apolinario-coder/SkyRecomp) | `ad649b4fd319b7f7c309857b2d14353d2e5dcd79`; TLD4S F32 adaptado em `runtime/mk8/graphics/maxwell_gather.inc` | [MIT, Apolinario-coder, 2026](../licenses/SkyRecomp-MIT.txt), [aviso LAS](../licenses/SkyRecomp-LASRecomp-MIT.txt) |
| [LibHac](https://www.nuget.org/packages/LibHac/0.18.0) | 0.18.0, pacote conferido por SHA-256; leitura e aplicação da atualização NCA | [MIT](../licenses/LibHac-MIT.txt) |

O setup leva o executável do runtime já compilado (`prebuilt/host`, gerado por `scripts/prebuild-host.py` a partir das mesmas fontes que vão no pacote, sem nenhum arquivo do jogo). Nele entram estaticamente mbedTLS, Dear ImGui e SMAA (licenças nos snapshots do upstream), além da libc++/libunwind do LLVM (Apache-2.0 com LLVM Exception) e da CRT do mingw-w64 fornecidas pelo Zig 0.17.0. O código-fonte correspondente acompanha o pacote.

O setup leva também um FFmpeg 9.0.2 mínimo (`prebuilt/ffmpeg`: avcodec, avformat, avutil e swscale, só com mov/matroska, h264/vp8/aac e o protocolo de arquivo), compilado por `scripts/build-ffmpeg.sh` a partir do pacote oficial ([ffmpeg.org](https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz), SHA-256 conferido) com o assembly do nasm 2.16.03. Licença LGPL 2.1 ou posterior (nenhum componente GPL ou não livre habilitado); `LICENSE.md` e `COPYING.LGPLv2.1` vão junto das DLLs, e cada release anexa o código-fonte e o script de build. Os headers e bibliotecas de importação continuam os do pacote MSYS2 fixado da mesma versão.

Os avisos MIT completos nesta pasta acompanham os trechos adaptados. Não retirar licenças dos snapshots ao organizar o código. Dependências Rust estão fixadas por `Cargo.lock`; compilador e dependências nativas pelos scripts/manifestos locais.

As demais avaliações históricas não são dependências de execução nem evidência de FPS ou compatibilidade deste projeto. Não copiar DLLs, endereços ou resultados de jogos diferentes. ROM, chaves, código gerado e modelos do dump permanecem privados.

Referência operacional do multiplayer: [Nintendo — How to Use the LAN Play Feature of Mario Kart 8 Deluxe](https://en-americas-support.nintendo.com/app/answers/detail/a_id/25961/p/897), consultada em 07/11/2026. Documenta o atalho L + R + clique no analógico esquerdo e o limite de 12 jogadores. Esse limite do jogo não constitui qualificação da nossa implementação.

Integração solicitada pelo mantenedor: [Nextendo Network](https://nextendo.network/), consultada em 08–09/11/2026. Há um protótipo local opt-in de OAuth/NEX no MK8-online; matchmaking e corrida não estão qualificados e não há afiliação entre os projetos. A adaptação reutiliza o cliente genérico da base upstream fixada; resultados de outros clientes não qualificam este projeto.

Revisão em 16/11/2026: [guia oficial para clientes independentes](https://wiki.nextendo.network/integration), conteúdo servido por `assets/js/pages/integration-guide.js`. Referência de protocolo para endpoints `/api/oauth/authorize`, `/api/oauth/token`, cabeçalho `X-Nextendo-Client-Id`, identidade NEX e versão MK8 4.0.1. Adaptação própria, sem copiar implementações do fork. A CA pública `media/certs/nextendo-network-ca.pem` confere com o fingerprint publicado `A654C0EFF8AA20A72280EA0EF2B5C2A17392922DD78FFBB11386E2E1AD2C66D49`, mas continua sem autenticar o certificado autoassinado do endpoint MK8 observado. O guia não lista MK8 entre os serviços dessa CA; não se inferiu confiança por nome. Nenhuma CA instalada no Windows ou embutida nesta mudança.

A [documentação de desenvolvedores](https://wiki.nextendo.network/developers) confirma PKCE, callback loopback, escopo `game.matchmaking`, `/api/nex-token` e renovação. A [cadeia de conexão](https://wiki.nextendo.network/architecture/connection-chain) explica TLS passthrough por SNI; o [catálogo de jogos](https://wiki.nextendo.network/architecture/game-catalogue) lista MK8 4.0.0, divergente da referência anterior 4.0.1. Nenhum exemplo externo ou código do fork sob PolyForm Shield foi copiado para esta adaptação.

Validação adicional em 09/11/2026: [releases atuais no Forgejo](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/releases), incluindo 1.9.6/1.9.7, confirmam MK8 4.0.1 exato, superando o catálogo 4.0.0. A [implementação TLS consultada no commit 62ad252](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/commit/62ad252c9b7379a6d83228ec46cbc65e4d30bbde/src/Ryujinx.HLE/HOS/Services/Ssl/SslService/SslManagedSocketConnection.cs) aceita certificados sem validação nesse caminho; isso não autentica o pin MK8 observado e não foi incorporado ao projeto. Nossa verificação permanece ativa.

Referência de metodologia solicitada pelo usuário: [Co-op Anything](https://github.com/cranebeaker/coop-anything), consultada em 07/11/2026, especialmente [falhas de rede](https://github.com/cranebeaker/coop-anything/blob/main/playbook/network-chaos-testing.md), [diagnóstico de dessincronização](https://github.com/cranebeaker/coop-anything/blob/main/playbook/desync-hunting.md) e [instâncias isoladas](https://github.com/cranebeaker/coop-anything/blob/main/playbook/multi-instance-testing.md). Útil para ampliar os testes da ponte LAN existente. Nenhum código, MCP ou relay Steam desse projeto foi incorporado; seus resultados em outros jogos não são evidência para MK8.

## Vulkan Loader distribuído com o runtime

O pacote MSYS2 `vulkan-loader-1~1.4.363.0-1` já é fixado no manifesto de dependências upstream com SHA-256 `065076fe13d39ab97eea4740596426d5ae741b5044e48e1c9495d04835c92dbe`. A DLL original passa a acompanhar a pasta do jogo; [licença original](../licenses/Vulkan-Loader.txt) preservada (Apache 2.0 e avisos do projeto). Referências: [SDL_Vulkan_LoadLibrary](https://wiki.libsdl.org/SDL3/SDL_Vulkan_LoadLibrary) e [LunarG — Loader Application Interface](https://vulkan.lunarg.com/doc/view/1.4.309.0/windows/LoaderApplicationInterface.html). O loader é separado do driver Vulkan da GPU; nenhuma implementação de driver foi adicionada.

## Supervisão de processos Windows

Diagnóstico de acesso a arquivos (09/11/2026): [Microsoft — System Error Codes 0–499](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--0-499-) e [1000–1299](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--1000-1299-). Referências para diferenciar violações de compartilhamento/bloqueio, acesso negado e dispositivo indisponível. O código retornado não identifica qual produto ou processo causou o bloqueio.

Supervisão de processos Windows (09/11/2026): [Microsoft — Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) e [AssignProcessToJobObject](https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject). Fundamentam a herança do job pelos descendentes e o encerramento com `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. Chamadas por `windows-sys 0.61.2`, já presente no lockfile; não se aplica terminação automática ao jogo quando apenas a janela do launcher fecha.

## Python privado para ferramentas

Diagnóstico do issue #4 (09/11/2026): [metadados oficiais de lz4 4.4.5](https://pypi.org/pypi/lz4/4.4.5/json) distinguem o SHA-256 do arquivo-fonte e do wheel CPython 3.12 Windows x64. A instalação segue a documentação do pip sobre [configuração e PIP_CONFIG_FILE](https://pip.pypa.io/en/stable/topics/configuration/) e [only-binary](https://pip.pypa.io/en/stable/cli/pip_install/#cmdoption-only-binary). Os hashes e avisos das dependências permanecem preservados.

[CPython 3.12.10 x64 no NuGet](https://www.nuget.org/packages/python/3.12.10), distribuído pelos mantenedores CPython e documentado em [Using Python on Windows](https://docs.python.org/3.12/using/windows.html#the-nuget-org-packages). O bootstrap baixa o pacote original de `api.nuget.org`, SHA-256 `0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8`. A extração integral preserva `tools/LICENSE.txt` e os avisos incluídos (Python Software Foundation License e licenças de componentes). Sem redistribuição do interpretador no repositório.
## Pesquisa e integração Mii — 10/11/2026

Exportação Mii Creator: consultado [datkat21/mii-creator](https://github.com/datkat21/mii-creator/tree/9e009a614241c1326fee0b244d8bb4e662ec8c07), revisão `9e009a614241c1326fee0b244d8bb4e662ec8c07`, em particular `src/class/3DScene.ts`, `src/util/MiiRendering.ts` e `src/external/mii-js/mii.ts`. O código público antigo carrega corpos GLB e pode obter cabeças GLB de um servidor; o caminho local alternativo é um cubo de teste. O README informa que a versão atual não é aberta. Nenhum código ou modelo desse repositório foi copiado. A exportação pessoal fornecida pelo mantenedor é da Summer 2026 Update, com `.miic` de 140 bytes, e não corresponde ao decodificador antigo de FFSD/MiiC consultado. Não se presumiu compatibilidade binária nem autorização de redistribuição de seus recursos.

Visualizador próprio de GLB: [Three.js r183 / 0.183.0](https://github.com/mrdoob/three.js/tree/r183), MIT. Core/module, GLTFLoader, OrbitControls, BufferGeometryUtils e SkeletonUtils ficam em `apps/launcher/web/vendor/three`; `manifest.json` registra URLs fixadas e hashes das fontes e cópias locais. Apenas imports foram ajustados para caminhos relativos. Licença integral em [licenses/three-MIT.txt](../licenses/three-MIT.txt) e ao lado das fontes. O visualizador usa recursos locais embutidos no GLB; não consulta renderizadores externos. Os arquivos pessoais testados permanecem fora do repositório e das fixtures públicas.

- [RussoPhone/tomodachi-ltd-recomp](https://github.com/RussoPhone/tomodachi-ltd-recomp), revisão `53764554dfcef8f374af7f2d1bc5fed029f82102`, GPL-3.0-or-later. Consultados `runtime/src/services/mii.cpp`, `runtime/src/render/nvn_renderer.cpp` e `runtime/third_party/suyu/core/hle/service/mii`: serviço de dados, limites de CharInfo e particularidades do compositor facial. O editor e os modelos pertencem ao jogo do usuário; o repositório não oferece um pacote de modelos pronto para incorporar ao MK8. O renderer inteiro não foi transplantado.
- [c22dev/mush8](https://github.com/c22dev/mush8), revisão `38beab3d88605e19910adf491dd1f9fcb9bd1bef`, GPLv3. Consultados `crates/nxhost/src/services/mii.rs`, `launcher/Miis.swift` e `launcher/Nextendo.swift`: formatos de importação e separação entre dados Mii, recursos de firmware e login OAuth/PKCE. Implementação local de importação/exportação CharInfo, sem incorporar código Swift, identidade OAuth do Mush8 ou suas implementações Metal. O projeto exige firmware do próprio usuário para os modelos. Os resultados de gameplay/online do Mush8 não qualificam esta build Windows.
- [suyu, código de Mii referenciado pelo Tomodachi](https://github.com/RussoPhone/tomodachi-ltd-recomp/tree/53764554dfcef8f374af7f2d1bc5fed029f82102/runtime/third_party/suyu/core/hle/service/mii), origem yuzu Emulator Project, GPL-2.0-or-later conforme avisos originais. Layout e limites factuais consultados em `mii_types.h` e `types/char_info.cpp`; em especial, a coordenada Y de sobrancelhas usa deslocamento de três unidades no CharInfo. `mii_data.rs` codifica esses limites; a tabela-base segue a representação já presente no upstream SMM2Recomp fixado. Nenhuma biblioteca suyu adicional foi vinculada.
- [ariankordi/FFL.js](https://github.com/ariankordi/FFL.js) e [FFL-Testing](https://github.com/ariankordi/FFL-Testing): alternativas de renderização de cabeças, dependentes dos recursos FFL/AFL e de adaptação de materiais. Consultadas como alternativas; não adicionadas como dependência e nenhum recurso AFL foi baixado. Uma cabeça GLB/Three.js não substitui automaticamente os objetos NVN, retratos e animações do MK8.
- [NX Native — serviços e SDK](https://nx-native.com/docs/reference/services): referência dos nomes `ShapeMid.dat`, `ShapeHigh.dat` e `NXTexture{Low,Mid}{Linear,SRGB}.dat`, título MiiModel `0100000000000802`, e do envelope de recursos. A documentação descreve também um substituto com geometria degenerada; esse substituto não foi adotado. A verificação local de presença/envelope/hash não equivale à validação do SDK nem da renderização.
- [Nextendo — documentação para desenvolvedores](https://wiki.nextendo.network/developers) e cliente Mush8 acima: OAuth com PKCE, tokens de identidade/NEX e serviços de conta/rede são etapas separadas. Não há prova de que fornecer um modelo 3D seja, sozinho, critério suficiente de aceitação online. Nenhuma integração de autenticação foi publicada e nenhum endpoint recebeu dados do usuário nesta pesquisa.

Os repositórios de pesquisa permanecem em `local/`, fora das fontes distribuídas. A prévia do launcher usa a geometria procedural original de `crates/installer/src/avatar.rs`. Recursos Nintendo, firmware, Miis pessoais e credenciais não foram incorporados ao repositório.

Revisão após a consolidação em fix-chore (10/11/2026): o [README do Mush8](https://github.com/c22dev/mush8#game-files) exige firmware extraído do próprio Switch para fontes e Miis. O [FFL.js](https://github.com/ariankordi/FFL.js#usage), sob AGPL-3.0, oferece cabeças, expressões e leitura de CharInfo via FFL/WASM/Three.js, mas exige recursos FFL/AFL separados. O [FFL-Testing](https://github.com/ariankordi/FFL-Testing#running) documenta extração de Wii U/Miitomo e uma cópia arquivada do antigo CDN Miitomo. Esse AFL não é o arquivo Shape/NXTexture do SDK Switch. Usá-lo aqui exigiria um renderer alternativo e adaptação ao motor, além da revisão das licenças; nenhum recurso foi baixado ou incorporado nesta verificação. A alternativa pode ajudar a prévia, mas não comprova integração no MK8 nem funcionamento online.


Verificação local de carregamento (09/11/2026): [Microsoft — LoadLibraryExW](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-loadlibraryexw), usando a pasta da DLL e diretórios padrão para resolver dependências; [SDL_HINT_VULKAN_LIBRARY](https://wiki.libsdl.org/SDL3/SDL_HINT_VULKAN_LIBRARY), definido para selecionar a cópia local verificada. Erro 126 não identifica sozinho qual dependência falta. Carregar bibliotecas não qualifica GPU ou gameplay.

Investigação Nextendo (09/11/2026): [portal de desenvolvedores](https://nextendo.network/developers) oferece OAuth/PKCE e cadastro de aplicações públicas; [Forgejo oficial](https://git.nextendo.network/NextendoNetwork) e [Ryujinx-Nextendo](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo) documentam DNS, identidade, NAT/Pia e atestação. [Notas de release consultadas](https://github.com/NextendoNetwork/Ryujinx-Nextendo/releases) registram MK8 4.0.1 exato na 1.9.7, mas links GitHub diretos retornaram 404 nesta consulta; confirmar a versão exigida antes de habilitar produção. [Arquitetura](https://github.com/NextendoNetwork/nextendo-docs/blob/main/ARCHITECTURE.md) e [deployment](https://github.com/NextendoNetwork/nextendo-docs/blob/main/DEPLOYMENT.md) descrevem NEX/PRUDP, serviços de conta e NAT; os exemplos de portas/IPs não são contrato de produção. As adições Nextendo declaram [PolyForm Shield](https://git.nextendo.network/NextendoNetwork/Ryujinx-Nextendo/src/branch/main/LICENSE.md); a licença MIT do Ryujinx original é preservada separadamente. Nenhum código desses repositórios foi copiado nesta investigação. O código já presente em upstream segue seus manifestos e avisos existentes.

Referência TLS adicional, 09/11/2026: [CA pública do Prelude no commit baff45e](https://git.nextendo.network/NextendoNetwork/Prelude-Nextendo/src/commit/baff45e831bb99ccf9ffd8a374eeaeb5ae01771e/romfs/sd/rootCA.pem). A verificação local demonstrou que ela não autentica o certificado autoassinado do endpoint MK8 observado. [Guia oficial de deployment](https://git.nextendo.network/NextendoNetwork/nextendo-docs/src/branch/main/DEPLOYMENT.md) descreve certificados por serviço e configuração de confiança, mas não fornece a chave de produção MK8. Nenhum código, patch de bypass ou certificado desse cliente foi incorporado ao runtime.


## Convers?o experimental de cabe?a Mii para BFRES ? 10/11/2026

[BfresLibrary](https://github.com/KillzXGaming/BfresLibrary), pacote [NuGet 1.6.0](https://www.nuget.org/packages/BfresLibrary/1.6.0), MIT. Pacote consultado/usado localmente, SHA-256 `f246476ee5329a635a202b183083e6b4fe6833fccce1c8560806ae0ac726fae7`; o nuspec aponta revis?o `29c05602e6e8ce8f0b53bfc858f63ae6d9a50f74`. Foram usadas as APIs de leitura/grava??o Switch BFRES, VertexBufferHelper, BNTX e swizzle, com as DLLs Syroot inclu?das no pacote. O arquivo LICENSE e os demais avisos permanecem na extra??o integral privada; as DLLs n?o foram copiadas para fontes nem pacote de distribui??o. Preservar esses avisos se a ferramenta vier a ser distribu?da.

`toolchain/mii_head_builder.cs` e `toolchain/mii_head_bake.py` s?o adapta??es pr?prias. A malha e as imagens v?m da exporta??o pessoal j? fornecida; o modelo do corpo, esqueleto e shader v?m do jogo local do usu?rio, validado por hash. Nenhum desses dados foi incorporado a fixtures/fontes p?blicas. A proje??o da m?scara ? est?tica e calibrada para esta exporta??o; n?o incorpora um renderer FFL nem comprova express?es, retratos ou compatibilidade online.

## Investigação de DLC

Referências consultadas em 10/11/2026: [Switchbrew — serviço `aoc:u`](https://switchbrew.org/wiki/NS_services#aoc:u), para descoberta, preparação e notificações de conteúdo adicional, e [Nintendo — acesso ao Booster Course Pass](https://www.nintendo.com/en-gb/Support/Purchases-Subscriptions/Games/How-to-Access-Mario-Kart-8-Deluxe-Booster-Course-Pass-DLC-Content-2178331.html), para o fluxo oficial de acesso ao conteúdo. São referências de protocolo e uso, não evidência de compatibilidade deste runtime. A inspeção local reutilizou o LibHac 0.18.0 já atribuído acima; nenhum código dessas páginas foi incorporado. NSP, tickets, chaves e arquivos do DLC permanecem privados.

O protótipo consulta também as assinaturas IPC de [`nn::aocsrv::detail::IAddOnContentManager` no SwIPC](https://reswitched.github.io/SwIPC/ifaces.html#nn::aocsrv::detail::IAddOnContentManager): comandos, argumentos e descritores de saída. A implementação própria fica em `runtime/mk8/services/dlc.c` e é aplicada às cópias de build por `toolchain/dlc.py`; não houve cópia de implementação de outros emuladores.

## Depth clamp Vulkan — 18/11/2026

Consultadas as referências Khronos de [VkPipelineRasterizationStateCreateInfo](https://docs.vulkan.org/refpages/latest/refpages/source/VkPipelineRasterizationStateCreateInfo.html) e [VkPhysicalDeviceFeatures](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceFeatures.html): clamp habilitado altera o tratamento dos planos Z e exige a feature `depthClamp` do dispositivo. A adaptação própria conserva o contrato de comando do backend Metal já incluído no upstream fixado; nenhum código externo novo foi copiado. Avisos e licenças existentes permanecem intactos; resultados externos não qualificam este runtime.

## Applet de controles — 16/11/2026

Controle local (16/11/2026): consultados o [contrato do applet HID em libnx](https://github.com/switchbrew/libnx/blob/master/nx/source/applets/hid_la.c) e o [registro técnico de ControllerSupportCanceled em nxnative_patch](https://git.dukantic.fr/dukantic/nxnative_patch/src/commit/7249ee9f95ed728aff9a86395330d10d4c91fb5c/docs/reference/services.md), para identificar o resultado `2202-3101` quando a configuração é cancelada. A adaptação própria em `toolchain/controller_applet.py` recusa sucesso com menos jogadores que o mínimo solicitado. Nenhum código dessas referências foi copiado; resultados de testes externos não qualificam este runtime.

## CTGP Deluxe — pacote de pistas opcional, 15/11/2026

[CTGP Deluxe](https://www.ctgpdx.com/download) (CTGP Deluxe Team e autores de cada pista e música, creditados no
próprio pacote) é um mod de uso pessoal, sem venda nem redistribuição. Nada dele está neste repositório, em testes
públicos, releases ou no setup: `toolchain/import_ctgp.py` lê a cópia que o jogador baixou e monta a sobreposição só na
pasta de dados dele. O repositório guarda apenas números (qual rótulo de nome cada pista CT usa, obtidos lendo
estaticamente o plugin 1.1.1 do usuário, sem executá-lo) e nomes de arquivo. Os formatos SARC, MSBT e BYAML foram
lidos/escritos por implementação própria (`toolchain/ctgp_pack.py`); os testes usam somente arquivos sintéticos.

As origens das pistas e as sete músicas reaproveitadas seguem os [créditos das pistas do CTGP Deluxe](https://www.ctgpdx.com/credits). O importador usa os arquivos de música do 4.0.1 preparado localmente.

## Áudio — volume inicial de vozes, 12/11/2026

Referências de comportamento do renderer Ryujinx, consultadas no histórico publicado, sem incorporar código C# ou dependência nova:

- [StateUpdater, revisão `9f1cf6458c78a42256b1f390f5b3b9159b00a7cb`](https://www.git.axenov.dev/Museum/ryujinx/src/commit/9f1cf6458c78a42256b1f390f5b3b9159b00a7cb/Ryujinx.Audio/Renderer/Server/StateUpdater.cs): reinicialização do estado para `IsNew` antes dos parâmetros atuais.
- [VoiceState, histórico na revisão `a5ff0024fb33964c802e1712e5b11a52390603e7`](https://www.git.axenov.dev/Museum/ryujinx/commit/a5ff0024fb33964c802e1712e5b11a52390603e7?files=Ryujinx.Audio): volume anterior inicial zero e volume atual recebido dos parâmetros.
- [CommandGenerator, revisão `f556c80d0230056335632b60c71f1567e177239e`](https://git.axenov.dev/Museum/ryujinx/commit/f556c80d0230056335632b60c71f1567e177239e?files=Ryujinx.Audio%2FRenderer%2FServer): rampa de volume da voz, atualização do anterior após uso e ramps de routing separados. O mixer local já possuía ramps; a adaptação própria em `toolchain/host.py` corrige somente a inicialização do volume anterior de uma voz nova. Isso não estabelece equivalência integral ao renderer/hardware, nem atribui por si só a causa do estalo ouvido.

As tentativas de baixar os arquivos inteiros receberam HTML de desafio anti-bot e não foram usadas como fonte C#. Os trechos consultados são os históricos indexados acima. Recursos `Ground_Tcroad.bars`, WAVs e coeficientes comerciais analisados permanecem privados em `local/`; os testes públicos usam somente PCM/ADPCM sintéticos. Avisos/licenças dos fontes upstream existentes foram preservados.

SDL/Vulkan preflight diagnosis (2026-11-18): consulted [SDL Windows thread naming](https://github.com/libsdl-org/SDL/blob/main/src/thread/windows/SDL_systhread.c) to identify the legacy debugger notification `0x406d1388`. The launcher uses its own restricted handler based on the existing runtime treatment. Existing SDL and dependency licenses are preserved.

### Ampliação temporal no Vulkan

A integração Windows de Super Resolution deriva do trabalho de DieMitchell na [PR #83](https://github.com/Vnnc1/MK8-online/pull/83), revisão `93b817d`. Os cabeçalhos da API AMD em `runtime/mk8/graphics/ffx` acompanham o aviso e a licença do [FidelityFX SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/tree/v2.4.0). A interface NGX usada pelo runtime está em `runtime/mk8/graphics/ngx`. O launcher obtém os componentes opcionais dos repositórios dos fabricantes mediante aceite dos termos. [Licença do componente AMD](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/blob/v2.4.0/docs/license.md) · [Licença do componente NVIDIA](https://github.com/NVIDIA/DLSS/blob/v310.9.16/LICENSE.txt)

## Cemuhook / DSU (#377)

O cliente opcional de movimento segue a [descrição do protocolo Cemuhook](https://v1993.github.io/cemuhook-protocol/).
