from typing import Type

from dcim.models import DeviceRole
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from netbox_topology_views.models import RoleImage


@receiver(pre_delete, sender=DeviceRole, dispatch_uid="delete_hanging_role_image")
def delete_hanging_role_image(sender: Type[DeviceRole], instance: DeviceRole, **kwargs):
    ct = ContentType.objects.get_for_model(sender)
    RoleImage.objects.filter(content_type=ct, object_id=instance.id).delete()


def delete_topology_placements(sender, instance, **kwargs):
    """
    Remove topology placements when their referenced NetBox object is deleted.
    """
    from netbox_topology_views.topology_models import TopologyObject

    content_type = ContentType.objects.get_for_model(sender)

    TopologyObject.objects.filter(
        content_type=content_type,
        object_id=instance.pk,
    ).delete()


# Register cleanup for every model supported by the topology editor.
from netbox_topology_views.topology_registry import get_topology_object_types

for object_type, model in get_topology_object_types():
    pre_delete.connect(
        delete_topology_placements,
        sender=model,
        dispatch_uid=f"delete_topology_placements_{model._meta.label_lower}",
    )
