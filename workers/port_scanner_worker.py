# workers/port_scanner_worker.py
import socket
import concurrent.futures
from PySide6.QtCore import QThread, Signal

# Dicionário de portas comuns para enriquecer o relatório
COMMON_PORTS = {
    20: "FTP (Dados)", 21: "FTP (Controle)", 22: "SSH", 23: "Telnet",
    25: "SMTP", 53: "DNS", 80: "HTTP", 110: "POP3", 143: "IMAP",
    443: "HTTPS", 445: "SMB / Windows Share", 1433: "SQL Server", 
    1521: "Oracle DB", 3306: "MySQL", 3389: "RDP (Área de Trabalho Remota)",
    5432: "PostgreSQL", 5900: "VNC", 8080: "HTTP-Proxy / Alternativo"
}

class PortScannerWorker(QThread):
    """Worker para realizar testes TCP Socket em portas específicas ou varreduras globais."""
    progress = Signal(int)
    single_result = Signal(dict)
    scan_result = Signal(list)
    error = Signal(str)
    finished = Signal()

    def __init__(self, target_ip: str, target_port: int = None, scan_all: bool = False):
        super().__init__()
        self.raw_target = target_ip.strip()
        self.target_port = target_port
        self.scan_all = scan_all
        self._is_running = True

    def _get_local_machine_ip(self) -> str:
        """Identifica o IP local real da máquina caso o campo de IP esteja vazio."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
        except Exception:
            try:
                return socket.gethostbyname(socket.gethostname())
            except Exception:
                return "127.0.0.1"

    def _check_port(self, ip: str, port: int) -> dict:
        """Tenta abrir um Socket TCP na porta desejada e analisa o motivo do bloqueio."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.0)  # Timeout rápido de 1 segundo
        
        try:
            result = sock.connect_ex((ip, port))
            if result == 0:
                status = "Liberada"
                details = "Conexão TCP estabelecida com sucesso."
            elif result == 10061: # WSAECONNREFUSED (Recusada ativamente)
                status = "Fechada"
                details = "O destino recusou ativamente (Não há serviço rodando, mas a rede/firewall permitiu a chegada)."
            elif result in (10060, 11, 10065): # Timeout ou Host Inalcançável
                status = "Filtrada / Bloqueada"
                details = "Esgotado o tempo limite (Timeout). Um Firewall ou Roteador bloqueou/dropou os pacotes silenciosamente."
            else:
                status = "Erro/Bloqueada"
                details = f"Conexão falhou com o código de erro OS: {result}"
        except Exception as e:
            status = "Erro"
            details = str(e)
        finally:
            sock.close()
        
        service = COMMON_PORTS.get(port, "Serviço Desconhecido")
        return {"port": port, "service": service, "status": status, "details": details}

    def run(self) -> None:
        try:
            # Se o usuário não digitou nada no IP, pega o IP local da máquina automaticamente
            if not self.raw_target:
                target_ip = self._get_local_machine_ip()
            else:
                # Resolve URL para IP caso o usuário digite "google.com" por exemplo
                try:
                    target_ip = socket.gethostbyname(self.raw_target)
                except socket.gaierror:
                    self.error.emit(f"Não foi possível resolver o endereço: {self.raw_target}")
                    return

            if not self.scan_all and self.target_port:
                # MODO 1: Teste de Porta Única
                res = self._check_port(target_ip, self.target_port)
                res["resolved_ip"] = target_ip
                self.single_result.emit(res)
            else:
                # MODO 2: Varredura em Massa (Portas Comuns + Range 1 a 1024)
                open_ports = []
                ports_to_scan = list(dict.fromkeys(list(COMMON_PORTS.keys()) + list(range(1, 1025))))
                
                total = len(ports_to_scan)
                scanned = 0

                # 50 threads simultâneas para escaneamento ultrarrápido
                with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
                    future_to_port = {executor.submit(self._check_port, target_ip, p): p for p in ports_to_scan}
                    
                    for future in concurrent.futures.as_completed(future_to_port):
                        if not self._is_running:
                            break
                        
                        res = future.result()
                        if res["status"] == "Liberada":
                            open_ports.append(res)
                        
                        scanned += 1
                        self.progress.emit(int((scanned / total) * 100))

                open_ports.sort(key=lambda x: x["port"])
                self.scan_result.emit(open_ports)
                
        except Exception as e:
            self.error.emit(f"Falha na execução: {str(e)}")
        finally:
            self.finished.emit()

    def stop(self) -> None:
        self._is_running = False