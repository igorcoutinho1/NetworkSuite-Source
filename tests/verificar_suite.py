"""Verificação offline do Network Diagnostic Suite, com serviços simulados.

Uso em um ambiente que já tenha as dependências do aplicativo instaladas:
    python tests/verificar_suite.py <pasta-do-projeto> [--json]

A pasta deve conter main.py, ui, workers, assets, utils e reports.
Os testes executam código do projeto. Use apenas em uma cópia de confiança.
O processo usa uma pasta temporária e dados sintéticos. Não mede a internet.
Saída 0 para todos os critérios atendidos, 1 para divergências e 2 para erro.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import ExitStack, chdir, closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


def prepare(root: Path, sandbox: Path) -> None:
    for filename in ("main.py", "config.py", "constants.py"):
        shutil.copyfile(root / filename, sandbox / filename)
    for name in ("ui", "workers", "utils", "reports", "assets"):
        for f in (root / name).rglob("*"):
            if f.is_file() and f.suffix in {".py", ".qss", ".png", ".svg"}:
                dest = sandbox / f.relative_to(root)
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(f, dest)


def audit(directory: Path) -> list[dict]:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(directory))
    from PySide6.QtCore import QStandardPaths

    with patch.object(QStandardPaths, "writableLocation", return_value=str(directory / "profile")):
        import main
    import dns.resolver
    import dns.rrset
    import speedtest
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication, QMessageBox

    from constants import ROUTE_NAME
    from reports.csv_export import export_to_csv
    from reports.pdf_export import export_to_pdf
    from reports.txt_export import export_to_txt
    from utils.helpers import get_export_path
    from workers.ip_worker import NetworkStatusWorker
    from workers.mtr_worker import ping_single_hop
    from workers.ping_worker import PingWorker
    from workers.speedtest_engine import constants as sc
    from workers.speedtest_engine.location_service import LocationService
    from workers.speedtest_engine.models import LocationInfo, PingResult, ServerInfo
    from workers.speedtest_engine.ping_service import PingService
    from workers.speedtest_engine.server_selector import ServerSelector
    from workers.speedtest_engine.utils import bps_to_mbps, bytes_to_mbps
    from workers.speedtest_worker import SpeedtestWorker
    from workers.tracert_worker import TracertWorker
    from workers.update_worker import (
        ARTIFACT,
        PACKAGES,
        REPOSITORY,
        SUMS,
        UpdateCheckerWorker,
        UpdateDownloaderWorker,
        newer_release,
    )
    from workers.wifi_worker import WifiWorker

    results = []

    def check(area, criterion, passed, observed):
        if os.environ.get("SUITE_QA_TRACE") == "1":
            print(
                f"[{len(results) + 1:02}] {area}  {criterion}  {'OK' if passed else 'REVER'}",
                file=sys.stderr,
                flush=True,
            )
        results.append(
            dict(
                id=len(results) + 1,
                area=area,
                criterio=criterion,
                ok=bool(passed),
                observado=str(observed),
            )
        )

    app = QApplication.instance() or QApplication([])
    main.apply_theme(app)
    quiet = Mock(side_effect=AssertionError("Acesso externo inesperado"))
    with ExitStack() as stack:
        # Intercepta as fronteiras de rede e de processo utilizadas pela versão auditada.
        for name in (
            "socket.socket.connect",
            "socket.socket.connect_ex",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.gethostbyaddr",
            "subprocess.Popen",
            "subprocess.check_output",
            "urllib.request.urlopen",
            "requests.sessions.Session.request",
            "dns.resolver.Resolver.resolve",
        ):
            stack.enter_context(patch(name, quiet))
        for fn in ("information", "warning", "critical"):
            stack.enter_context(patch.object(QMessageBox, fn, return_value=QMessageBox.Ok))
        stack.enter_context(patch.object(QThread, "start", return_value=None))
        win = main.MainWindow()
        ui = win.stacked_widget
        dash = win.dashboard_view
        dash.timer.stop()
        win._traffic_sample(dict(name="Ethernet", ip="192.0.2.10", down=2, up=1, time=1))
        nav = [
            "dashboard",
            "noc",
            "connectivity",
            "devices",
            "ping",
            "tracert",
            "nslookup",
            "mtr",
            "speedtest",
            "lan",
            "wifi",
            "ports",
            "tcp_path",
            "checks",
            "about",
            "settings",
        ]
        links = 0
        for name in nav:
            getattr(win, "btn_" + name).click()
            view = getattr(win, ("port_scanner" if name == "ports" else name) + "_view")
            links += ui.currentWidget() is view
        check(
            "Interface",
            "Cada botão abre sua respectiva tela",
            links == len(nav),
            f"{links} de {len(nav)} destinos",
        )
        splash = main.SplashScreen()
        versions = [
            win.windowTitle().split()[-1].lstrip("v"),
            splash.lbl_version.text().split()[-1],
            win.about_view.current_version.lstrip("v"),
            sc.APP_VERSION,
        ]
        check(
            "Interface",
            "Título, abertura, Sobre e histórico indicam a mesma versão",
            len(set(versions)) == 1,
            " / ".join(versions),
        )
        with (
            patch("psutil.cpu_percent", return_value=18.5),
            patch("psutil.virtual_memory", return_value=SimpleNamespace(percent=41.5)),
            patch("psutil.disk_usage", return_value=SimpleNamespace(percent=27.5)),
        ):
            win._traffic_sample(dict(name="Wi-Fi", ip="192.0.2.9", down=None, up=None, time=2))
            dash._update_system_stats()
            stats = [d.lbl_value.text() for d in (dash.card_cpu, dash.card_ram, dash.card_disk)]
            check(
                "Dashboard",
                "CPU, memória e disco refletem as amostras",
                stats == ["18,5%", "41,5%", "27,5%"],
                " / ".join(stats),
            )
            shown = dash.card_adapter.lbl_value.text()
            check(
                "Dashboard",
                "O painel acompanha a troca de interface durante a sessão",
                shown == "Wi-Fi",
                f"Após a mudança para Wi-Fi, a atualização exibiu {shown}",
            )
        ipw = NetworkStatusWorker()
        states = []

        ipw.data_updated.connect(states.append)
        ipw.data_updated.connect(win._update_footer)
        with (
            patch("requests.get") as fetch,
            patch.object(ipw, "isInterruptionRequested", side_effect=lambda: bool(states)),
            patch.object(ipw._refresh, "wait"),
        ):
            fetch.return_value.__enter__.return_value.status_code = 503
            ipw.run()
        status = win.lbl_status.text()
        check(
            "Rodapé",
            "Resposta HTTP 503 do serviço de IP não é prova de desconexão",
            status == "Rede local",
            f"Estado após HTTP 503 = {status}",
        )

        ping = PingWorker("192.0.2.1", 32, 0)
        packets, metrics = [], []
        ping.new_result.connect(packets.append)
        ping.stats_updated.connect(metrics.append)
        for line in (
            "Resposta de 192.0.2.1: bytes=32 tempo=10ms TTL=54",
            "Reply from 192.0.2.1: bytes=32 time=20ms TTL=54",
            "Request timed out.",
        ):
            ping._parse_line(line)
        ping._emit_stats()
        metric = metrics[0]
        check(
            "Ping",
            "Duas respostas e uma expiração dão média de 15 ms e perda de 33,3%",
            metric["sent"] == 3 and metric["avg"] == 15 and round(metric["loss_pct"], 1) == 33.3,
            f"{metric['avg']:.1f} ms / {metric['loss_pct']:.1f}%",
        )
        check(
            "Ping",
            "Endereço IPv4 sem pontuação residual",
            packets[0]["ip"] == "192.0.2.1",
            repr(packets[0]["ip"]),
        )
        tr = TracertWorker("example.invalid")
        row = tr._parse_line("2  12 ms    *   14 ms  teste.invalid [192.0.2.10]")
        win.tracert_view.add_hop_row(row)
        check(
            "Tracert",
            "Salto com duas respostas e uma ausência",
            row["loss"] == "33%"
            and row["ip"] == "192.0.2.10"
            and row["avg"] == "13 ms"
            and win.tracert_view.table.rowCount() == 1,
            f"{row['avg']} / {row['loss']}",
        )
        timeout = tr._parse_line("3    *  *  *    Request timed out.")
        check(
            "Tracert",
            "Salto sem resposta não recebe uma média de zero",
            timeout["avg"] == "-" and timeout["loss"] == "100%",
            timeout["avg"] + " / " + timeout["loss"],
        )
        hop = dict(
            hop=1,
            ip="192.0.2.1",
            sent=0,
            recv=0,
            last=0,
            history=[],
            best=0,
            avg=0,
            worst=0,
            resolved_name=True,
            jitter=0,
        )
        with patch("subprocess.Popen") as popen:
            popen.return_value.communicate.side_effect = [
                ("Resposta de 192.0.2.1: bytes=32 tempo=13ms TTL=54", None),
                ("Reply from 192.0.2.1: bytes=32 time=17ms TTL=54", None),
                ("Request timed out.", None),
            ]
            for _ in range(3):
                ping_single_hop(hop)
        check(
            ROUTE_NAME,
            "Contagem e média de um salto com perda parcial",
            (hop["sent"], hop["recv"], hop["avg"], hop["loss"]) == (3, 2, 15, 33),
            f"{hop['recv']}/{hop['sent']} respostas / {hop['avg']} ms / {hop['loss']}%",
        )
        no_reply = dict(
            hop,
            ip="Timeout",
            sent=0,
            recv=0,
            last=0,
            avg=0,
            loss=0,
            status="Iniciando",
            jitter=0,
            best=0,
            worst=0,
        )
        win.mtr_view.add_hop_row(ping_single_hop(no_reply))
        displayed = win.mtr_view.table.item(0, 8).text()
        check(
            ROUTE_NAME,
            "Salto sem amostras não aparenta ter latência zero",
            displayed != "0 ms",
            f"Última leitura exibida = {displayed}",
        )
        dns_ui = win.nslookup_view

        def resolve(name, kind):
            if kind not in {"A", "AAAA", "PTR"}:
                raise dns.resolver.NoAnswer()
            data = {"A": "192.0.2.9", "AAAA": "2001:db8::9", "PTR": "teste.invalid."}
            rr = dns.rrset.from_text(str(name), 300, "IN", kind, data[kind])

            class Answer(list):
                rrset = rr

            return Answer(rr)

        def lookup(host, effect):
            dns_ui.input_target.setText(host)
            dns_ui.input_dns.setText("192.0.2.53")
            with patch("dns.resolver.Resolver.resolve", side_effect=effect):
                dns_ui.start_nslookup()
                dns_ui.worker.run()
                dns_ui.on_nslookup_finished()
            return dns_ui.lbl_status.text()

        lookup("teste.invalid", resolve)
        answers = [dns_ui.table.item(i, 2).text() for i in range(dns_ui.table.rowCount())]
        check("DNS", "Exibe endereços A e AAAA", answers == ["192.0.2.9", "2001:db8::9"], answers)
        lookup("192.0.2.9", resolve)
        check(
            "DNS",
            "Consulta reversa mostra o nome retornado",
            dns_ui.table.rowCount() == 1 and dns_ui.table.item(0, 2).text() == "teste.invalid.",
            f"{dns_ui.table.rowCount()} registro PTR",
        )
        text = lookup("teste.invalid", dns.resolver.NXDOMAIN())
        check("DNS", "Identifica domínio inexistente", "NXDOMAIN" in text, text)
        text = lookup("teste.invalid", dns.resolver.Timeout())
        check(
            "DNS",
            "Distingue expiração de consulta de ausência de registros",
            "timeout" in text.lower() or "tempo" in text.lower(),
            text,
        )

        wifi = win.wifi_view
        for variant, example in [
            ("PT", "Nome : Wi-Fi\nSSID : Exemplo\nSinal : 83%\nCanal : 36"),
            ("EN", "Name : Wi-Fi\nSSID : Exemplo\nSignal : 83%\nChannel : 36"),
        ]:
            with (
                patch.object(WifiWorker, "_get_independent_local_ip", return_value="192.0.2.4"),
                patch("workers.wifi_worker.WINDOWS", True),
                patch("subprocess.check_output", return_value=example),
            ):
                wifi.run_diagnostic()
                wifi.worker.run()
            rendered = [
                wifi.grid_layout.itemAt(i).widget().text() for i in range(wifi.grid_layout.count())
            ]
            check(
                "Wi-Fi",
                f"Exibe SSID, sinal e canal com saída em {variant}",
                "Exemplo" in rendered and "36" in rendered and wifi.lbl_signal_text.text() == "83%",
                f"Sinal {wifi.lbl_signal_text.text()}, canal "
                + ("36" if "36" in rendered else "ausente"),
            )

        # Apenas o estado da interface é exercitado. Nenhum socket é aberto.
        ports = win.port_scanner_view
        ports.input_ip.clear()
        ports.input_ports.clear()
        ports.start_scan()
        check(
            "Portas",
            "Campos vazios definem um destino local e opções padrão",
            ports.input_ip.text() == "127.0.0.1" and bool(ports.input_ports.text()),
            "Campos preenchidos" if ports.input_ports.text() else "Campos vazios",
        )
        ports.update_progress(1, 4)
        with patch.object(ports.worker, "isRunning", return_value=True):
            ports.stop_scan()
        ports.update_progress(2, 4)
        ports.on_scan_finished()
        check(
            "Portas",
            "Cancelar em 25% preserva o progresso parcial",
            ports.progress_bar.value() == 25,
            f"{ports.progress_bar.value()}% após cancelamento",
        )
        tcp = win.tcp_path_view
        tcp.input_ip.clear()
        tcp.start_trace()
        check(
            "TCP Path",
            "Solicita preenchimento do destino ausente",
            tcp.worker is None,
            tcp.lbl_status.text(),
        )
        tcp.input_ip.setText("teste.invalid")
        tcp.input_port.setText("65536")
        tcp.start_trace()
        check(
            "TCP Path",
            "Impede porta fora do intervalo válido na interface",
            tcp.worker is None,
            "Rejeitada" if tcp.worker is None else "A tela aceitou 65536",
        )

        # Comparação dos servidores com dados artificiais da mesma região.
        loc = LocationInfo(
            "192.0.2.8", "Exemplo Telecom", "", "Marília", "SP", "Brazil", -22.0, -49.0, ""
        )

        def server(km, isp="Exemplo"):
            return ServerInfo(
                "https://teste.invalid/upload.php",
                -22.0,
                -49.0,
                "Teste",
                "Brazil",
                isp,
                str(km),
                "teste.invalid",
                km,
            )

        selector = ServerSelector()
        near = server(5, "Outro")
        ranked = selector.get_best_servers([near, *[server(i) for i in range(200, 601, 100)]], loc, 5)
        check(
            "Speed Test",
            "Preserva uma vaga para o servidor mais próximo mesmo com outro provedor",
            near in ranked,
            f"Distâncias selecionadas em km = {[s.distance for s in ranked]}",
        )
        loc_br = LocationService()._parse_location_data(
            "https://ipinfo.io/json", {"country": "BR", "loc": "-22,-49"}
        )
        xml = (
            b'<settings><servers><server id="1" name="Exemplo" lat="-22" lon="-49" '
            b'country="Brazil" cc="BR" sponsor="Exemplo" host="teste.invalid" '
            b'url="https://teste.invalid/upload.php"/></servers></settings>'
        )
        with patch("requests.get") as request:
            request.return_value.status_code = 200
            request.return_value.content = xml
            counts = [len(selector.fetch_servers(country, lambda: False)) for country in (loc, loc_br)]
        check(
            "Speed Test",
            "Brazil e BR encontram o mesmo servidor",
            counts == [1, 1],
            f"Brazil = {counts[0]} / BR = {counts[1]}",
        )
        check(
            "Speed Test",
            "Conversão decimal de 625 milhões de bytes em 10 s e de bits/s em Mbps",
            bytes_to_mbps(625_000_000, 10) == bps_to_mbps(500_000_000) == 500,
            f"{bytes_to_mbps(625_000_000, 10)} e {bps_to_mbps(500_000_000)} Mbps",
        )
        with patch("subprocess.Popen") as fake:
            fake.return_value.stdout.readline.side_effect = ["Request timed out."] * 4 + [""]
            fake.return_value.poll.return_value = 0
            lost, samples = PingService().execute_icmp_ping("teste.invalid", 4, lambda: False)
        check(
            "Speed Test",
            "Latência sem respostas fica indisponível",
            lost.avg_rtt is None,
            f"{lost.avg_rtt} ms / perda de {lost.packet_loss}%",
        )

        def exercise_speed(mode):
            # A biblioteca mantém o cálculo, o agendamento e os fluxos HTTP reais.
            # O transporte, a localização e o ping são simulados inteiramente em memória.
            simulated_errors = []

            class LocalTransport:
                def open(self, request):
                    if mode == "indisponivel":
                        simulated_errors.append(request.data is None)
                        raise OSError("Transporte de teste indisponível")
                    if mode == "parcial" and request.data is None and request.full_url.endswith(".0"):
                        simulated_errors.append(True)
                        raise OSError("A primeira das duas requisições de download falhou")
                    if request.data is not None:
                        while request.data.read(8192):
                            pass
                        return io.BytesIO(b"ok")
                    return io.BytesIO(b"x" * 32000)

            # Intervalo virtual de 1 ms para a mesma quantidade de solicitações.
            # Cada uma das duas respostas traz 32.000 bytes. Estes não são dados reais.
            from threading import current_thread

            owner = current_thread()
            elapsed = 0.0

            def virtual_clock():
                nonlocal elapsed
                if current_thread() is owner:
                    elapsed += 0.001
                return elapsed

            def configure(client):
                client.config.update(
                    client={},
                    sizes={"download": [100], "upload": [36000]},
                    counts={"download": 2, "upload": 2},
                    upload_max=2,
                    threads={"download": 2, "upload": 2},
                    length={"download": 5, "upload": 5},
                )

            def rtt(host, count, is_cancelled):
                if mode == "sem_icmp":
                    return PingResult(None, None, None, 100, count, 0), []
                return PingResult(10, 12, 11, 0, count, count), [10, 12] * (count // 2)

            worker = SpeedtestWorker()
            res, err = [], []
            worker.result.connect(res.append)
            worker.error.connect(err.append)
            with (
                patch.object(worker.location_service, "get_location", return_value=loc),
                patch.object(worker.server_selector, "fetch_servers", return_value=[near]),
                patch.object(worker.ping_service, "execute_icmp_ping", side_effect=rtt),
                patch.object(speedtest.Speedtest, "get_config", new=configure),
                patch.object(speedtest, "build_opener", return_value=LocalTransport()),
                patch.object(
                    speedtest, "timeit", SimpleNamespace(default_timer=virtual_clock, time=time)
                ),
            ):
                worker.run()
            if mode == "parcial" and simulated_errors != [True]:
                raise RuntimeError("Não foi possível reproduzir a falha parcial com esta biblioteca.")
            if mode == "indisponivel" and set(simulated_errors) != {True, False} and not err:
                raise RuntimeError("As duas fases do transporte simulado não foram exercitadas.")
            with closing(sqlite3.connect(sc.DB_FILE)) as conn:
                saved = conn.execute(
                    "SELECT download, upload, ping, jitter FROM speedtest_history ORDER BY id"
                ).fetchall()
            return res, err, saved

        ok, errors, saved = exercise_speed("normal")
        if not ok or errors:
            raise RuntimeError(f"Falha na preparação do motor de testes: {errors}")
        check(
            "Speed Test",
            "Com tempo virtual de 1 ms, os dados válidos produzem 512 e 576 Mbps",
            len(ok) == len(saved) == 1 and tuple(round(x, 2) for x in saved[0][:2]) == (512, 576),
            f"{ok[0]['download']} / {ok[0]['upload']}, {len(saved)} registro local",
        )
        check(
            "Speed Test",
            "Amostras de 10 e 12 ms alternadas produzem jitter de 2 ms",
            saved[0][3] == 2,
            f"{saved[0][3]} ms",
        )
        empty, failures, after = exercise_speed("indisponivel")
        check(
            "Speed Test",
            "Quando todas as transferências falham, não salvar uma medição válida",
            not empty and bool(failures) and len(after) == len(saved),
            f"{len(empty)} resultado, {len(failures)} erros, {len(after) - len(saved)} novo registro"
            + (f" ({empty[0]['download']} / {empty[0]['upload']})" if empty else ""),
        )
        no_icmp, _, _ = exercise_speed("sem_icmp")
        if no_icmp:
            no_data = no_icmp[0]
            check(
                "Speed Test",
                "Sem respostas de ping, jitter fica indisponível",
                no_data.get("jitter") == "—" and no_data.get("ping") == "—",
                str(no_data.get("jitter")),
            )
        else:
            check(
                "Speed Test",
                "Transferência válida permanece disponível sem ICMP",
                False,
                "Sem resultado",
            )
        speed = win.speedtest_view
        if empty:
            speed.populate_results(empty[0])
            check(
                "Speed Test",
                "A tela não confirma sucesso para zero bytes transferidos",
                "sucesso" not in speed.lbl_status.text().lower(),
                speed.lbl_status.text(),
            )
        else:
            check(
                "Speed Test",
                "A tela não confirma sucesso para zero bytes transferidos",
                bool(failures),
                "Nenhum resultado enviado",
            )
        speed.worker = Mock()
        speed.worker.isRunning.return_value = True
        speed.stop_test()
        check(
            "Speed Test",
            "Cancelar não chama espera bloqueante na interface",
            not speed.worker.wait.called,
            f"Chamadas a wait = {speed.worker.wait.call_count}",
        )
        speed.worker.isRunning.return_value = False
        speed.on_test_finished()
        win.btn_speedtest.click()
        win.resize(1024, 600)
        speed.populate_results(
            dict(
                ok[0],
                isp="Operadora de exemplo",
                server="Servidor de teste",
                location="Marília, Brazil",
                distance="12.30 km",
                ip="198.51.100.18",
                download="615.04 Mbps",
                upload="303.61 Mbps",
            )
        )
        win.show()
        app.processEvents()
        label = speed.lbl_info
        needed = label.sizeHint().width()
        check(
            "Speed Test",
            "Informações do servidor cabem em 1024 × 600",
            (label.wordWrap() and label.heightForWidth(label.width()) <= label.height())
            or needed <= label.width(),
            f"{needed} px solicitados / {label.width()} px disponíveis",
        )
        win.hide()

        settings = win.settings_view
        out = directory / "saida"
        out.mkdir()
        settings.input_export_path.setText(str(out))
        settings.spin_interval.setValue(60)
        settings._save_settings()
        settings._load_current_settings()
        check(
            "Configuração",
            "Atualiza os dois campos de preferência",
            settings.input_export_path.text() == str(out) and settings.spin_interval.value() == 60,
            f"Intervalo exibido de {settings.spin_interval.value()} s",
        )
        check(
            "Configuração",
            "A exportação usa a pasta selecionada",
            get_export_path("Ping", "txt").parent == out,
            "Pasta escolhida" if get_export_path("Ping", "txt").parent == out else "Outra pasta",
        )
        check(
            "Configuração",
            "Monitor em execução respeita o intervalo de 60 s",
            win.net_worker.interval == 60,
            f"{win.net_worker.interval} s",
        )
        headers, data = ["Rede", "Latência"], [["Marília", "9 ms"]]
        txt, csv_path, pdf = [out / ("prova." + ext) for ext in ["txt", "csv", "pdf"]]
        export_to_txt(str(txt), "Teste", headers, data)
        check(
            "Relatórios",
            "TXT preserva acentos e valor",
            all(s in txt.read_text(encoding="utf-8") for s in data[0]),
            "Texto lido após gravação",
        )
        export_to_csv(str(csv_path), headers, data)
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle, delimiter=";"))
        check(
            "Relatórios",
            "CSV preserva cabeçalho e dados",
            rows == [headers, *data],
            f"{len(rows)} linhas",
        )
        try:
            export_to_pdf(str(pdf), "Teste", headers, data)
            doc = pdf.read_bytes()
            check(
                "Relatórios",
                "PDF possui cabeçalho e marcador final",
                doc.startswith(b"%PDF") and b"%%EOF" in doc[-64:],
                f"{len(doc)} bytes",
            )
        except Exception as error:
            check("Relatórios", "PDF possui cabeçalho e marcador final", False, str(error))
        with patch("utils.helpers.datetime") as clock:
            clock.now.side_effect = [datetime(2026, 1, 1, 9, 0, 5), datetime(2026, 1, 1, 9, 0, 45)]
            first = get_export_path("Ping", "txt")
            second = get_export_path("Ping", "txt")
        check(
            "Relatórios",
            "Dois relatórios do mesmo tipo no mesmo minuto têm destinos distintos",
            first != second,
            f"{first.name} e {second.name}",
        )

        good_file = b"MZcdefghij" if ARTIFACT.endswith(".exe") else b"\x1f\x8b\x08defghij"
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        from utils import release_trust as trust

        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes_raw().hex()
        for tag, expected in [("v1.2.0", False), ("v1.3.0", False), ("v1.4.0", True)]:
            version = UpdateCheckerWorker("v1.3.0")
            reported = []
            version.update_found.connect(
                lambda asset, results=reported: results.append(asset is not None)
            )
            digest = hashlib.sha256(good_file).hexdigest()
            manifest = "".join(f"{digest}  {name}\n" for name in PACKAGES).encode("ascii")
            files = {name: (len(good_file), digest) for name in PACKAGES}
            signature = key.sign(trust.signed_bytes(tag, files))
            fake_release = {
                "tag_name": tag,
                "draft": False,
                "prerelease": False,
                "assets": [
                    {
                        "name": name,
                        "state": "uploaded",
                        "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
                        "size": len(payload),
                        "browser_download_url": f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}",
                    }
                    for name, payload in [
                        *((p, good_file) for p in PACKAGES),
                        (SUMS, manifest),
                        (trust.SIGNATURE, signature),
                    ]
                ],
            }
            with patch.object(trust, "PUBLIC_KEY_HEX", public), patch("requests.get") as get:
                get.side_effect = [
                    Mock(
                        status_code=200,
                        headers={},
                        is_redirect=False,
                        iter_content=Mock(return_value=[payload]),
                    )
                    for payload in (json.dumps(fake_release).encode(), manifest, signature)
                ]
                version.run()
            check(
                "Atualização",
                f"Instalada v1.3.0, {'aceitar' if expected else 'ignorar'} {tag}",
                reported == [expected],
                "Oferecida" if reported == [True] else "Sem oferta",
            )
        from dataclasses import replace

        asset = replace(newer_release("v1.3.0", fake_release), proof=(tuple(files.items()), signature))

        def download(payload):
            received, failed = [], []
            update = UpdateDownloaderWorker(asset, out)
            update.downloaded.connect(received.append)
            update.error.connect(failed.append)
            with patch.object(trust, "PUBLIC_KEY_HEX", public), patch.object(update, "_open") as stream:
                response = stream.return_value.__enter__.return_value
                response.headers = {}
                response.iter_content.return_value = [payload]
                update.run()
            return received, failed

        received, failed = download(b"abc")
        check(
            "Atualização",
            "Rejeita arquivo truncado de 3 dos 10 bytes declarados",
            bool(failed)
            and not received
            and not list(out.glob("*.part"))
            and not list(out.glob("*.exe")),
            "Concluído" if received else "Recusado",
        )
        partial, warn, after_partial = exercise_speed("parcial")
        check(
            "Speed Test",
            "Detecta ou sinaliza que uma de duas transferências de download falhou",
            bool(warn) and not partial and len(after_partial) == 2,
            f"Duração simulada fixa. Controle = {ok[0]['download']}, falha parcial = "
            + (partial[0]["download"] if partial else "sem resultado")
            + f", erros = {len(warn)}",
        )
        received, failed = download(good_file[:-1] + b"k")
        check(
            "Atualização",
            "Rejeita conteúdo alterado mesmo com tamanho correto",
            bool(failed)
            and not received
            and not list(out.glob("*.part"))
            and not list(out.glob("*.exe")),
            str(failed),
        )
        received, failed = download(good_file)
        check(
            "Atualização",
            "Confirma tamanho e SHA-256 antes de disponibilizar o arquivo",
            len(received) == 1
            and not failed
            and Path(received[0]).read_bytes() == good_file
            and not list(out.glob("*.part")),
            f"{len(received)} arquivo validado",
        )
        with closing(sqlite3.connect(sc.DB_FILE)) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(speedtest_history)")}
        check(
            "Privacidade",
            "Histórico novo sem IP, provedor do usuário ou coordenadas",
            not columns.intersection({"lat", "lon", "ip", "isp", "city"})
            and sc.DB_FILE.is_relative_to(directory / "profile"),
            sorted(columns),
        )
        speed.load_servers([near])
        speed.server.setCurrentIndex(1)
        speed.start_test()
        check(
            "Speed Test",
            "Seleção manual preserva o servidor escolhido",
            speed.worker.selected == near,
            speed.server.currentText(),
        )
        speed.show_error("Falha parcial")
        check(
            "Speed Test",
            "Identifica o resultado anterior após uma falha",
            speed.lbl_info.text().startswith("Último teste válido")
            and speed.lbl_status.text() == "Falha parcial",
            speed.lbl_info.text().splitlines()[0],
        )
        check(
            "Speed Test",
            "As duas fases informam unidades e número de requisições",
            ok[0]["details"].count("2 requisições") == 2 and "MB" in ok[0]["details"],
            ok[0]["details"],
        )
        settings.lookup_public.setChecked(False)
        settings._save_settings()
        with (
            patch.object(win.net_worker, "isInterruptionRequested", side_effect=[False, False, True]),
            patch.object(win.net_worker._refresh, "wait"),
            patch("requests.get") as request,
        ):
            win.net_worker.run()
        check(
            "Privacidade",
            "Desativar a consulta de IP evita novas requisições",
            not request.called and not win.net_worker.enabled,
            f"{request.call_count} consultas",
        )
        export_to_csv(str(csv_path), headers, [["=1+1", "9 ms"]])
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            protected = list(csv.reader(handle, delimiter=";"))[1][0]
        check(
            "Relatórios",
            "Neutraliza fórmulas em valores exportados para CSV",
            protected == "'=1+1",
            protected,
        )
        # Bloqueio antes da segunda requisição, sem acesso externo.
        downloader = UpdateDownloaderWorker(asset, out)
        with patch("requests.get") as get:
            get.return_value.is_redirect = True
            get.return_value.headers = {"Location": "https://example.invalid/arquivo"}
            rejected = False
            try:
                downloader._open()
            except ValueError:
                rejected = True
        check(
            "Atualização",
            "Recusa redirecionamentos para outros domínios",
            rejected and get.call_count == 1,
            f"{get.call_count} solicitação",
        )
        refused = False
        broken = dict(fake_release, assets=[dict(fake_release["assets"][0], digest="")])
        try:
            newer_release("v1.3.0", broken)
        except ValueError:
            refused = True
        check(
            "Atualização", "Recusa executável sem SHA-256", refused, "Recusado" if refused else "Aceito"
        )
        from workers.ip_worker import TrafficWorker

        traffic = TrafficWorker()
        samples = []
        traffic.sample.connect(samples.append)
        stats = [
            SimpleNamespace(bytes_recv=10, bytes_sent=5),
            SimpleNamespace(bytes_recv=2_000_010, bytes_sent=500_005),
            SimpleNamespace(bytes_recv=9_000_000, bytes_sent=1_000_000),
        ]
        with (
            patch(
                "workers.ip_worker.active_interface",
                side_effect=[
                    ("Ethernet", "192.0.2.2"),
                    ("Ethernet", "192.0.2.2"),
                    ("Wi-Fi", "192.0.2.3"),
                ],
            ),
            patch(
                "psutil.net_io_counters",
                side_effect=[{"Ethernet": stats[0]}, {"Ethernet": stats[1]}, {"Wi-Fi": stats[2]}],
            ),
            patch("workers.ip_worker.time.monotonic", side_effect=[1, 3, 4]),
            patch.object(traffic.stopping, "wait"),
            patch.object(traffic.stopping, "is_set", side_effect=[False, False, False, True]),
        ):
            traffic.run()
        check(
            "Dashboard",
            "Converte bytes em Mbps com o intervalo real e reinicia na troca de interface",
            samples[0]["down"] is None
            and samples[1]["down"] == 8
            and samples[1]["up"] == 2
            and samples[2]["down"] is None,
            [(v["down"], v["up"]) for v in samples],
        )
        # Simula um outlier de latência para não favorecer uma amostra isolada.
        worker = SpeedtestWorker()
        other = server(11)
        with (
            patch.object(worker.server_selector, "fetch_servers", return_value=[near, other]),
            patch.object(
                worker.ping_service,
                "execute_icmp_ping",
                side_effect=[(None, [7, 22, 23]), (None, [10, 11, 12])],
            ),
        ):
            chosen = worker._choose(loc)
        check(
            "Speed Test",
            "O modo automático decide pela mediana das respostas dos candidatos",
            chosen == other,
            f"ID {chosen.server_id}",
        )
        win.close()
        splash.close()
        app.processEvents()
        if quiet.called:
            raise RuntimeError("O projeto tentou sair do ambiente simulado. Confirme a versão.")
    return results


def main_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pasta", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = args.pasta.resolve()
    logging.disable(logging.CRITICAL)
    try:
        with tempfile.TemporaryDirectory(prefix="suite-qa-") as local, chdir(local):
            directory = Path(local).resolve()
            prepare(root, directory)
            try:
                rows = audit(directory)
            finally:
                logging.shutdown()
    except Exception as error:
        import traceback

        traceback.print_exc()
        print(f"Verificação interrompida. {type(error).__name__} - {error}", file=sys.stderr)
        return 2
    passed = sum(r["ok"] for r in rows)
    if args.json:
        print(json.dumps(rows, ensure_ascii=True, indent=2))
    else:
        for r in rows:
            print(
                f"{r['id']:02}  {'OK' if r['ok'] else 'REVER'}  {r['area']}  {r['criterio']}  |  {r['observado']}"
            )
        print(
            f"{passed} critérios atendidos, {len(rows) - passed} divergências em {len(rows)} verificações."
        )
    return int(passed != len(rows))


if __name__ == "__main__":
    sys.exit(main_cli())
