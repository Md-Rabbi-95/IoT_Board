from django.core.management.base import BaseCommand
from dashboard.models import Device


class Command(BaseCommand):
    help = "Create a small number of dummy devices, or purge them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--n",
            type=int,
            default=0,
            help="Number of dummy devices to add (default: 0 — does nothing unless you pass --n).",
        )
        parser.add_argument(
            "--purge",
            action="store_true",
            help="Delete ALL dummy devices before doing anything else.",
        )
        parser.add_argument(
            "--prefix",
            default="Dummy Plug",
            help='Name prefix for dummy devices (default: "Dummy Plug").',
        )
        parser.add_argument(
            "--start",
            type=int,
            default=1,
            help="Starting index for numbering (default: 1).",
        )

    def handle(self, *args, **opts):
        n = max(0, opts["n"])
        prefix = opts["prefix"]
        start = max(1, opts["start"])

        # Optional purge first
        if opts["purge"]:
            qs = Device.objects.filter(is_dummy=True)
            count = qs.count()
            qs.delete()
            self.stdout.write(self.style.SUCCESS(f"Purged {count} dummy device(s)."))

        if n == 0:
            self.stdout.write(self.style.WARNING("No devices created (pass --n to add any)."))
            return

        created = 0
        for i in range(start, start + n):
            name = f"{prefix} {i:03d}"
            obj, was_created = Device.objects.get_or_create(
                name=name,
                defaults={
                    "is_dummy": True,
                    "is_on": False,
                    "is_online": True,
                },
            )
            if was_created:
                created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Ensured {n} dummy device name(s) exist starting at {start}. Newly created: {created}."
            )
        )
