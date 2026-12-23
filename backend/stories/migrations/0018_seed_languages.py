from django.db import migrations


def add_languages(apps, schema_editor):
    """The three languages Oitoon starts with. Administrators can change the list afterwards."""
    Language = apps.get_model("stories", "Language")
    for name in ["English", "Russian", "Kyrgyz"]:
        Language.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("stories", "0017_languages_and_chapters")]
    operations = [migrations.RunPython(add_languages, migrations.RunPython.noop)]
