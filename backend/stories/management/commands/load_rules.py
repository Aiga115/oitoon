from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from policy import RuleError, split
from stories.models import PolicyRule


class Command(BaseCommand):
    help = "Save the rules of a file in the database. A rule with the same name is replaced."

    def add_arguments(self, parser):
        parser.add_argument("file", nargs="?", default=settings.BASE_DIR / "policy" / "examples.rules")
        parser.add_argument("--clear", action="store_true", help="delete all saved rules instead")

    def handle(self, *args, file, clear, **options):
        if clear:
            PolicyRule.objects.all().delete()
            self.stdout.write("All rules deleted.")
            return
        try:
            rules = split(Path(file).read_text(encoding="utf-8"))
        except RuleError as error:
            raise CommandError(f"Nothing was saved. {error}")
        for name, text in rules:
            PolicyRule.objects.update_or_create(name=name, defaults={"text": text, "is_active": True})
        self.stdout.write(f"Saved {len(rules)} rules: {', '.join(name for name, _ in rules)}")
