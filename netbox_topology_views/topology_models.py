from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from netbox.models import NetBoxModel, PrimaryModel
from netbox_topology_views.topology_registry import get_topology_object_type_for_content_type


class Topology(PrimaryModel):
    """
    An independent topology view containing NetBox objects and connections.
    """

    name = models.CharField(
        verbose_name="name",
        max_length=100,
    )

    slug = models.SlugField(
        verbose_name="slug",
        max_length=100,
        unique=True,
    )

    settings = models.JSONField(
        verbose_name="display settings",
        default=dict,
        blank=True,
    )

    class Meta:
        ordering = ("name",)
        verbose_name = "topology"
        verbose_name_plural = "topologies"

    def __str__(self):
        return self.name


class TopologyObject(NetBoxModel):
    """
    Placement of a NetBox object inside a specific topology.
    """

    topology = models.ForeignKey(
        to="netbox_topology_views.Topology",
        on_delete=models.CASCADE,
        related_name="placements",
    )

    content_type = models.ForeignKey(
        to=ContentType,
        on_delete=models.PROTECT,
        related_name="+",
    )

    object_id = models.PositiveBigIntegerField()

    object = GenericForeignKey(
        ct_field="content_type",
        fk_field="object_id",
    )

    x = models.FloatField(
        verbose_name="X coordinate",
        default=0,
    )

    y = models.FloatField(
        verbose_name="Y coordinate",
        default=0,
    )

    class Meta:
        ordering = ("topology", "id")
        verbose_name = "topology object"
        verbose_name_plural = "topology objects"

        constraints = (
            models.UniqueConstraint(
                fields=("topology", "content_type", "object_id"),
                name="topology_obj_unique_target",
            ),
        )

        indexes = (
            models.Index(
                fields=("content_type", "object_id"),
                name="topology_obj_target_idx",
            ),
        )

    def clean(self):
        if self.content_type_id is not None and self.object_id is not None:
            object_type = get_topology_object_type_for_content_type(
                self.content_type
            )

            if object_type is None:
                raise ValidationError({
                    "content_type": (
                        "This object type is not supported by the topology editor."
                    ),
                })

        super().clean()

    def __str__(self):
        return f"{self.topology}: {self.object or self.object_id}"
