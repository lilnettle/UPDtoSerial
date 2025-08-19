#!/usr/bin/env python3
import socket
import serial
import threading
import time
import logging

# Налаштування логування
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class UDPSerialBridge:
    def __init__(self, 
                 udp_host='192.168.0.100', 
                 udp_port=5000,
                 serial_port='/dev/ttyUSB0', 
                 baudrate=420000,
                 timeout=1.0):
        
        self.udp_host = udp_host
        self.udp_port = udp_port
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.timeout = timeout
        
        self.running = False
        self.serial_conn = None
        self.udp_socket = None
        self.client_address = None
        
    def setup_serial(self):
        """Налаштування Serial підключення"""
        try:
            self.serial_conn = serial.Serial(
                port=self.serial_port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=self.timeout,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False
            )
            logger.info(f"Serial port {self.serial_port} opened at {self.baudrate} baud")
            return True
        except Exception as e:
            logger.error(f"Error opening serial port: {e}")
            return False
    
    def setup_udp(self):
        """Налаштування UDP сокету"""
        try:
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.udp_socket.bind((self.udp_host, self.udp_port))
            self.udp_socket.settimeout(1.0)  # Non-blocking з таймаутом
            logger.info(f"UDP server listening on {self.udp_host}:{self.udp_port}")
            return True
        except Exception as e:
            logger.error(f"Error setting up UDP socket: {e}")
            return False
    
    def udp_to_serial_handler(self):
        """Обробка UDP -> Serial"""
        while self.running:
            try:
                data, addr = self.udp_socket.recvfrom(1024)
                if data:
                    # Запам'ятовуємо адресу клієнта для відповіді
                    self.client_address = addr
                    
                    # Відправляємо дані в Serial
                    self.serial_conn.write(data)
                    self.serial_conn.flush()
                    
                    logger.info(f"UDP -> Serial: {len(data)} bytes from {addr}")
                    
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    logger.error(f"Error in UDP->Serial handler: {e}")
    
    def serial_to_udp_handler(self):
        """Обробка Serial -> UDP"""
        while self.running:
            try:
                if self.serial_conn.in_waiting > 0:
                    data = self.serial_conn.read(self.serial_conn.in_waiting)
                    
                    if data and self.client_address:
                        # Відправляємо відповідь назад клієнту
                        self.udp_socket.sendto(data, self.client_address)
                        logger.info(f"Serial -> UDP: {len(data)} bytes to {self.client_address}")
                
                time.sleep(0.01)  # Невелика затримка
                
            except Exception as e:
                if self.running:
                    logger.error(f"Error in Serial->UDP handler: {e}")
    
    def start(self):
        """Запуск мосту"""
        logger.info("Starting UDP-Serial Bridge...")
        
        if not self.setup_serial():
            return False
            
        if not self.setup_udp():
            self.serial_conn.close()
            return False
        
        self.running = True
        
        # Запускаємо потоки
        self.udp_thread = threading.Thread(target=self.udp_to_serial_handler, daemon=True)
        self.serial_thread = threading.Thread(target=self.serial_to_udp_handler, daemon=True)
        
        self.udp_thread.start()
        self.serial_thread.start()
        
        logger.info("Bridge started successfully")
        return True
    
    def stop(self):
        """Зупинка мосту"""
        logger.info("Stopping UDP-Serial Bridge...")
        self.running = False
        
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
                while self.running:
                    time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received interrupt signal")
        finally:
            self.stop()

def main():
    # Налаштування
    bridge = UDPSerialBridge(
        udp_host='192.168.0.100',
        udp_port=5000,
        serial_port='/dev/ttyS3',
        baudrate=420000
    )
    
    # Запуск
    bridge.run_forever()

if __name__ == "__main__":
    main()