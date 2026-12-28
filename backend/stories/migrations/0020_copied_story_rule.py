from django.db import migrations

RULE = """# A story that looks copied from another author is compared by a person.
RULE copied_story PRIORITY 90 ON story.publish
WHEN story.copy_percent >= 60
THEN HOLD_FOR_REVIEW
"""


def add_rule(apps, schema_editor):
    """Copy detection works from the start. An administrator can change the limit or switch it off."""
    PolicyRule = apps.get_model("stories", "PolicyRule")
    RuleVersion = apps.get_model("stories", "RuleVersion")
    rule, new = PolicyRule.objects.get_or_create(name="copied_story", defaults={"text": RULE.strip()})
    if new:
        RuleVersion.objects.create(rule=rule, number=1, text=rule.text)


class Migration(migrations.Migration):
    dependencies = [("stories", "0019_copy_detection")]
    operations = [migrations.RunPython(add_rule, migrations.RunPython.noop)]
