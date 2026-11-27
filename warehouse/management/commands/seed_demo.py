import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from warehouse.models import MovementLog, OccupancySnapshot, Pallet, StorageLocation
from warehouse.services import (
    TOTAL_STORAGE_CELLS,
    ensure_base_warehouse_state,
    sync_today_snapshot,
)

DEMO_SPECS = [
    ("ADMIN", "EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", "DEMO_ADMIN_PASSWORD", "demo_admin"),
    ("AUDITOR", "EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", "DEMO_AUDITOR_PASSWORD", "demo_auditor"),
    (
        "TECHNICIAN",
        "EVAL_TECHNICIAN_USERNAME",
        "EVAL_TECHNICIAN_PASSWORD",
        "DEMO_TECHNICIAN_PASSWORD",
        "demo_technician",
    ),
]

INITIAL_PALLETS = [
    ("PLT-1001", "890100100101", "Industrial Servo Motor", 12, "B1"),
    ("PLT-1002", "890100100102", "Optical Barcode Scanner", 40, "C1"),
    ("PLT-1003", "890100100103", "Aluminum Extrusion Rail", 24, "B2"),
    ("PLT-1004", "890100100104", "Lithium Battery Pack 48V", 8, "D2"),
    ("PLT-1005", "890100100105", "PLC Control Module", 15, "C3"),
    ("PLT-1006", "890100100106", "Heavy-Duty Caster Set", 60, "E3"),
    ("PLT-1007", "890100100107", "Proximity Sensor Array", 32, "A4"),
    ("PLT-1008", "890100100108", "Hydraulic Valve Assembly", 10, "D5"),
]

HISTORICAL_OCCUPIED_COUNTS = [9, 11, 10, 12, 14, 8]


class Command(BaseCommand):
    help = "Idempotently seed demo users, warehouse grid, shuttle, pallets, and 7-day history."

    def handle(self, *args, **options):
        accounts_to_seed = []
        missing_vars = []

        for role, user_var, eval_pw_var, demo_pw_var, default_username in DEMO_SPECS:
            username = os.environ.get(user_var, "").strip() or default_username
            password = (
                os.environ.get(eval_pw_var, "").strip()
                or os.environ.get(demo_pw_var, "").strip()
            )
            if not password:
                missing_vars.append(f"{eval_pw_var} (or {demo_pw_var})")
            accounts_to_seed.append((role, username, password))

        if missing_vars:
            raise CommandError(
                "Missing required password environment variables for seed_demo: "
                + ", ".join(missing_vars)
            )

        with transaction.atomic():
            seeded_users = {}
            for role, username, password in accounts_to_seed:
                user, _created = User.objects.update_or_create(
                    username=username,
                    defaults={
                        "role": role,
                        "is_active": True,
                        "is_staff": role == User.Role.ADMIN,
                    },
                )
                user.set_password(password)
                user.save(update_fields=["password"])
                seeded_users[role] = user

            ensure_base_warehouse_state()

            if not Pallet.objects.exists() and not MovementLog.objects.exists():
                technician = seeded_users["TECHNICIAN"]
                locations_by_code = {
                    loc.code: loc for loc in StorageLocation.objects.all()
                }
                for pallet_num, barcode, item_name, qty, loc_code in INITIAL_PALLETS:
                    loc = locations_by_code[loc_code]
                    Pallet.objects.create(
                        pallet_number=pallet_num,
                        barcode=barcode,
                        item_name=item_name,
                        quantity=qty,
                        status=Pallet.Status.STORED,
                        location=loc,
                        loaded_by=technician,
                    )
                    MovementLog.objects.create(
                        action=MovementLog.Action.LOAD,
                        pallet_number=pallet_num,
                        barcode=barcode,
                        item_name=item_name,
                        quantity=qty,
                        location_code=loc_code,
                        performed_by=technician,
                    )

            today = timezone.localdate()
            for offset_idx, occupied in enumerate(HISTORICAL_OCCUPIED_COUNTS):
                days_ago = len(HISTORICAL_OCCUPIED_COUNTS) - offset_idx
                target_date = today - timedelta(days=days_ago)
                OccupancySnapshot.objects.get_or_create(
                    date=target_date,
                    defaults={
                        "occupied_count": occupied,
                        "free_count": TOTAL_STORAGE_CELLS - occupied,
                        "note": "Reproducible historical end-of-day baseline",
                    },
                )

            sync_today_snapshot()

        self.stdout.write(self.style.SUCCESS("Demo warehouse data seeded idempotently."))
