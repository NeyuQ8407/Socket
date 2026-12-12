
import socket
import threading

def handle_client(conn, addr):
    print(f"Client {addr} da ket noi")

    while True:
        data = conn.recv(1024)

        if not data:
            break

        message = data.decode()
        print(f"Client {addr}: {message}")

        conn.sendall(data)

    conn.close()
    print(f"Client {addr} da ngat ket noi")


server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

server.bind(("127.0.0.1", 5000))

server.listen()

print("Server dang cho ket noi...")

while True:
    conn, addr = server.accept()

    t = threading.Thread(
        target=handle_client,
        args=(conn, addr)
    )

    t.start()
