"""
Registry of NetBox object types supported by the topology editor.

This registry is the authoritative allowlist for GenericForeignKey targets.
"""

from dataclasses import dataclass

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class TopologyObjectType:
    """
    Capabilities and metadata for a supported topology object type.
    """

    key: str
    model_label: str
    can_create: bool
    can_connect: bool

    @property
    def model(self):
        model = apps.get_model(self.model_label, require_ready=True)

        if model is None:
            raise ImproperlyConfigured(
                f"Topology object model '{self.model_label}' is not installed."
            )

        return model


TOPOLOGY_OBJECT_TYPES = (
    TopologyObjectType(
        key="device",
        model_label="dcim.Device",
        can_create=True,
        can_connect=True,
    ),
    TopologyObjectType(
        key="rack",
        model_label="dcim.Rack",
        can_create=True,
        can_connect=False,
    ),
    TopologyObjectType(
        key="cluster",
        model_label="virtualization.Cluster",
        can_create=True,
        can_connect=False,
    ),
    TopologyObjectType(
        key="circuit",
        model_label="circuits.Circuit",
        can_create=True,
        can_connect=True,
    ),
    TopologyObjectType(
        key="power_panel",
        model_label="dcim.PowerPanel",
        can_create=True,
        can_connect=True,
    ),
    TopologyObjectType(
        key="power_feed",
        model_label="dcim.PowerFeed",
        can_create=True,
        can_connect=True,
    ),
)


def get_topology_object_type(key):
    """
    Return a supported object type by its stable key.
    """

    return next(
        (item for item in TOPOLOGY_OBJECT_TYPES if item.key == key),
        None,
    )


def get_topology_object_type_for_model(model):
    """
    Return a supported object type for a Django model class.
    """

    model = model._meta.concrete_model

    return next(
        (
            item
            for item in TOPOLOGY_OBJECT_TYPES
            if item.model._meta.concrete_model is model
        ),
        None,
    )


def get_topology_object_type_for_label(model_label):
    """
    Return a supported object type by Django model label.
    """

    normalized_label = model_label.lower()

    return next(
        (
            item
            for item in TOPOLOGY_OBJECT_TYPES
            if item.model_label.lower() == normalized_label
        ),
        None,
    )


def get_topology_object_types():
    """
    Return all registered object types with resolved model classes.
    """

    return tuple(
        (item, item.model)
        for item in TOPOLOGY_OBJECT_TYPES
    )


def get_topology_object_type_for_content_type(content_type):
    """
    Return a supported object type for a Django ContentType.

    Unsupported or unavailable models return None.
    """

    if not isinstance(content_type, ContentType):
        return None

    model = content_type.model_class()

    if model is None:
        return None

    return get_topology_object_type_for_model(model)


def get_topology_object_type_for_object(obj):
    """
    Return a supported object type for a NetBox object instance.
    """

    if obj is None or not hasattr(obj, "_meta"):
        return None

    return get_topology_object_type_for_model(obj.__class__)
