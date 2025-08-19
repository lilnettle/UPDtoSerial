#!/usr/bin/env python3
"""
Найшвидший UDP-Serial міст для CRSF 420000 baud @ 156Hz
Мінімальна латентність, без зайвих функцій
"""
import socket
import serial
import select
import time
import os

# Real-time пріоритет
try:
    os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(99))
    os.sched_setaffinity(0, {3})  # CPU core 3
except:
    pass

# Конфігурація
UDP_HOST = '192.168.0.100'
UDP_PORT = 5000
SERIAL_PORT = '/dev/ttyUSB0'
BAUDRATE = 420000

print(f"🚀 Starting fastest bridge: {SERIAL_PORT} @ {BAUDRATE} ↔ UDP {UDP_HOST}:{UDP_PORT}")

# Налаштування Serial (мінімальні буфери)
ser = serial.Serial(
    port=SERIAL_PORT,
    baudrate=BAUDRATE,
    bytesize=8,
    parity='N',
    stopbits=1,
    timeout=0,
    write_timeout=0,
    xonxoff=False,
    rtscts=False,
    dsrdtr=False,
    exclusive=True
)

# Низькорівневі оптимізації USB latency
try:
    with open(f'/sys/class/tty/{os.path.basename(SERIAL_PORT)}/device/latency_timer', 'w') as f:
        f.write('1')
except:
    pass

# Налаштування UDP (мінімальні буфери)
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
udp.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 2048)
udp.setsockopt(socket.SOL_SOCKET, socket.SO_PRIORITY, 7)
udp.bind((UDP_HOST, UDP_PORT))
udp.setblocking(False)

print("⚡ Bridge active - Press Ctrl+C to stop")

# Швидкі змінні (попередньо створені)
client_addr = None
udp_list = [udp]
empty_list = []

try:
    while True:
        # UDP → Serial (zero timeout select)
        ready = select.select(udp_list, empty_list, empty_list, 0)
        if ready[0]:
            data, addr = udp.recvfrom(64)  # CRSF packet size
            if data:
                client_addr = addr
                ser.write(data)
                ser.flush()  # Критично для латентності!
        
        # Serial → UDP (прямий read)
        if ser.in_waiting > 0:
            data = ser.read_all()
            if data and client_addr:
                udp.sendto(data, client_addr)
        
        # Мікрозатримка для 156Hz (6400μs період)
        time.sleep(0.0001)  # 100μs

except KeyboardInterrupt:
    print("\n🛑 Stopping...")
finally:
    ser.close()
    udp.close()
    print("✅ Stopped")