import ipaddress
import json
import struct

from loguru import logger
from someipy import (
    EventGroup,
    MethodResult,
    ReturnCode,
    ServiceBuilder,
    TransportLayerProtocol,
    construct_server_service_instance,
)
from someipy.service import Method

from app import settings

FORMATS = {
    "bool": "?",
    "uint8": "B",
    "uint16": "H",
    "uint32": "I",
    "uint64": "Q",
    "int8": "b",
    "int16": "h",
    "int32": "i",
    "int64": "q",
    "float32": "f",
    "float64": "d",
}
CASTS = {"?": bool, "f": float, "d": float}


def short(type_name):
    return type_name.rsplit(".", 1)[-1]


def load_definitions(root):
    services, structs = [], {}
    for path in sorted(root.rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        structs.update(document.get("data_structure", {}))
        services += document.get("someip", {}).items()
    return sorted(services, key=lambda item: item[1]["service_id"]), structs


class Codec:

    def __init__(self, structs):
        self.structs = {n: {f: short(t) for f, t in fields.items()} for n, fields in structs.items()}

    def _layout(self, type_name):
        fields = self.structs.get(type_name)
        types = fields.values() if fields else [] if type_name == "void" else [type_name]
        return fields, struct.Struct("<" + "".join(FORMATS[t] for t in types))

    def encode(self, type_name, value):
        fields, layout = self._layout(type_name)
        values = [value[f] for f in fields] if fields else [] if type_name == "void" else [value]
        return layout.pack(*(CASTS.get(fmt, int)(v) for fmt, v in zip(layout.format[1:], values)))

    def decode(self, type_name, payload):
        fields, layout = self._layout(type_name)
        values = layout.unpack_from(payload)
        return dict(zip(fields, values)) if fields else values[0] if values else None


def payload_type(entry, direction):
    data = entry.get("data_structure", {}).get(direction)
    return short(data["type"]) if data else "void"


class Board:

    def __init__(self, name, body, port, codec, sd):
        self.name, self.port, self.codec, self.sd = name, port, codec, sd
        self.service_id = body["service_id"]
        events = body.get("events", {}).items()
        self.events = {n: (e["id"], payload_type(e, "out")) for n, e in events}
        self.event_group_id = min((i for i, _ in self.events.values()), default=None)
        self.builder = ServiceBuilder().with_service_id(self.service_id)
        self.builder = self.builder.with_major_version(body.get("major_version", 1))
        self.builder = self.builder.with_minor_version(body.get("minor_version", 0))
        for method, entry in body.get("methods", {}).items():
            handler = self._handler(method, payload_type(entry, "in"), payload_type(entry, "out"))
            self.builder = self.builder.with_method(Method(id=entry["id"], method_handler=handler))
        if self.events:
            ids = sorted(i for i, _ in self.events.values())
            group = EventGroup(id=self.event_group_id, event_ids=ids)
            self.builder = self.builder.with_eventgroup(group)
        self.instance = None

    def _handler(self, method, in_type, out_type):
        async def handle(payload, address):
            result = MethodResult()
            try:
                value = self.codec.decode(in_type, payload)
            except struct.error as error:
                logger.warning(f"{self.name}.{method}: bad request {payload.hex()}: {error}")
                result.return_code = ReturnCode.E_MALFORMED_MESSAGE
                return result
            argument = "" if value is None else value
            logger.info(f"{self.name}.{method}({argument}) called from {address[0]}")
            fields = self.codec.structs.get(out_type)
            reply = dict.fromkeys(fields, 0) if fields else out_type == "bool" or 0
            result.payload = self.codec.encode(out_type, reply)
            return result

        return handle

    def send(self, event, value):
        event_id, type_name = self.events[event]
        logger.info(f"{self.name}.{event} <- {value}")
        self.instance.send_event(self.event_group_id, event_id, self.codec.encode(type_name, value))

    async def start(self):
        self.instance = await construct_server_service_instance(
            service=self.builder.build(),
            instance_id=1,
            endpoint=(ipaddress.IPv4Address(settings.INTERFACE_IP), self.port),
            ttl=settings.SERVICE_TTL_S,
            sd_sender=self.sd,
            cyclic_offer_delay_ms=settings.CYCLIC_OFFER_DELAY_MS,
            protocol=TransportLayerProtocol.UDP,
        )
        if settings.ADVERTISED_IP:
            self.instance._endpoint = (ipaddress.IPv4Address(settings.ADVERTISED_IP), self.port)
        self.sd.attach(self.instance)
        self.instance.start_offer()
        address = settings.ADVERTISED_IP or settings.INTERFACE_IP
        logger.info(f"{self.name} (id {self.service_id}) offered at {address}:{self.port}")

    async def stop(self):
        await self.instance.stop_offer()
        logger.info(f"{self.name} stopped")
