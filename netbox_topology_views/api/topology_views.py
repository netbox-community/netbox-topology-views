"""
API views and permissions for the topology editor.
"""
import math

from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.decorators import action


from netbox.api.authentication import IsAuthenticatedOrLoginNotRequired
from users.models import Token


class TopologyEditorPermission(BasePermission):
    """
    Allow read access according to NetBox authentication settings.

    Write access is restricted to active superusers. When token
    authentication is used, the token must also have write_enabled=True.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return IsAuthenticatedOrLoginNotRequired().has_permission(
                request,
                view,
            )

        return self._has_write_permission(request)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return IsAuthenticatedOrLoginNotRequired().has_permission(
                request,
                view,
            )

        return self._has_write_permission(request)

    @staticmethod
    def _has_write_permission(request):
        user = request.user

        if not (
            user
            and user.is_authenticated
            and user.is_active
            and user.is_superuser
        ):
            return False

        if isinstance(request.auth, Token):
            return request.auth.write_enabled

        return True


from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Max, Q
from django.db import IntegrityError
from dcim.models import Device
from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin

from netbox.api.serializers.models import PrimaryModelSerializer

from netbox_topology_views.topology_models import Topology, TopologyObject
from netbox_topology_views.topology_registry import (
    get_topology_object_type,
    get_topology_object_type_for_content_type,
    get_topology_object_types,
)


class TopologySerializer(PrimaryModelSerializer):
    display_url = serializers.SerializerMethodField()

    class Meta:
        model = Topology
        fields = (
            "id",
            "url",
            "display_url",
            "display",
            "name",
            "slug",
            "description",
            "comments",
            "owner",
            "settings",
            "tags",
            "custom_fields",
            "created",
            "last_updated",
        )
        read_only_fields = fields

    def get_display_url(self, obj):
        return None


class TopologyObjectSerializer(serializers.ModelSerializer):
    """
    Compact representation of an object placed on a topology.
    """

    object_type = serializers.SerializerMethodField()
    object_id = serializers.IntegerField(read_only=True)
    name = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    class Meta:
        model = TopologyObject
        fields = (
            "id",
            "object_type",
            "object_id",
            "name",
            "url",
            "x",
            "y",
        )
        read_only_fields = fields

    def get_object_type(self, obj):
        object_type = get_topology_object_type_for_content_type(
            obj.content_type
        )
        return object_type.key if object_type else None

    def get_name(self, obj):
        return str(obj.object)

    def get_url(self, obj):
        return obj.object.get_absolute_url()

def get_visible_topology_objects(user):
    """
    Return topology placements referencing objects visible to the user.
    """

    visible_objects = Q(pk__in=[])

    for object_type, model in get_topology_object_types():
        content_type = ContentType.objects.get_for_model(model)

        permitted_ids = (
            model.objects
            .restrict(user, "view")
            .values("pk")
        )

        visible_objects |= Q(
            content_type=content_type,
            object_id__in=permitted_ids,
        )

    return TopologyObject.objects.filter(visible_objects)


def get_visible_topologies(user):
    """
    Return topologies containing at least one visible NetBox object.
    """

    visible_placements = get_visible_topology_objects(user)

    return (
        Topology.objects
        .filter(placements__in=visible_placements)
        .distinct()
    )



class TopologyViewSet(
    ListModelMixin,
    RetrieveModelMixin,
    GenericViewSet,
):
    """
    Read-only API for topologies visible to the requesting user.
    """

    queryset = Topology.objects.none()
    serializer_class = TopologySerializer
    permission_classes = [TopologyEditorPermission]

    def get_queryset(self):
        return get_visible_topologies(self.request.user)

    @action(
        detail=True,
        methods=["get"],
        url_path="objects",
    )
    def objects(self, request, pk=None):
        """
        Return visible objects placed on this topology.
        """

        topology = self.get_object()

        placements = (
            get_visible_topology_objects(request.user)
            .filter(topology=topology)
            .select_related("content_type")
            .order_by("id")
        )

        serializer = TopologyObjectSerializer(
            placements,
            many=True,
            context=self.get_serializer_context(),
        )

        return Response(serializer.data)


    @action(
        detail=True,
        methods=["get"],
        url_path="available-devices",
    )
    def available_devices(self, request, pk=None):
        """
        Search devices visible to the user and not yet placed on this topology.
        """

        topology = self.get_object()
        query = request.query_params.get("q", "").strip()

        if len(query) < 2:
            return Response([])

        content_type = ContentType.objects.get_for_model(Device)

        existing_ids = TopologyObject.objects.filter(
            topology=topology,
            content_type=content_type,
        ).values("object_id")

        devices = (
            Device.objects
            .restrict(request.user, "view")
            .exclude(pk__in=existing_ids)
            .filter(
                Q(name__icontains=query)
                | Q(serial__icontains=query)
                | Q(asset_tag__icontains=query)
                | Q(device_type__model__icontains=query)
                | Q(site__name__icontains=query)
            )
            .select_related("device_type", "site", "rack")
            .order_by("name", "pk")[:50]
        )

        return Response([
            {
                "id": device.pk,
                "name": str(device),
                "device_type": device.device_type.model,
                "site": device.site.name,
                "rack": device.rack.name if device.rack else None,
                "serial": device.serial,
                "asset_tag": device.asset_tag,
                "status": device.get_status_display(),
            }
            for device in devices
        ])

    @action(
        detail=True,
        methods=["post"],
        url_path="add-device",
    )
    def add_device(self, request, pk=None):
        """
        Place an existing visible NetBox device onto this topology.
        """

        topology = self.get_object()
        device_id = request.data.get("device_id")

        if (
            isinstance(device_id, bool)
            or not isinstance(device_id, int)
            or device_id <= 0
        ):
            return Response(
                {"status": "invalid device_id"},
                status=400,
            )

        device = (
            Device.objects
            .restrict(request.user, "view")
            .filter(pk=device_id)
            .first()
        )

        if device is None:
            return Response(
                {"status": "device not found or not visible"},
                status=404,
            )

        content_type = ContentType.objects.get_for_model(Device)

        existing = TopologyObject.objects.filter(
            topology=topology,
            content_type=content_type,
            object_id=device.pk,
        ).exists()

        if existing:
            return Response(
                {"status": "device is already in this topology"},
                status=409,
            )

        current_positions = (
            get_visible_topology_objects(request.user)
            .filter(topology=topology)
            .aggregate(max_x=Max("x"))
        )

        max_x = current_positions["max_x"]
        x = 0 if max_x is None else max_x + 250

        try:
            with transaction.atomic():
                placement = TopologyObject.objects.create(
                    topology=topology,
                    content_type=content_type,
                    object_id=device.pk,
                    x=x,
                    y=0,
                )
        except IntegrityError:
            return Response(
                {"status": "device is already in this topology"},
                status=409,
            )

        serializer = TopologyObjectSerializer(
            placement,
            context=self.get_serializer_context(),
        )

        return Response(serializer.data, status=201)



    @action(
        detail=True,
        methods=["get"],
        url_path="available-objects",
    )
    def available_objects(self, request, pk=None):
        """
        Search supported NetBox objects not yet placed on this topology.
        """

        topology = self.get_object()
        object_type_key = request.query_params.get("type", "").strip()
        query = request.query_params.get("q", "").strip()

        allowed_types = {
            "device",
            "rack",
            "cluster",
            "circuit",
            "power_panel",
            "power_feed",
        }

        if object_type_key not in allowed_types:
            return Response(
                {"status": "unsupported object type"},
                status=400,
            )

        if len(query) < 2:
            return Response([])

        object_type = get_topology_object_type(object_type_key)
        model = object_type.model
        content_type = ContentType.objects.get_for_model(model)

        search_fields = {
            "device": (
                "name",
                "serial",
                "asset_tag",
                "device_type__model",
                "site__name",
            ),
            "rack": (
                "name",
                "serial",
                "asset_tag",
                "facility_id",
                "site__name",
                "location__name",
                "group__name",
            ),
            "cluster": (
                "name",
                "description",
                "type__name",
                "group__name",
                "_site__name",
                "_location__name",
            ),
            "circuit": (
                "cid",
                "description",
                "provider__name",
                "type__name",
            ),
            "power_panel": (
                "name",
                "description",
                "site__name",
                "location__name",
            ),
            "power_feed": (
                "name",
                "description",
                "type",
                "supply",
                "phase",
                "power_panel__name",
                "rack__name",
            ),
        }

        search_filter = Q()
        for field in search_fields[object_type_key]:
            search_filter |= Q(**{f"{field}__icontains": query})

        existing_ids = TopologyObject.objects.filter(
            topology=topology,
            content_type=content_type,
        ).values("object_id")

        select_related = {
            "device": ("device_type", "site", "rack"),
            "rack": ("site", "location", "group", "rack_type"),
            "cluster": ("type", "group", "_site", "_location"),
            "circuit": ("provider", "type"),
            "power_panel": ("site", "location"),
            "power_feed": ("power_panel", "rack"),
        }

        sort_fields = {
            "device": "name",
            "rack": "name",
            "cluster": "name",
            "circuit": "cid",
            "power_panel": "name",
            "power_feed": "name",
        }

        objects = (
            model.objects
            .restrict(request.user, "view")
            .exclude(pk__in=existing_ids)
            .filter(search_filter)
            .select_related(*select_related[object_type_key])
            .order_by(sort_fields[object_type_key], "pk")[:50]
        )

        results = []

        for obj in objects:
            metadata = []

            if object_type_key == "device":
                metadata = [
                    obj.device_type.model,
                    obj.site.name if obj.site else None,
                    f"Стойка: {obj.rack.name}" if obj.rack else None,
                    f"S/N: {obj.serial}" if obj.serial else None,
                    f"Инв. №: {obj.asset_tag}" if obj.asset_tag else None,
                    obj.get_status_display(),
                ]

            elif object_type_key == "rack":
                metadata = [
                    obj.site.name if obj.site else None,
                    obj.location.name if obj.location else None,
                    f"Группа: {obj.group.name}" if obj.group else None,
                    f"Высота: {obj.u_height}U",
                    f"S/N: {obj.serial}" if obj.serial else None,
                    f"Инв. №: {obj.asset_tag}" if obj.asset_tag else None,
                ]

            elif object_type_key == "cluster":
                metadata = [
                    obj.type.name if obj.type else None,
                    f"Группа: {obj.group.name}" if obj.group else None,
                    obj._site.name if obj._site else None,
                    obj._location.name if obj._location else None,
                    obj.get_status_display(),
                ]

            elif object_type_key == "circuit":
                metadata = [
                    obj.provider.name if obj.provider else None,
                    obj.type.name if obj.type else None,
                    obj.get_status_display(),
                ]

            elif object_type_key == "power_panel":
                metadata = [
                    obj.site.name if obj.site else None,
                    obj.location.name if obj.location else None,
                ]

            elif object_type_key == "power_feed":
                metadata = [
                    f"Панель: {obj.power_panel.name}" if obj.power_panel else None,
                    f"Стойка: {obj.rack.name}" if obj.rack else None,
                    obj.type,
                    obj.supply,
                    obj.phase,
                    f"{obj.voltage} В" if obj.voltage else None,
                    f"{obj.amperage} А" if obj.amperage else None,
                ]

            results.append({
                "id": obj.pk,
                "name": str(obj),
                "object_type": object_type_key,
                "url": obj.get_absolute_url(),
                "metadata": [str(value) for value in metadata if value],
            })

        return Response(results)

    @action(
        detail=True,
        methods=["post"],
        url_path="add-object",
    )
    def add_object(self, request, pk=None):
        """
        Place an existing supported NetBox object onto this topology.
        """

        topology = self.get_object()
        object_type_key = request.data.get("object_type")
        object_id = request.data.get("object_id")

        allowed_types = {
            "device",
            "rack",
            "cluster",
            "circuit",
            "power_panel",
            "power_feed",
        }

        if object_type_key not in allowed_types:
            return Response(
                {"status": "unsupported object type"},
                status=400,
            )

        if (
            isinstance(object_id, bool)
            or not isinstance(object_id, int)
            or object_id <= 0
        ):
            return Response(
                {"status": "invalid object_id"},
                status=400,
            )

        object_type = get_topology_object_type(object_type_key)
        model = object_type.model

        obj = (
            model.objects
            .restrict(request.user, "view")
            .filter(pk=object_id)
            .first()
        )

        if obj is None:
            return Response(
                {"status": "object not found or not visible"},
                status=404,
            )

        content_type = ContentType.objects.get_for_model(model)

        current_positions = (
            get_visible_topology_objects(request.user)
            .filter(topology=topology)
            .aggregate(max_x=Max("x"))
        )

        max_x = current_positions["max_x"]
        x = 0 if max_x is None else max_x + 250

        try:
            with transaction.atomic():
                placement = TopologyObject.objects.create(
                    topology=topology,
                    content_type=content_type,
                    object_id=obj.pk,
                    x=x,
                    y=0,
                )
        except IntegrityError:
            return Response(
                {"status": "object is already in this topology"},
                status=409,
            )

        serializer = TopologyObjectSerializer(
            placement,
            context=self.get_serializer_context(),
        )

        return Response(serializer.data, status=201)

    @action(
        detail=True,
        methods=["patch"],
        url_path="positions",
    )
    def positions(self, request, pk=None):
        """
        Update positions of objects belonging to this topology.
        """

        topology = self.get_object()
        submitted = request.data.get("positions")

        if not isinstance(submitted, list):
            return Response(
                {"status": "positions must be a list"},
                status=400,
            )

        updates = {}
        for item in submitted:
            if not isinstance(item, dict):
                return Response(
                    {"status": "each position must be an object"},
                    status=400,
                )

            object_id = item.get("id")
            x = item.get("x")
            y = item.get("y")

            if (
                isinstance(object_id, bool)
                or not isinstance(object_id, int)
                or object_id <= 0
            ):
                return Response(
                    {"status": "invalid placement id"},
                    status=400,
                )

            if object_id in updates:
                return Response(
                    {"status": "duplicate placement id"},
                    status=400,
                )

            if (
                isinstance(x, bool)
                or isinstance(y, bool)
                or not isinstance(x, (int, float))
                or not isinstance(y, (int, float))
                or not math.isfinite(x)
                or not math.isfinite(y)
            ):
                return Response(
                    {"status": "coordinates must be finite numbers"},
                    status=400,
                )

            updates[object_id] = (float(x), float(y))

        if not updates:
            return Response({"status": "saved", "updated": 0})

        placements = list(
            get_visible_topology_objects(request.user)
            .filter(
                topology=topology,
                pk__in=updates.keys(),
            )
        )

        if len(placements) != len(updates):
            return Response(
                {"status": "one or more placements do not belong to this topology"},
                status=400,
            )

        for placement in placements:
            placement.x, placement.y = updates[placement.pk]

        with transaction.atomic():
            TopologyObject.objects.bulk_update(
                placements,
                fields=("x", "y"),
            )

        return Response({
            "status": "saved",
            "updated": len(placements),
        })
