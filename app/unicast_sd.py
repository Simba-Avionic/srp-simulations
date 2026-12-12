import asyncio
import socket
import time

from loguru import logger
from someipy._internal.someip_sd_header import SdEntryType, SomeIpSdHeader
from someipy._internal.utils import DatagramAdapter, create_rcv_multicast_socket, create_udp_socket
from someipy.service_discovery import ServiceDiscoveryProtocol

PEER_TIMEOUT_S = 10.0


async def open_service_discovery(multicast_ip, sd_port, local_ip, multicast=True):
    loop = asyncio.get_running_loop()
    sd = ServiceDiscoveryProtocol(multicast_ip, local_ip, sd_port)
    sd.unicast_transport, _ = await loop.create_datagram_endpoint(
        lambda: DatagramAdapter(target=sd), sock=create_udp_socket(local_ip, sd_port)
    )
    if multicast:
        sd.mcast_transport, _ = await loop.create_datagram_endpoint(
            lambda: DatagramAdapter(target=sd),
            sock=create_rcv_multicast_socket(multicast_ip, sd_port, local_ip),
        )
        sock = sd.unicast_transport.get_extra_info("socket")
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_ip))
    return sd


def offer_to_finders(sd):
    finders = {}
    receive, send_multicast = sd.datagram_received, sd.send_multicast

    def received(data, addr):
        try:
            entries = SomeIpSdHeader.from_buffer(data).service_entries
        except Exception:
            entries = []
        if any(entry.sd_entry.type == SdEntryType.FIND_SERVICE for entry in entries):
            if addr[0] not in finders:
                logger.info(f"Unicast SD peer {addr[0]}")
            finders[addr[0]] = time.monotonic()
        receive(data, (addr[0], sd.sd_port))

    def send_offer(buffer):
        if sd.mcast_transport is not None:
            send_multicast(buffer)
        for ip, seen in finders.items():
            if time.monotonic() - seen < PEER_TIMEOUT_S:
                sd.unicast_transport.sendto(buffer, (ip, sd.sd_port))

    sd.datagram_received = received
    sd.send_multicast = send_offer
