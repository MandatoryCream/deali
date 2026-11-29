from django.db import migrations, models
from django.db.models import Q


def set_default_discount(apps, schema_editor):
    SiteSetting = apps.get_model("api", "SiteSetting")
    SiteSetting.objects.using(schema_editor.connection.alias).filter(pk=1).update(
        minimum_discount=25
    )


def restore_default_discount(apps, schema_editor):
    SiteSetting = apps.get_model("api", "SiteSetting")
    SiteSetting.objects.using(schema_editor.connection.alias).filter(pk=1).update(
        minimum_discount=40
    )


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0003_replace_lider_with_unimarc"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="sitesetting",
            name="ck_minimum_discount_range",
        ),
        migrations.AlterField(
            model_name="sitesetting",
            name="minimum_discount",
            field=models.PositiveSmallIntegerField(default=25),
        ),
        migrations.RunPython(set_default_discount, restore_default_discount),
        migrations.AddConstraint(
            model_name="sitesetting",
            constraint=models.CheckConstraint(
                condition=Q(minimum_discount__gte=25)
                & Q(minimum_discount__lte=60),
                name="ck_minimum_discount_range",
            ),
        ),
    ]
