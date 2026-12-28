from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Actor(_message.Message):
    __slots__ = ("id", "role")
    ID_FIELD_NUMBER: _ClassVar[int]
    ROLE_FIELD_NUMBER: _ClassVar[int]
    id: int
    role: str
    def __init__(self, id: _Optional[int] = ..., role: _Optional[str] = ...) -> None: ...

class AssignCourierRequest(_message.Message):
    __slots__ = ("actor", "order_id", "courier_id")
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    COURIER_ID_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    order_id: int
    courier_id: int
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ..., order_id: _Optional[int] = ..., courier_id: _Optional[int] = ...) -> None: ...

class AssignCourierResponse(_message.Message):
    __slots__ = ("delivery_id", "status")
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    delivery_id: int
    status: str
    def __init__(self, delivery_id: _Optional[int] = ..., status: _Optional[str] = ...) -> None: ...

class CompleteDeliveryRequest(_message.Message):
    __slots__ = ("actor", "delivery_id")
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    delivery_id: int
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ..., delivery_id: _Optional[int] = ...) -> None: ...

class CompleteDeliveryResponse(_message.Message):
    __slots__ = ("status",)
    STATUS_FIELD_NUMBER: _ClassVar[int]
    status: str
    def __init__(self, status: _Optional[str] = ...) -> None: ...

class GetDeliveryRequest(_message.Message):
    __slots__ = ("actor", "delivery_id")
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    delivery_id: int
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ..., delivery_id: _Optional[int] = ...) -> None: ...

class GetDeliveryForOrderRequest(_message.Message):
    __slots__ = ("actor", "order_id")
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    order_id: int
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ..., order_id: _Optional[int] = ...) -> None: ...

class DeliveryInfo(_message.Message):
    __slots__ = ("id", "order_id", "courier_id", "status")
    ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    COURIER_ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    id: int
    order_id: int
    courier_id: int
    status: str
    def __init__(self, id: _Optional[int] = ..., order_id: _Optional[int] = ..., courier_id: _Optional[int] = ..., status: _Optional[str] = ...) -> None: ...

class ListCourierDeliveriesRequest(_message.Message):
    __slots__ = ("actor",)
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ...) -> None: ...

class ListCourierDeliveriesResponse(_message.Message):
    __slots__ = ("deliveries",)
    DELIVERIES_FIELD_NUMBER: _ClassVar[int]
    deliveries: _containers.RepeatedCompositeFieldContainer[DeliveryInfo]
    def __init__(self, deliveries: _Optional[_Iterable[_Union[DeliveryInfo, _Mapping]]] = ...) -> None: ...

class TrackDeliveryRequest(_message.Message):
    __slots__ = ("actor", "delivery_id")
    ACTOR_FIELD_NUMBER: _ClassVar[int]
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    actor: Actor
    delivery_id: int
    def __init__(self, actor: _Optional[_Union[Actor, _Mapping]] = ..., delivery_id: _Optional[int] = ...) -> None: ...

class DeliveryStatus(_message.Message):
    __slots__ = ("delivery_id", "status", "courier_id", "changed_at")
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    COURIER_ID_FIELD_NUMBER: _ClassVar[int]
    CHANGED_AT_FIELD_NUMBER: _ClassVar[int]
    delivery_id: int
    status: str
    courier_id: int
    changed_at: str
    def __init__(self, delivery_id: _Optional[int] = ..., status: _Optional[str] = ..., courier_id: _Optional[int] = ..., changed_at: _Optional[str] = ...) -> None: ...

class ChatMessage(_message.Message):
    __slots__ = ("delivery_id", "sender_id", "sender_role", "text", "sent_at")
    DELIVERY_ID_FIELD_NUMBER: _ClassVar[int]
    SENDER_ID_FIELD_NUMBER: _ClassVar[int]
    SENDER_ROLE_FIELD_NUMBER: _ClassVar[int]
    TEXT_FIELD_NUMBER: _ClassVar[int]
    SENT_AT_FIELD_NUMBER: _ClassVar[int]
    delivery_id: int
    sender_id: int
    sender_role: str
    text: str
    sent_at: str
    def __init__(self, delivery_id: _Optional[int] = ..., sender_id: _Optional[int] = ..., sender_role: _Optional[str] = ..., text: _Optional[str] = ..., sent_at: _Optional[str] = ...) -> None: ...
