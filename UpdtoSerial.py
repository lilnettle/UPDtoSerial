#!/usr/bin/env python3
import socket
import serial
import threading
import time
import logging
import select
from collections import deque
import struct

# Налаштування логування
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class HighFrequencyUDPSerialBridge:
    def __init__(self, 
                 udp_host='192.168.0.100', 
                 udp_port=5000,
                 serial_port='/dev/ttyUSB0', 
                 baudrate=420000,
                 buffer_size=8192):
        
        self.udp_host = udp_host
        self.udp_port = udp_port
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.buffer_size = buffer_size
        
        self.running = False
        self.serial_conn = None
        self.udp_socket = None
        
        # Буферизація для високої частоти
        self.tx_queue = deque(maxlen=1000)  # Обмежений буфер
        self.rx_queue = deque(maxlen=1000)
        
        # Статистика
        self.stats = {
            'udp_packets_rx': 0,
            'udp_packets_tx': 0,
            'serial_bytes_rx': 0,
            'serial_bytes_tx': 0,
            'start_time': time.time(),
            'last_stats_time': time.time()
        }
        
        # Клієнтські адреси для broadcast
        self.clients = set()
        
    def setup_serial(self):
        """Налаштування Serial з оптимізацією для високої швидкості"""
        try:
            self.serial_conn = serial.Serial(
                port=self.serial_port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0,  # Non-blocking
                write_timeout=0,  # Non-blocking write
                xonxoff=False,
                rtscts=False,
                dsrdtr=False
            )
            
            # Збільшуємо буфери для високої швидкості
            if hasattr(self.serial_conn, 'set_buffer_size'):
                self.serial_conn.set_buffer_size(rx_size=self.buffer_size, tx_size=self.buffer_size)
            
            logger.info(f"Serial port {self.serial_port} opened at {self.baudrate} baud")
            return True
        except Exception as e:
            logger.error(f"Error opening serial port: {e}")
            return False
    
    def setup_udp(self):
        """Налаштування UDP з оптимізацією"""
        try:
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            
            # Збільшуємо буфери сокету для високої частоти
            self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, self.buffer_size * 4)
            self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.buffer_size * 4)
            
            self.udp_socket.bind((self.udp_host, self.udp_port))
            self.udp_socket.setblocking(False)  # Non-blocking
            
            logger.info(f"UDP server listening on {self.udp_host}:{self.udp_port}")
            return True
        except Exception as e:
            logger.error(f"Error setting up UDP socket: {e}")
            return False
    
    def udp_receiver_thread(self):
        """Високошвидкісний UDP приймач"""
        while self.running:
            try:
                # Використовуємо select для non-blocking операцій
                ready = select.select([self.udp_socket], [], [], 0.001)  # 1ms timeout
                
                if ready[0]:
                    data, addr = self.udp_socket.recvfrom(1024)
                    if data:
                        self.clients.add(addr)  # Запам'ятовуємо клієнта
                        self.tx_queue.append(data)
                        self.stats['udp_packets_rx'] += 1
                        
            except socket.error:
                continue
            except Exception as e:
                if self.running:
                    logger.error(f"Error in UDP receiver: {e}")
    
    def serial_transmitter_thread(self):
        """Високошвидкісна передача в Serial"""
        while self.running:
            try:
                if self.tx_queue:
                    data = self.tx_queue.popleft()
                    bytes_written = self.serial_conn.write(data)
                    if bytes_written:
                        self.serial_conn.flush()
                        self.stats['serial_bytes_tx'] += bytes_written
                else:
                    time.sleep(0.0001)  # 0.1ms якщо немає даних
                    
            except Exception as e:
                if self.running:
                    logger.error(f"Error in serial transmitter: {e}")
    
    def serial_receiver_thread(self):
        """Високошвидкісний Serial приймач"""
        while self.running:
            try:
                if self.serial_conn.in_waiting > 0:
                    data = self.serial_conn.read(self.serial_conn.in_waiting)
                    if data:
                        self.rx_queue.append(data)
                        self.stats['serial_bytes_rx'] += len(data)
                else:
                    time.sleep(0.0001)  # 0.1ms якщо немає даних
                    
            except Exception as e:
                if self.running:
                    logger.error(f"Error in serial receiver: {e}")
    
    def udp_transmitter_thread(self):
        """Високошвидкісна передача UDP (broadcast до всіх клієнтів)"""
        while self.running:
            try:
                if self.rx_queue and self.clients:
                    data = self.rx_queue.popleft()
                    
                    # Broadcast до всіх підключених клієнтів
                    for client_addr in list(self.clients):
                        try:
                            self.udp_socket.sendto(data, client_addr)
                            self.stats['udp_packets_tx'] += 1
                        except socket.error:
                            # Видаляємо недоступних клієнтів
                            self.clients.discard(client_addr)
                else:
                    time.sleep(0.0001)  # 0.1ms якщо немає даних
                    
            except Exception as e:
                if self.running:
                    logger.error(f"Error in UDP transmitter: {e}")
    
    def stats_thread(self):
        """Виведення статистики кожні 10 секунд"""
        while self.running:
            time.sleep(10)
            if self.running:
                current_time = time.time()
                uptime = current_time - self.stats['start_time']
                
                # Розрахунок частоти
                time_delta = current_time - self.stats['last_stats_time']
                if time_delta > 0:
                    udp_rx_rate = self.stats['udp_packets_rx'] / uptime
                    serial_tx_rate = self.stats['serial_bytes_tx'] / uptime
                    
                    logger.info(
                        f"📊 Stats (uptime: {uptime:.1f}s): "
                        f"UDP RX: {udp_rx_rate:.1f} Hz, {self.stats['udp_packets_rx']} pkts | "
                        f"Serial TX: {serial_tx_rate:.1f} B/s, {self.stats['serial_bytes_tx']} bytes | "
                        f"Clients: {len(self.clients)} | "
                        f"Queue sizes: TX:{len(self.tx_queue)}, RX:{len(self.rx_queue)}"
                    )
                
                self.stats['last_stats_time'] = current_time
    
    def start(self):
        """Запуск мосту"""
        logger.info("Starting High-Frequency UDP-Serial Bridge...")
        
        if not self.setup_serial():
            return False
            
        if not self.setup_udp():
            self.serial_conn.close()
            return False
        
        self.running = True
        
        # Запускаємо всі потоки з високим пріоритетом
        self.threads = [
            threading.Thread(target=self.udp_receiver_thread, daemon=True, name="UDPReceiver"),
            threading.Thread(target=self.serial_transmitter_thread, daemon=True, name="SerialTX"),
            threading.Thread(target=self.serial_receiver_thread, daemon=True, name="SerialRX"),
            threading.Thread(target=self.udp_transmitter_thread, daemon=True, name="UDPTX"),
            threading.Thread(target=self.stats_thread, daemon=True, name="Stats")
        ]
        
        for thread in self.threads:
            thread.start()
        
        logger.info("High-frequency bridge started successfully")
        return True
    
    def stop(self):
        """Зупинка мосту"""
        logger.info("Stopping UDP-Serial Bridge...")
        self.running = False
        
        # Чекаємо завершення потоків
        for thread in self.threads:
            thread.join(timeout=1.0)
        
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
            
        if self.udp_socket:
            self.udp_socket.close()
        
        logger.info("Bridge stopped")
    
    def run_forever(self):
        """Запуск з обробкою сигналів"""
        try:
            if self.start():
                logger.info("Press Ctrl+C to stop...")
                logger.info("Optimized for ~156 Hz CRSF frequency")
                while self.running:
                    time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received interrupt signal")
        finally:
            self.stop()

def main():
    # Налаштування для високої частоти CRSF (~156 Hz)
    bridge = HighFrequencyUDPSerialBridge(
        udp_host='192.168.0.100',
        udp_port=5000,
        serial_port='/dev/USB0',
        baudrate=420000,
        buffer_size=16384  # Більший буфер для високої частоти
    )
    
    # Запуск
    bridge.run_forever()

if __name__ == "__main__":
    main()