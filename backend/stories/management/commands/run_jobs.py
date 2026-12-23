from django.core.management.base import BaseCommand

from stories import jobs


class Command(BaseCommand):
    help = "Do the AI checks that are still waiting."

    def handle(self, *args, **options):
        jobs.run_pending()
