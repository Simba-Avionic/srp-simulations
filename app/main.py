import argparse
import asyncio
import ipaddress
import json
import logging
import socket
import struct
import sys
from contextlib import asynccontextmanager

from loguru import logger
from someipy.logging import set_someipy_log_level

from app import settings
from app.boards import Board, Codec, load_definitions
from app.unicast_sd import offer_to_finders, open_service_discovery

DEFINITIONS, STRUCTS = load_definitions(settings.definitions_dir())
SERVICES = {name: body for name, body in DEFINITIONS}


def resolve_ip(value):
    try:
        return str(ipaddress.IPv4Address(value))
    except ValueError:
        pass
    try:
        import fcntl

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            info = fcntl.ioctl(sock.fileno(), 0x8915, struct.pack("256s", value[:15].encode()))
        return socket.inet_ntoa(info[20:24])
    except (ImportError, OSError):
        pass
    try:
        return socket.gethostbyname(value)
    except OSError:
        raise SystemExit(f"{value!r} is not an IPv4 address, interface or known host")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Simulate the boards and play input.json.")
    parser.add_argument("--interface-ip", help="IP or interface to serve on (config.json INTERFACE_IP)")
    parser.add_argument("--advertised-ip", help="public IP to offer when behind NAT (ADVERTISED_IP)")
    parser.add_argument("--no-multicast", action="store_true", help="unicast discovery only")
    parser.add_argument("--input", default="input.json", help="events to play (default input.json)")
    parser.add_argument("--loop", action="store_true", help="replay the input forever")
    parser.add_argument(
        "--services", nargs="+", metavar="NAME", help=f"offer only these ({', '.join(SERVICES)})"
    )
    return parser.parse_args(argv)


def apply_args(args):
    if args.interface_ip:
        settings.INTERFACE_IP = args.interface_ip
    settings.INTERFACE_IP = resolve_ip(settings.INTERFACE_IP)
    if args.advertised_ip:
        settings.ADVERTISED_IP = args.advertised_ip
    if settings.ADVERTISED_IP:
        settings.ADVERTISED_IP = resolve_ip(settings.ADVERTISED_IP)
    if args.no_multicast:
        settings.MULTICAST = False
    unknown = set(args.services or ()) - set(SERVICES)
    if unknown:
        raise SystemExit(f"Unknown service {', '.join(sorted(unknown))} (known: {', '.join(SERVICES)})")


@asynccontextmanager
async def lifespan(services):
    sd = await open_service_discovery(
        settings.MULTICAST_GROUP, settings.SD_PORT, settings.INTERFACE_IP, settings.MULTICAST
    )
    offer_to_finders(sd)
    multicast = settings.MULTICAST_GROUP if settings.MULTICAST else "off"
    logger.info(f"SD on {settings.INTERFACE_IP}:{settings.SD_PORT}, multicast {multicast}")
    codec = Codec(STRUCTS)
    boards = {
        name: Board(name, body, port, codec, sd)
        for port, (name, body) in enumerate(DEFINITIONS, start=settings.FIRST_PORT)
        if name in services
    }
    try:
        for board in boards.values():
            await board.start()
        yield boards
    finally:
        logger.info("Shutting down all services...")
        for board in boards.values():
            if board.instance:
                await board.stop()
        sd.close()
        logger.info("Service discovery shutdown complete.")


def load_events(json_path, services):
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    events = []
    for service_name, entries in data.items():
        if service_name not in SERVICES:
            logger.warning(f"{json_path}: unknown service {service_name!r}, skipped (known: {', '.join(SERVICES)})")
            continue
        if service_name not in services:
            logger.warning(f"{json_path}: {service_name} is not offered (--services), skipped")
            continue
        events_of = SERVICES[service_name].get("events", {})
        names = {name.lower(): name for name in events_of}
        for entry in entries:
            event = names.get(entry["event"].strip().lower())
            if event is None:
                logger.warning(
                    f"{json_path}: {service_name} has no event {entry['event']!r}, skipped "
                    f"(events: {', '.join(events_of) or 'none'})"
                )
                continue
            events.append((float(entry["seconds_after_start"]), service_name, event, entry["value"]))
    return sorted(events, key=lambda e: e[0])


async def run_events(managers, events, loop_forever):
    if not events:
        logger.warning("No events to send")
        return
    while True:
        start = asyncio.get_running_loop().time()
        for at, service_name, event, value in events:
            await asyncio.sleep(max(0.0, at - (asyncio.get_running_loop().time() - start)))
            try:
                managers[service_name].send(event, value)
            except Exception as error:
                logger.error(f"{service_name}.{event} <- {value!r} failed: {error}")
        if not loop_forever:
            return
        await asyncio.sleep(1.0)


async def main(argv=None):
    args = parse_args(argv)
    apply_args(args)
    services = args.services or list(SERVICES)
    try:
        events = load_events(args.input, services)
    except FileNotFoundError:
        logger.warning(f"JSON file '{args.input}' not found. No events will be sent.")
        events = []
    except json.JSONDecodeError as e:
        raise SystemExit(f"Error parsing JSON file '{args.input}': {e}")
    set_someipy_log_level(logging.WARNING)
    async with lifespan(services) as managers:
        await run_events(managers, events, args.loop)
        logger.info("All events dispatched. Simulation running. Press Ctrl+C to stop.")
        await asyncio.Event().wait()


if __name__ == "__main__":
    logger.add("srp-simulations.log", rotation="5 MB")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Simulation stopped by user.")
    except OSError as error:
        sys.exit(f"error: {error} (is the IP on this machine and the port free?)")
