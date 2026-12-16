"""Bounded decoders for AES70 OCP.1 response parameters, without the PDU header.

Wire types follow AES70-2 and AES70-3. See also
https://docs.deuso.de/AES70-OCC/Control%20Classes.html and
https://github.com/DeutscheSoft/AES70.js/tree/master/src/OCP1 .
"""

from dataclasses import dataclass

# These are local resource limits, not limits on an AES70 device's capabilities.
_MAX_DATA = 65535
_MAX_MEMBERS = 4096
_MAX_FIELDS = 64
_MAX_TEXT = 4096


@dataclass(frozen=True, slots=True)
class Member:
    ono: int
    parent: int
    class_id: str
    version: int


class _Reader:
    def __init__(self, data: bytes):
        if len(data) > _MAX_DATA:
            raise ValueError("Oversized OCP.1 response")
        self.data = data
        self.pos = 0

    def uint(self, width: int) -> int:
        end = self.pos + width
        if end > len(self.data):
            raise ValueError("Truncated OCP.1 value")
        value = int.from_bytes(self.data[self.pos : end], "big")
        self.pos = end
        return value

    def string(self) -> str:
        # The length counts Unicode code points, not UTF-8 bytes. Find the end
        # of this string without consuming bytes from the next counted field.
        count = self.uint(2)
        if count > _MAX_TEXT:
            raise ValueError("Oversized OcaString")
        start = self.pos
        for _ in range(count):
            if self.pos >= len(self.data):
                raise ValueError("Truncated OcaString")
            lead = self.data[self.pos]
            self.pos += 1 + (lead >= 0xC0) + (lead >= 0xE0) + (lead >= 0xF0)
        # Strict decoding rejects invalid leading bytes, missing or invalid
        # continuations, overlong encodings and surrogate code points.
        return self.data[start : self.pos].decode("utf-8")

    def identification(self) -> tuple[str, int]:
        count = self.uint(2)
        if not 1 <= count <= _MAX_FIELDS:
            raise ValueError("Invalid OcaClassID length")
        class_id = ".".join(str(self.uint(2)) for _ in range(count))
        version = self.uint(2)
        if not version:
            raise ValueError("Invalid OcaClassVersionNumber")
        return class_id, version

    def finish(self) -> None:
        if self.pos != len(self.data):
            raise ValueError("Unexpected trailing OCP.1 data")


def decode_string(data: bytes) -> str:
    r = _Reader(data)
    text = r.string()
    r.finish()
    return text


def decode_model(data: bytes) -> tuple[str, str, str]:
    """OcaModelDescription contains manufacturer, model name and version."""
    r = _Reader(data)
    model = r.string(), r.string(), r.string()
    r.finish()
    return model


def decode_class(data: bytes) -> tuple[str, int]:
    """Decode an OcaClassIdentification as dotted numeric ID and class version."""
    r = _Reader(data)
    identification = r.identification()
    r.finish()
    return identification


def decode_members(data: bytes, recursive: bool, parent: int = 100) -> list[Member]:
    """Decode OcaBlock 3.5 or 3.6. Only recursive replies encode a parent per member."""
    r = _Reader(data)
    count = r.uint(2)
    if count > _MAX_MEMBERS:
        raise ValueError("Too many block members")
    members = []
    for _ in range(count):
        ono = r.uint(4)
        class_id, version = r.identification()
        owner = r.uint(4) if recursive else parent
        if ono == 0 or not 0 < owner <= 0xFFFFFFFF or ono == owner:
            raise ValueError("Invalid block member or container number")
        members.append(Member(ono, owner, class_id, version))
    r.finish()
    return members


_CLASSES = {
    "1": "OcaRoot",
    "1.1": "OcaWorker",
    "1.1.1": "OcaActuator",
    "1.1.1.1": "OcaBasicActuator",
    "1.1.1.2": "OcaMute",
    "1.1.1.3": "OcaPolarity",
    "1.1.1.4": "OcaSwitch",
    "1.1.1.5": "OcaGain",
    "1.1.1.6": "OcaPanBalance",
    "1.1.1.7": "OcaDelay",
    "1.1.1.7.1": "OcaDelayExtended",
    "1.1.1.8": "OcaFrequencyActuator",
    "1.1.1.9": "OcaFilterClassical",
    "1.1.1.10": "OcaFilterParametric",
    "1.1.1.11": "OcaFilterPolynomial",
    "1.1.1.12": "OcaFilterFIR",
    "1.1.1.13": "OcaFilterArbitraryCurve",
    "1.1.1.14": "OcaDynamics",
    "1.1.1.15": "OcaDynamicsDetector",
    "1.1.1.16": "OcaDynamicsCurve",
    "1.1.1.17": "OcaSignalGenerator",
    "1.1.1.18": "OcaSignalInput",
    "1.1.1.19": "OcaSignalOutput",
    "1.1.1.20": "OcaTemperatureActuator",
    "1.1.1.21": "OcaIdentificationActuator",
    "1.1.1.22": "OcaSummingPoint",
    "1.1.1.23": "OcaSamplingRateConverter",
    "1.1.2": "OcaSensor",
    "1.1.2.1": "OcaBasicSensor",
    "1.1.2.2": "OcaLevelSensor",
    "1.1.2.2.1": "OcaAudioLevelSensor",
    "1.1.2.3": "OcaTimeIntervalSensor",
    "1.1.2.4": "OcaFrequencySensor",
    "1.1.2.5": "OcaTemperatureSensor",
    "1.1.2.6": "OcaIdentificationSensor",
    "1.1.2.7": "OcaVoltageSensor",
    "1.1.2.8": "OcaCurrentSensor",
    "1.1.2.9": "OcaImpedanceSensor",
    "1.1.2.10": "OcaGainSensor",
    "1.1.2.11": "OcaPowerSensor",
    "1.1.2.12": "OcaStateSensor",
    "1.1.3": "OcaBlock",
    "1.1.5": "OcaMatrix",
    "1.1.6": "OcaNetworkSignalChannel",
    "1.1.7": "OcaDatasetWorker",
    "1.1.7.1": "OcaMediaRecorderPlayer",
    "1.2": "OcaAgent",
    "1.2.1": "OcaNetwork",
    "1.2.2": "OcaGrouper",
    "1.2.3": "OcaRamper",
    "1.2.4": "OcaNumericObserver",
    "1.2.6": "OcaMediaClock",
    "1.2.7": "OcaPowerSupply",
    "1.2.9": "OcaNumericObserverList",
    "1.2.10": "OcaStreamNetwork",
    "1.2.11": "OcaStreamConnector",
    "1.2.12": "OcaTaskAgent",
    "1.2.13": "OcaTaskScheduler",
    "1.2.15": "OcaMediaClock3",
    "1.2.16": "OcaTimeSource",
    "1.2.17": "OcaPhysicalPosition",
    "1.2.18": "OcaCounterNotifier",
    "1.2.20": "OcaMediaTransportSessionAgent",
    "1.2.21": "OcaBlockFactoryAgent",
    "1.2.22": "OcaGroup",
    "1.2.23": "OcaCommandSetAgent",
    "1.3": "OcaManager",
    "1.3.1": "OcaDeviceManager",
    "1.3.2": "OcaSecurityManager",
    "1.3.3": "OcaFirmwareManager",
    "1.3.4": "OcaSubscriptionManager",
    "1.3.5": "OcaPowerManager",
    "1.3.6": "OcaNetworkManager",
    "1.3.7": "OcaMediaClockManager",
    "1.3.8": "OcaLibraryManager",
    "1.3.9": "OcaAudioProcessingManager",
    "1.3.10": "OcaDeviceTimeManager",
    "1.3.11": "OcaTaskManager",
    "1.3.12": "OcaCodingManager",
    "1.3.13": "OcaDiagnosticManager",
    "1.3.14": "OcaLockManager",
    "1.4": "OcaApplicationNetwork",
    "1.4.1": "OcaControlNetwork",
    "1.4.2": "OcaMediaTransportNetwork",
    "1.5": "OcaDataset",
    "1.5.1": "OcaLog",
    "1.5.2": "OcaProgram",
    "1.5.2.1": "OcaCommandSet",
    "1.6": "OcaNetworkInterface",
    "1.7": "OcaNetworkApplication",
    "1.7.1": "OcaMediaTransportApplication",
}

# Basic actuators and sensors use the same type-number assignments.
_BASIC_TYPES = (
    "Boolean",
    "Int8",
    "Int16",
    "Int32",
    "Int64",
    "Uint8",
    "Uint16",
    "Uint32",
    "Uint64",
    "Float32",
    "Float64",
    "String",
    "Bitstring",
    "Json",
)
for _index, _type in enumerate(_BASIC_TYPES, 1):
    _CLASSES[f"1.1.1.1.{_index}"] = f"Oca{_type}Actuator"
    _CLASSES[f"1.1.2.1.{_index}"] = f"Oca{_type}Sensor"


def format_byte_count(size: int) -> str:
    return "1 byte" if size == 1 else f"{size} bytes"


def class_name(class_id: str) -> str:
    """Look up exact classes only. Manufacturer subclasses keep their own ID."""
    return _CLASSES.get(class_id, "Unknown")
