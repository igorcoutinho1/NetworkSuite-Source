# Distribuição da v2.0.0

## Fase 24 · Critérios para liberar a versão

O código de preparação já apresenta v2.0.0 sem o sufixo RC5. O nome da versão é o mesmo no ensaio e na distribuição. Para distinguir a procedência, confira a tag, o commit, o número da execução, o manifesto e a assinatura. Preserve a RC5 até a liberação dos arquivos finais.

1. Na branch de preparação, **Validar distribuição** ensaia o manifesto após conferir os pacotes. Os arquivos dessa execução são para testes e não devem ser assinados ou oferecidos a usuários como versão final.
2. Antes de integrar, registre os resultados por sistema, as limitações conhecidas, a revisão de terceiros e os controles dos dois repositórios. Obtenha a autorização para integrar a revisão e criar a tag. Confira o código de origem da tag e os resultados do fluxo.
3. Na execução da tag protegida, confira os hashes e a procedência do conjunto **distribuicao-para-assinatura**. Faça a assinatura fora do GitHub conforme as instruções abaixo. Teste a primeira instalação e o retorno em ambiente isolado.
4. Após autorização final, use a publicação manual da mesma tag e execução. Baixe os quatro arquivos publicados e valide a assinatura outra vez. Confira a instalação manual a partir da v1.3.0, a atualização da RC5 e a ausência de uma oferta repetida na estável.

## Referência anterior · 2.0.0 RC5

A RC5 contém a chave pública conferida pelo responsável. O teste de inicialização dos pacotes Windows e Linux confronta a impressão digital de **Sobre** com a referência de homologação em `tests/sha256_chave_publica.txt`. A referência pertence aos testes e não altera a chave que o aplicativo aceita. Uma troca de chave exige nova confirmação independente e a revisão dessa referência.

Quem já criou a chave deve preservá-la. Compare o valor de **Sobre → Copiar SHA-256** com `SHA256_PUBLICA` no assistente local. Uma divergência interrompe a homologação. Para migrar da RC4 para a RC5, faça uma cópia do perfil e extraia o pacote conferido em outra pasta. A troca entre candidatas é manual. A chave é a mesma da RC4.

A RC5 pode validar uma atualização assinada. Seus próprios pacotes de teste ainda não receberam a assinatura de distribuição. O marcador de candidata continua impedindo a promoção direta.

## Fase 23 · Evidência de campo e de laboratório

A cópia da Fase 21 corresponde ao commit `fd2a0e70119819a722e2fbd68efa168ed6c09183`. Compare o conteúdo extraído dos ZIPs com os valores abaixo. A referência do Linux é o tar.gz. O ZIP criado pelo GitHub pode variar.

```text
aba611013ca6bd075807f3af780ff376b197f72eda9f2a0c28aa48c986bffb0e  NetworkDiagnosticSuite.exe
ce4addd9d63b7b2a97b6ba6e3731a62ef9dd10f36bcfad21b6d42e1160afbbe9  NetworkDiagnosticSuite-Linux-x86_64.tar.gz
```

Na branch da Fase 23, **Conferir a RC5 de campo** recupera os pacotes originais das execuções [Windows](https://github.com/igorcoutinho1/NetworkSuite-Source/actions/runs/51221798089) e [Linux](https://github.com/igorcoutinho1/NetworkSuite-Source/actions/runs/51221798100). Confere o hash antes de executar o teste local do aplicativo e verifica a impressão digital incorporada. As cópias de homologação têm retenção solicitada de 21 dias. Este ensaio depende da disponibilidade dos artefatos de origem. Se eles expirarem, não substitua os arquivos por uma recompilação com o mesmo número.

O fluxo **Validar distribuição** testa separadamente o código atual e sua própria compilação. Na conferência dos avisos do Qt, os textos da LGPL e GPL devem corresponder aos arquivos de referência. Esse controle detecta, por exemplo, um aviso preenchido apenas com um endereço da web. Os textos não comprovam sozinhos que a distribuição está liberada.

Registre por sistema os testes físicos realmente executados. Use um perfil descartável para a restauração e um serviço local autorizado para simular indisponibilidade. Compare velocidades em sequência, com a mesma conexão e, quando possível, o mesmo servidor. Documente rota e método diferentes. Não inclua dados pessoais nem arquivos de perfil no repositório.

## Revisar as bibliotecas

1. Para cada sistema, baixe o pacote e o artefato `Inventario-nativo-windows` ou `Inventario-nativo-linux` da mesma execução. Extraia os arquivos em pastas separadas. No Linux, extraia também o tar.gz. O campo `sha256` do JSON corresponde ao executável, inclusive no Linux. Mantenha os hashes do ZIP e do tar.gz separados.
2. Abra **Sobre → Licenças e avisos → Bibliotecas nativas**. O inventário relaciona arquivos DLL, PYD e SO ao pacote de origem. Os links simbólicos do Linux apontam para as cópias reais e ficam fora da contagem. Os fluxos confrontam nomes e hashes antes de guardar o executável. Uma alteração, ausência ou inclusão inesperada interrompe a validação. Nas compilações de Windows e Ubuntu do GitHub, uma origem sem entrada de aviso também interrompe o fluxo. O inventário fica fora do conjunto de quatro arquivos da versão pública.
3. Confira `origens_sem_entrada` e as bibliotecas de origem a confirmar. As entradas de pacotes Python usam os metadados instalados. No Ubuntu de compilação o dpkg informa o pacote e a versão. Quando disponível, o arquivo de copyright local também acompanha a suíte. O rótulo Windows · Runtime identifica uma família de nomes de DLL, sem atestar os direitos sobre ela.
4. Antes de distribuir, confira os [módulos Qt](https://doc.qt.io/qt-6/licensing.html), os [componentes incluídos no Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html), as [condições da modalidade escolhida](https://www.qt.io/development/open-source-lgpl-obligations) e os [arquivos redistribuíveis do Visual C++](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files). Verifique a disponibilidade do código correspondente, os textos e os meios de substituição de bibliotecas aplicáveis ao empacotamento. Revise também as bibliotecas embutidas estaticamente, os componentes gráficos, OpenSSL e os arquivos dos fornecedores de Python e NumPy. O inventário cobre os arquivos compartilhados, sem identificar todo código interno. Registre a decisão de distribuição separadamente.

## Conferência dos componentes da Fase 24

Igor confirmou em 26/12/2026 a conclusão dos testes de campo da RC5 sem falhas ou itens pendentes. A compilação de ensaio de referência foi a [execução 51969903632](https://github.com/igorcoutinho1/NetworkSuite-Source/actions/runs/51969903632). A atualização dos avisos gera outro conjunto de arquivos. Para a versão pública, use exclusivamente os pacotes da tag aprovada.

Em **Sobre → Licenças e avisos**, consulte o nome da biblioteca na lista de arquivos nativos. A origem identifica o pacote que entregou o arquivo. Algumas bibliotecas têm textos próprios.

| Origem conferida no ensaio | Consulta no aplicativo | Referência para a revisão |
| --- | --- | --- |
| Qt para Linux, ICU 73.2 | ICU 73 · Qt | [Texto do ICU 73.2](https://github.com/unicode-org/icu/blob/release-73-2/icu4c/LICENSE) |
| Python para Windows, OpenSSL 3.5.10 | OpenSSL 3 · Windows | [Texto do OpenSSL 3.5.10](https://github.com/openssl/openssl/blob/openssl-3.5.10/LICENSE.txt) |
| Ubuntu, OpenSSL do sistema | Linux · libssl3t64 | Consulte a versão do pacote na própria entrada. |
| Dependências do Ubuntu | Linux · Licença | Os textos disponíveis em `/usr/share/common-licenses` referenciados pelos pacotes acompanham a compilação para leitura em outras distribuições. |

A compilação lê os dois textos de fornecedores em `scripts/licencas`, verifica os hashes e os associa às bibliotecas presentes. O verificador compara os textos incorporados com as referências. Na atualização de Python, PySide6 ou do sistema de compilação, confira as versões reais e revise os textos aplicáveis. Registre separadamente a decisão sobre os direitos de redistribuição.

### Reconstrução local com bibliotecas Qt compatíveis

Use uma cópia do código da revisão exata e um ambiente virtual isolado conforme o README. Instale as dependências e o PyInstaller nas versões indicadas. O arquivo de empacotamento é `scripts/NetworkDiagnosticSuite.spec`. Para testar uma alteração compatível do Qt, use uma cópia privada do ambiente com os binários modificados para o mesmo sistema, arquitetura e ABI. Localize o diretório de bibliotecas com o comando abaixo.

```text
python -c "from PySide6.QtCore import QLibraryInfo as Q; print(Q.path(Q.LibraryPath.LibrariesPath))"
```

Verifique a origem dos binários, mantenha as bibliotecas e os plugins compatíveis e substitua somente as cópias de teste, com a suíte fechada. Use `scripts/validar-windows.ps1` ou `bash scripts/validar-linux.sh` para reconstruir o pacote. Confira as bibliotecas em `build/inventario-nativo.json` e valide a abertura em perfil isolado. Não é preciso usar a chave de assinatura do projeto para executar uma compilação local. Mantenha a cópia modificada separada da edição oficial.

Essa instrução descreve o processo técnico. Antes da distribuição, registre a modalidade adotada para o Qt, a disponibilidade das fontes correspondentes, as condições de modificação aplicáveis e os termos das demais bibliotecas. Consulte as referências em **Revisar as bibliotecas**.

## Conferir os pacotes em conjunto

Em uma branch `fase-*`, **Validar distribuição** chama os fluxos de Windows, Linux e perfil uma vez cada. A etapa final lê os dois pacotes e os dois inventários da mesma execução. A leitura do tar.gz é sequencial. A conferência aceita somente o executável Linux e seu manifesto interno. Ela valida o SHA-256 dos executáveis, de cada biblioteca, dos avisos e a relação de origem que aparece na tela Sobre.

O artefato `revisao-de-distribuicao` guarda os dois inventários, os avisos em texto e uma lista de hashes. Esse material serve à revisão do responsável. Evite confundir seu manifesto com uma assinatura. A publicação tem quatro arquivos e continua exigindo a assinatura original dos pacotes definitivos. A evidência de campo da RC5 anterior não aprova uma recompilação.

Para repetir localmente, use uma cópia de confiança dos artefatos do projeto. Coloque somente o EXE e o tar.gz em `pacotes`. Extraia os dois inventários em `inventarios/windows/inventario-nativo.json` e `inventarios/linux/inventario-nativo.json`. Use uma pasta de saída nova. O comando não inicia os executáveis.

```text
python -m pip install -c constraints.txt cryptography pyinstaller
python -I -X utf8 scripts/conferir_pacotes.py pacotes inventarios revisao
```

## Preparar o repositório

O fluxo legado da principal perdeu a etapa de publicação no commit `608a5e26353700f52735a289013e48261001141a`. Revisões antigas ainda contêm o fluxo anterior. Verifique se a credencial antiga foi revogada na origem e remova o segredo `PUBLIC_REPO_TOKEN` caso ainda exista. Não reutilize esse segredo.

1. Revise as mudanças de código e os arquivos históricos antes de integrar. Proteja a principal e as tags de versão com regras que restrinjam criação, atualização e remoção. Confira quem pode ignorar as regras. A checagem automática vê a existência de proteção, não avalia todas as permissões.
2. Crie o ambiente `distribuicao` no repositório de origem. Permita somente tags de versão. Configure aprovação independente quando disponível e desative a autoaprovação. Restrinja alterações nos fluxos de publicação.
3. Disponibilize `NDS_PUBLIC_RELEASE_TOKEN` somente como segredo desse ambiente, limitado à publicação no repositório público. Não defina esse nome no nível do repositório ou organização. O segredo é uma credencial de GitHub. A chave privada Ed25519 e sua senha permanecem fora do GitHub. Verifique permissões e prazo de validade sem expor o valor.
4. O fluxo da Fase 22 só estará disponível para uso manual depois de incorporado à principal. Uma tag protegida de versão estável deve apontar para um commit da principal. O processo admite tags leves ou anotadas e recusa uma tag movida entre a compilação e a autorização. Não crie tags sobre revisões antigas.

Veja [proteções de ambientes](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) e [acionamento manual](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch).

## Instalar pela primeira vez

As versões até a 1.21.0 e as candidatas sem chave de produção não autenticam a primeira instalação da versão assinada. A candidata sem chave impede o download pelo aplicativo. Guarde a pasta anterior, os relatórios e uma cópia do perfil antes de migrar. Na v1.3.0, preserve a pasta inteira do aplicativo. Não presuma que dados soltos serão importados.

1. Use uma cópia de confiança do código de verificação correspondente à tag. Confirme o valor de `PUBLIC_KEY_HEX` em `utils/release_trust.py` com Igor por um canal independente previamente conhecido. Não substitua a chave com base em uma instrução recebida junto do download. Se não conseguir confirmar a chave ou o verificador, aguarde.
2. No [canal público](https://github.com/igorcoutinho1/Network-Diagnostic-Suite/releases), obtenha os dois pacotes da mesma versão, `SHA256SUMS` e `SHA256SUMS.sig`. Guarde os quatro arquivos em uma pasta nova chamada `pacotes`. O verificador de primeira instalação confere o conjunto completo. Ele precisa de Python 3.11 ou superior e da biblioteca cryptography do projeto.
3. Na raiz do código conferido, execute os comandos abaixo com o Python do ambiente do projeto. Confira a impressão digital por uma segunda via. Se a verificação falhar, mantenha a instalação anterior.

```text
python -I scripts/release.py v2.0.0 --stable
python -I scripts/release.py v2.0.0 --packages pacotes --verify
```

4. Siga as [instruções da plataforma](RELEASE_NOTES.md). Nas próximas versões, abra **Sobre → Verificar atualizações**. Com a chave incorporada, o aplicativo confere os metadados de ambos os sistemas, o manifesto e a assinatura. Baixa apenas o pacote do seu sistema, sob demanda. A abertura fica a seu critério.

## Preparar a chave de distribuição

Responsável pela chave privada e pela decisão de publicação — Igor Coutinho. A assinatura Ed25519 protege a distribuição dentro da suíte. Não é Authenticode e não altera o tratamento de reputação do executável no Windows.

Use equipamento confiável sob seu controle. Prepare o ambiente antes de desconectar a rede. Guarde o arquivo privado em uma pasta restrita e fora do repositório, dos artefatos e de pastas sincronizadas. Mantenha uma segunda cópia protegida em mídia separada. Guarde a senha separadamente. Nunca envie a chave privada ou a senha para chat, GitHub, variável do CI ou relatório.

### Windows sem instalar Python

1. Use somente o artefato de teste **PrepararChaveNDS-Windows-x64** do commit revisado. Extraia o ZIP em uma pasta nova. Antes de abrir o programa, execute `Get-FileHash .\PrepararChaveNDS.exe -Algorithm SHA256` no PowerShell e confira o valor por uma via independente de confiança. Se tiver dúvida sobre a origem do utilitário, use o código revisado abaixo.
2. Desconecte a rede e abra `PrepararChaveNDS.exe` como usuário comum. Se já gerou uma chave na Fase 19 em outra pasta, feche o programa e leia a seção seguinte. Para a primeira chave, digite `CRIAR` e confirme duas vezes uma senha única com pelo menos 16 caracteres. A digitação fica oculta.
3. Guarde uma cópia protegida de `%LOCALAPPDATA%\NetworkDiagnosticSuite-Assinatura\distribuicao.pem` em local seguro. Guarde a senha separadamente. Nunca compartilhe o PEM, a senha ou a pasta inteira. Na próxima abertura, o utilitário pede a senha para recuperar a mesma parte pública. Ele não substitui uma chave existente.
4. Abra a pasta `%LOCALAPPDATA%\NetworkDiagnosticSuite-Assinatura\publico` pelo Explorador. Para incorporar a chave, compartilhe somente `CHAVE-PUBLICA-NDS.txt`. Ele contém a linha pública e sua impressão digital, ambas em hexadecimal. Confira a impressão digital por outra via antes de confiar na compilação.

### Código revisado ou chave anterior

Na raiz da revisão, com Python 3.11 e a dependência cryptography instalada conforme `requirements.txt`, use `python -I scripts/chave_local.py` para seguir o mesmo assistente. No Linux, a pasta padrão é `~/.local/share/NetworkDiagnosticSuite-Assinatura/`. A rotina local recusa o CI e usa entrada interativa para a senha.

Se a chave já existir em outra pasta sob seu controle, consulte somente sua parte pública, ajustando o caminho deste exemplo.

```powershell
python -I scripts/assinar.py publica E:\nds-distribuicao.pem
```

Para criar uma chave nova em mídia restrita escolhida manualmente, use `python -I scripts/assinar.py gerar E:\nds-distribuicao.pem`. Esse modo imprime os dois campos públicos no terminal. Não gere outra chave se você já tiver uma.

### Conferência da compilação

Incorpore apenas a linha pública em `utils/release_trust.py`, no campo `PUBLIC_KEY_HEX`. Confira os 64 caracteres hexadecimais e compare a impressão digital com o valor independente do responsável. O arquivo público não deve ser lido dinamicamente pelo aplicativo. Para comparar uma cópia pública recebida com o código, execute o comando abaixo na raiz da revisão. Ele não edita arquivos.

```powershell
python -I scripts/assinar.py conferir "$env:LOCALAPPDATA\NetworkDiagnosticSuite-Assinatura\publico\CHAVE-PUBLICA-NDS.txt"
```

Após recompilar a candidata, abra **Sobre → Copiar SHA-256** e compare os 64 caracteres com `SHA256_PUBLICA`. A assinatura de teste usa chaves temporárias descartadas. A confirmação do código e o teste com chave temporária não autorizam publicação.

## Construir e autorizar uma versão

- Antes de criar uma tag, conclua a revisão dos avisos de terceiros, os ensaios de campo e o retorno. Confira os dois repositórios, revise o diff com a principal, proteja a branch, o workflow e as tags e restrinja a credencial de publicação ao repositório de distribuição. Obtenha autorização de Igor para integrar a versão estável e abrir a distribuição.
- Confirme os números em `constants.py`, `version.txt` e `RELEASE_NOTES.md`. Verifique que a revisão aprovada está sem marcador de candidata. Execute `python -I scripts/release.py v2.0.0 --stable`. A chave pública já deve estar incorporada no código que será compilado. Não tente assinar os pacotes das candidatas.
- Com o fluxo revisado na principal, a tag de origem dispara testes de Windows, Linux e transporte do perfil. Em caso de sucesso, o job **preparar** guarda `distribuicao-para-assinatura` por sete dias. A criação da tag por si só não publica a versão neste fluxo. Confira o commit da tag, o número da execução e os resultados antes de obter o artefato.
- Extraia o artefato em uma pasta nova `pacotes`. Compare os dois hashes com os resultados de compilação e confira a procedência dos arquivos em um ambiente limpo. Uma assinatura não corrige comprometimento do ambiente de compilação. Não reconstrua os binários entre validação e publicação.

Na máquina de assinatura, usando o código revisado da tag, execute os comandos abaixo.

```powershell
python -I scripts/assinar.py assinar "$env:LOCALAPPDATA\NetworkDiagnosticSuite-Assinatura\distribuicao.pem" v2.0.0 pacotes
python -I scripts/release.py v2.0.0 --packages pacotes --verify
```

O programa solicita a tag exata e a senha localmente. Ele grava `SHA256SUMS.sig` sem sobrescrever arquivos e exibe os 128 caracteres hexadecimais da assinatura pública. O formato assinado é o JSON canônico de `signed_bytes` em `utils/release_trust.py`. Ele vincula repositório, versão, cada plataforma, nome, número de bytes, SHA-256 e o hash do manifesto. Uma assinatura desse conjunto não é uma assinatura direta do texto de SHA256SUMS.

Na máquina conectada, depois da autorização de publicação, use GitHub CLI autenticado no repositório de origem. Substitua os dois campos exemplificados somente pelo ID da execução de compilação e pela assinatura pública.

```text
gh workflow run build_and_release.yml --repo igorcoutinho1/NetworkSuite-Source --ref v2.0.0 -f execucao=ID_DA_EXECUCAO -f assinatura=ASSINATURA_PUBLICA_HEX
```

O fluxo exige acionamento manual sobre a tag. O trabalho **conferir** verifica a procedência e a assinatura sem a credencial de publicação. Após a aprovação configurada no ambiente, **publicar** baixa outra vez os artefatos da mesma execução, repete as verificações e só fornece a credencial ao passo de publicação. Confere o rascunho antes de publicá-lo e depois consulta o canal estável. Se esse último passo falhar, verifique o estado público antes de repetir qualquer ação. Não exclua a tag nem publique outra cópia às cegas.

Baixe outra vez os quatro arquivos públicos em pasta limpa. Com GitHub CLI disponível, execute `python -I scripts/release.py v2.0.0 --packages pacotes --verify-live` sobre essa cópia. Teste a migração de perfil em uma máquina descartável por sistema e registre hashes e evidências.

## Retorno e troca de chave

Se a versão falhar, preserve os dados novos, feche a suíte e abra a versão anterior com um perfil compatível. Importe apenas uma cópia conhecida criada por uma versão compatível. A restauração pode substituir dados atuais. Verifique histórico, preferências, alertas e relatórios. A correção pelo canal de atualização deve ter número superior.

Para troca planejada, publique com a chave antiga uma versão de transição que contenha a nova chave pública, com instruções de migração. Quem perder a transição deve verificar a nova chave por canal independente e instalar manualmente. Se houver suspeita de perda ou exposição, suspenda publicações, retire o acesso de distribuição, avise os usuários por canal independente e substitua a chave em uma versão obtida e autenticada por outra via. Uma instalação offline com a chave antiga não recebe revogação automática. Não use a chave suspeita para estabelecer nova confiança.
