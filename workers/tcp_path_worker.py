# workers/tcp_path_worker.py
import socket
from PySide6.QtCore import QThread, Signal

class TCPPathWorker(QThread):
    progress = Signal(int, str, str) # ttl, hop_ip, status
    finished = Signal()
    error = Signal(str)

    def __init__(self, target_host: str, target_port: int, max_hops: int = 30):
        super().__init__()
        self.target_host = target_host
        self.target_port = target_port
        self.max_hops = max_hops
        self._is_running = True

    def run(self):
        try:
            dest_ip = socket.gethostbyname(self.target_host)
        except socket.gaierror:
            self.error.emit(f"Não foi possível resolver o host {self.target_host}")
            self.finished.emit()
            return

        # Para capturar pacotes puros no Windows, precisamos do IP local da máquina
        try:
            local_ip = socket.gethostbyname(socket.gethostname())
        except:
            local_ip = "0.0.0.0"

        for ttl in range(1, self.max_hops + 1):
            if not self._is_running:
                break
            
            # 1. Socket Emissor (TCP) - Controlamos o "Tempo de Vida" (TTL)
            sender = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sender.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
            sender.settimeout(1.0)
            
            # 2. Socket Receptor (ICMP RAW) - Ouve os roteadores devolvendo erros
            try:
                receiver = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
                receiver.bind((local_ip, 0))
                receiver.settimeout(1.5)
                # Força o Windows a escutar todo o tráfego de rede para achar a resposta
                receiver.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
            except PermissionError:
                self.error.emit("Acesso Negado!\n\nO mapeamento avançado de pacotes TCP requer permissões de nível de sistema.\n\nFeche o VSCode (ou o aplicativo) e abra-o novamente como Administrador.")
                self.finished.emit()
                return
            except Exception as e:
                self.error.emit(f"Erro ao criar receptor: {str(e)}")
                self.finished.emit()
                return

            hop_ip = "* * *"
            status = "Bloqueio Invisível / Tempo Esgotado"
            reached_dest = False

            try:
                # Dispara o pacote TCP rumo ao destino final
                result = sender.connect_ex((dest_ip, self.target_port))
                
                if result == 0:
                    hop_ip = dest_ip
                    status = "✅ Porta Aberta (Destino Alcançado)"
                    reached_dest = True
                else:
                    # Se não chegou no destino, ouve qual roteador derrubou o pacote
                    try:
                        data, addr = receiver.recvfrom(512)
                        hop_ip = addr[0]
                        status = "Salto em Trânsito (Pacote passou)"
                        
                        if hop_ip == dest_ip:
                            status = "❌ Porta Fechada no Destino"
                            reached_dest = True
                    except socket.timeout:
                        pass
            except Exception:
                pass
            finally:
                # Desliga a escuta e fecha as conexões do salto
                try:
                    receiver.ioctl(socket.SIO_RCVALL, socket.RCVALL_OFF)
                except:
                    pass
                receiver.close()
                sender.close()

            # Avisa a tela sobre o que descobrimos
            self.progress.emit(ttl, hop_ip, status)

            # Se chegou no destino (aberto ou fechado), para o rastreamento
            if reached_dest:
                break
                
        self.finished.emit()

    def stop(self):
        self._is_running = False