# Distribuição da v2.0.0

## Instalar pela primeira vez

As versões até a 1.21.0 e a candidata 2.0.0 RC2 sem chave de produção não autenticam a primeira instalação da versão assinada. A RC2 impede o download pelo aplicativo. Guarde a pasta anterior, os relatórios e uma cópia do perfil antes de migrar. Na v1.3.0, preserve a pasta inteira do aplicativo. Não presuma que dados soltos serão importados.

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

No PowerShell, com o Python do ambiente do projeto e uma unidade segura montada em `E:` como exemplo, execute este comando uma única vez.

```powershell
python -I scripts/assinar.py gerar E:\nds-distribuicao.pem
```

O terminal pede a senha duas vezes e imprime somente a linha pública. Copie essa linha para `utils/release_trust.py`, no lugar de `PUBLIC_KEY_HEX = ""`. Confira os 64 caracteres hexadecimais no código revisado e registre a impressão digital da chave por um segundo canal. Só essa parte pública entra no código. Não use o diretório temporário de extração do PyInstaller como fonte de confiança.

## Construir e autorizar uma versão

- Antes de criar uma tag, conclua a revisão dos avisos de terceiros, os ensaios de campo e o retorno. Confira os dois repositórios, revise o diff com a principal, proteja a branch, o workflow e as tags e restrinja a credencial de publicação ao repositório de distribuição. Obtenha autorização de Igor para integrar a versão estável e abrir a distribuição.
- Confirme os números em `constants.py`, `version.txt` e `RELEASE_NOTES.md`. Remova o marcador de candidata apenas do código aprovado. Execute `python -I scripts/release.py v2.0.0 --stable`. A chave pública já deve estar incorporada no código que será compilado. Não tente assinar os pacotes da RC2.
- Com o fluxo revisado na principal, a tag de origem dispara testes de Windows, Linux e transporte do perfil. Em caso de sucesso, o job **preparar** guarda `distribuicao-para-assinatura` por sete dias. A criação da tag por si só não publica a versão neste fluxo. Confira o commit da tag, o número da execução e os resultados antes de obter o artefato.
- Extraia o artefato em uma pasta nova `pacotes`. Compare os dois hashes com os resultados de compilação e confira a procedência dos arquivos em um ambiente limpo. Uma assinatura não corrige comprometimento do ambiente de compilação. Não reconstrua os binários entre validação e publicação.

Na máquina de assinatura, usando o código revisado da tag, execute os comandos abaixo.

```powershell
python -I scripts/assinar.py assinar E:\nds-distribuicao.pem v2.0.0 pacotes
python -I scripts/release.py v2.0.0 --packages pacotes --verify
```

O programa solicita a tag exata e a senha localmente. Ele grava `SHA256SUMS.sig` sem sobrescrever arquivos e exibe os 128 caracteres hexadecimais da assinatura pública. O formato assinado é o JSON canônico de `signed_bytes` em `utils/release_trust.py`. Ele vincula repositório, versão, cada plataforma, nome, número de bytes, SHA-256 e o hash do manifesto. Uma assinatura desse conjunto não é uma assinatura direta do texto de SHA256SUMS.

Na máquina conectada, depois da autorização de publicação, use GitHub CLI autenticado no repositório de origem. Substitua os dois campos exemplificados somente pelo ID da execução de compilação e pela assinatura pública.

```text
gh workflow run build_and_release.yml --repo igorcoutinho1/NetworkSuite-Source --ref v2.0.0 -f execucao=ID_DA_EXECUCAO -f assinatura=ASSINATURA_PUBLICA_HEX
```

O fluxo exige acionamento manual sobre a tag. Confere a execução, o commit, os pacotes e a assinatura antes do passo com o token. Confere o rascunho antes de publicá-lo e depois consulta o canal estável. Se esse último passo falhar, verifique o estado público antes de repetir qualquer ação. Não exclua a tag nem publique outra cópia às cegas.

Baixe outra vez os quatro arquivos públicos em pasta limpa. Com GitHub CLI disponível, execute `python -I scripts/release.py v2.0.0 --packages pacotes --verify-live` sobre essa cópia. Teste a migração de perfil em uma máquina descartável por sistema e registre hashes e evidências.

## Retorno e troca de chave

Se a versão falhar, preserve os dados novos, feche a suíte e abra a versão anterior com um perfil compatível. Importe apenas uma cópia conhecida criada por uma versão compatível. A restauração pode substituir dados atuais. Verifique histórico, preferências, alertas e relatórios. A correção pelo canal de atualização deve ter número superior.

Para troca planejada, publique com a chave antiga uma versão de transição que contenha a nova chave pública, com instruções de migração. Quem perder a transição deve verificar a nova chave por canal independente e instalar manualmente. Se houver suspeita de perda ou exposição, suspenda publicações, retire o acesso de distribuição, avise os usuários por canal independente e substitua a chave em uma versão obtida e autenticada por outra via. Uma instalação offline com a chave antiga não recebe revogação automática. Não use a chave suspeita para estabelecer nova confiança.
