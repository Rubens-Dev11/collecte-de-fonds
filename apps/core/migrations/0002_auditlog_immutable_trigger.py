from django.db import migrations

from apps.core.immutable import make_trigger_operation


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [make_trigger_operation("core_auditlog")]
