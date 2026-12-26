# Network Diagnostic Suite v2.0.0

Ferramentas portáteis de diagnóstico para Windows x64 e Linux x86-64, por Igor Coutinho.

## O que mudou desde a v1.3.0

- O teste de velocidade escolhe um servidor regional e usa conexões paralelas. É possível repetir no mesmo servidor, comparar medições e acompanhar latência, jitter e perda.
- O painel NOC registra incidentes. A tela Wi-Fi compara a resposta do roteador com a de um destino externo. A tela Rede local usa um servidor iPerf3 autorizado para medir a vazão entre dois computadores.
- RRT (Route in Real Time) acompanha a rota. O histórico e as preferências ficam no perfil local. É possível exportar relatórios e criar uma cópia protegida dos dados.
- As próximas atualizações exigem assinatura Ed25519, manifesto e conferência dos arquivos. A instalação continua manual.

## Atualização de quem testou a RC5

Depois de guardar uma cópia do perfil, use **Sobre → Verificar atualizações** na RC5. A versão final mantém a chave pública da candidata. Confira que a tela **Sobre** da nova instalação mostra **v2.0.0** sem o sufixo RC5. Reabra o histórico e confirme suas preferências. Se a verificação de identidade falhar, preserve a instalação atual.

## Antes de abrir

Guarde o programa anterior e uma cópia dos dados. Na v1.3.0, preserve a pasta antiga, inclusive os relatórios, antes de trocar o executável. Essa versão não autentica a nova assinatura. Para a primeira instalação, consulte o [guia de verificação independente](https://github.com/igorcoutinho1/NetworkSuite-Source/blob/v2.0.0/DISTRIBUICAO.md) e confirme a chave pública por um canal de confiança. O arquivo `SHA256SUMS.sig` autentica o conjunto da versão, incluindo os dois pacotes. O SHA-256 isolado permite comparar o conteúdo.

- **Windows x64** — Verifique `NetworkDiagnosticSuite.exe`, guarde-o em uma nova pasta e abra-o sem elevar privilégios.
- **Linux x86-64** — Verifique o pacote `NetworkDiagnosticSuite-Linux-x86_64.tar.gz`, extraia-o em uma pasta nova e execute `./NetworkDiagnosticSuite`. O ambiente precisa de uma sessão gráfica e das bibliotecas do sistema. Os testes automatizados usam Ubuntu 24.04, Debian 13 e Fedora 43.

Abra **Sobre** para confirmar a versão. Confira suas configurações e o histórico. Em caso de falha, feche a suíte, preserve uma cópia dos dados mais recentes e volte ao executável anterior com o perfil compatível que você guardou. Não restaure uma cópia antiga sobre medições que ainda precise preservar.

O aplicativo não inclui iPerf3. Algumas medições dependem de permissões do sistema, dos recursos do adaptador e da disponibilidade dos serviços externos. A assinatura dos pacotes é própria do atualizador. Ela não substitui a assinatura de código do Windows.
