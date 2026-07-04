import webview
import threading
import time
import sys
import os
import importlib.util

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_PORT = 5000

def get_resource_path(relative_path):
    if getattr(sys, 'frozen', False):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(BASE_DIR, relative_path)

def start_server():
    spec = importlib.util.spec_from_file_location("server", get_resource_path('server.py'))
    server_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server_mod)
    server_mod.run_server(SERVER_PORT)

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return '127.0.0.1'

if __name__ == '__main__':
    import socket
    t = threading.Thread(target=start_server, daemon=True)
    t.start()
    time.sleep(2)

    ip = get_local_ip()
    print("+------------------------------------+")
    print("| OZEL UYGULAMAM basladi!            |")
    print("|                                    |")
    print(f"| PC'de ac: http://localhost:{SERVER_PORT}   |")
    if ip != '127.0.0.1':
        print(f"| Telede ac: http://{ip}:{SERVER_PORT} |")
    print("|                                    |")
    print("| Telefonda 'Ana Ekrana Ekle' yap    |")
    print("+------------------------------------+")

    window = webview.create_window(
        title='Ozel Uygulamam - Asrin & Azra',
        url=f'http://127.0.0.1:{SERVER_PORT}',
        width=460,
        height=780,
        resizable=True,
        min_size=(380, 600),
        text_select=False,
    )
    webview.start(debug=False, http_server=False)
