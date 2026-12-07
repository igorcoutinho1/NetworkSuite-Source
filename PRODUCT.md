# Network Diagnostic Suite

<!-- impeccable:product-schema 1 -->

## Users

Profissionais de suporte que investigam problemas de conectividade em computadores Windows e precisam reunir evidências para explicar um incidente ou encaminhá-lo a outra equipe.

## Product Purpose

Reunir os testes de rede em um aplicativo portátil. A partir de um sintoma como lentidão, o técnico pode verificar latência e perda, examinar a rota, consultar DNS ou medir velocidade e guardar o resultado do teste relevante no chamado.

## Operating Context

A aplicação é nativa de Windows, escrita em Python com PySide6 e Qt. Este repositório contém o código e as telas. A distribuição pública da mesma aplicação oferece o executável e orientações para o usuário.

## Capabilities and Constraints

- As janelas de ping, traceroute, MTR, DNS, Wi-Fi e velocidade respondem a perguntas diferentes. A saída deve identificar o teste e o alvo para que outro técnico possa interpretar o resultado.
- Latência, perda de pacotes e velocidade têm unidades diferentes. A interface e os resultados exportados devem conservar o significado de cada medida.
- O fluxo de campo inclui abrir o executável portátil, executar um teste e exportar os resultados em um formato disponível, como TXT, CSV ou PDF.
- Os controles e diálogos fazem parte da interface Qt. A verificação de navegação por teclado, foco e redimensionamento acontece no aplicativo Windows.

## Evidence on Hand

- [Entrada do aplicativo](main.py) e [dependências](requirements.txt)
- [Painel principal](ui/dashboard.py), [ping](ui/ping_window.py) e [consulta DNS](ui/nslookup_window.py)
- [Estilos Qt](assets/style.qss) e [distribuição pública](https://github.com/igorcoutinho1/Network-Diagnostic-Suite/releases)
